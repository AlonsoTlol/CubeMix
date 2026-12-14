"""Proceso del motor. La ventana lo lanza aparte (sin consola) para que la IA no la congele:

    python -m cubemix.trabajador comprobar
    python -m cubemix.trabajador analizar <id_proyecto>
    python -m cubemix.trabajador tono <id_proyecto> <semitonos>
    python -m cubemix.trabajador montar <id_proyecto>

Cada línea que escribe en stdout es un evento JSON:
``{"evento": "paso", "id": "ritmo", "texto": "..."}``, ``{"evento": "progreso", "valor": 0.4}``,
``{"evento": "fin", "ok": true, ...}`` o ``{"evento": "error", "texto": "..."}``.
"""

from __future__ import annotations

import json
import math
import shutil
import sys
import time
import traceback
from pathlib import Path

from . import proyecto as proy
from . import rutas

rutas.activar_motor()      # antes de cualquier "import torch": en el zip, torch está en datos/motor


def emitir(**k) -> None:
    sys.stdout.write(json.dumps(k, ensure_ascii=False, default=float) + "\n")
    sys.stdout.flush()


class Pasos:
    """Reparte la barra de progreso entre los pasos según lo que tarda cada uno."""

    def __init__(self, pesos: dict[str, float]):
        self.pesos = pesos
        self.total = sum(pesos.values())
        self.hecho = 0.0
        self.actual = None

    def empezar(self, pid: str, texto: str):
        if self.actual:
            self.hecho += self.pesos[self.actual]
        self.actual = pid
        emitir(evento="paso", id=pid, texto=texto)
        self.progreso(0)

    def progreso(self, f: float):
        v = (self.hecho + self.pesos.get(self.actual, 0) * max(0.0, min(1.0, f))) / self.total
        emitir(evento="progreso", valor=round(v, 4), paso=self.actual)


# --------------------------------------------------------------------------- comprobar

def comprobar() -> dict:
    import torch

    from .motor import audio  # noqa: F401  (comprueba que las librerías cargan)

    info = {"torch": torch.__version__, "cuda": bool(torch.cuda.is_available())}
    if info["cuda"]:
        info["grafica"] = torch.cuda.get_device_name(0)
        info["vram_gb"] = round(torch.cuda.get_device_properties(0).total_memory / 2 ** 30, 1)
    try:
        info["ffmpeg"] = rutas.ffmpeg()
    except FileNotFoundError:
        info["ffmpeg"] = None
    return info


# --------------------------------------------------------------------------- analizar

def _fuente_gd(P: dict, d: Path, pasos: Pasos) -> Path:
    if P["gd"].get("copia"):
        return d / "fuentes" / P["gd"]["copia"]
    from . import red

    ruta, info = red.descargar_newgrounds(int(P["gd"]["newgrounds"]), progreso=pasos.progreso)
    destino = d / "fuentes" / ("gd" + ruta.suffix)
    shutil.copy2(ruta, destino)
    P["gd"].update(copia=destino.name, titulo=info.get("titulo") or P["gd"].get("titulo"), artista=info.get("artista", ""))
    proy.guardar(P)
    return destino


def analizar(pid: str) -> dict:
    import numpy as np

    from .motor import armonia, audio, colocar, letra, montar, partes, ritmo, separar

    P = proy.cargar(pid)
    d = proy.carpeta(pid)
    pistas = d / "pistas"
    pistas.mkdir(exist_ok=True)
    pasos = Pasos({"cancion": 2, "voz": 14, "pistas": 22, "ritmo": 6, "letra": 22, "armonia": 10, "estirar": 4,
                   "colocar": 4, "vista": 8})
    cache = proy.leer_json(d / "cache.json", {})

    def guardar_cache():
        proy.escribir_json(d / "cache.json", cache)

    # 1. canciones
    pasos.empezar("cancion", "Preparando las canciones")
    f_gd = _fuente_gd(P, d, pasos)
    f_letra = d / "fuentes" / P["letra"]["copia"]
    gd = audio.cargar(f_gd)
    dur_gd = gd.shape[1] / audio.SR
    tramo = P.get("tramo") or [0.0, dur_gd]
    tramo = [max(0.0, float(tramo[0])), min(dur_gd, float(tramo[1]))]

    # 2. voz
    pasos.empezar("voz", "Separando la voz con IA")
    sep = P.get("ajustes", {}).get("separador", "roformer")
    if not (pistas / "voz.wav").exists() or cache.get("separador") != sep:
        try:
            if sep == "roformer":
                separar.voz_roformer(f_letra, pistas)
            else:
                separar.voz_demucs(f_letra, pistas)
        except Exception as e:  # Roformer no disponible: Demucs
            emitir(evento="aviso", texto=f"BS-Roformer ha fallado ({e}); uso Demucs")
            separar.voz_demucs(f_letra, pistas)
            sep = "demucs"
        cache["separador"] = sep
        guardar_cache()

    # 3. pistas para medir
    pasos.empezar("pistas", "Separando batería, bajo y melodía")
    if not (pistas / "gd_bateria.wav").exists():
        separar.pistas_demucs(f_gd, pistas, "gd", gd)
    pasos.progreso(0.5)
    if not (pistas / "letra_bateria.wav").exists():
        separar.pistas_demucs(f_letra, pistas, "letra")

    # 4. ritmo
    pasos.empezar("ritmo", "Midiendo BPM, pulso y compás (3 pruebas)")
    sr = 22050
    L = lambda f: audio.cargar(f, sr=sr, mono=True)
    gd_m = L(f_gd)
    gd_bat, gd_baj, gd_otr, gd_mel = (L(pistas / f"gd_{n}.wav") for n in ("bateria", "bajo", "otros", "voz"))
    t_ana = tramo if tramo[1] - tramo[0] >= 20 else None
    rej_gd = ritmo.analizar(gd_m, sr, bateria=gd_bat, armonia=gd_baj + gd_otr, tramo=t_ana)
    pasos.progreso(0.5)
    le_m = L(f_letra)
    le_bat, le_baj, le_otr = (L(pistas / f"letra_{n}.wav") for n in ("bateria", "bajo", "otros"))
    rej_voz = ritmo.analizar(le_m, sr, bateria=le_bat, armonia=le_baj + le_otr)

    # 5. letra
    pasos.empezar("letra", "Escuchando la letra (Whisper) y alineando cada palabra")
    voz16 = audio.cargar(pistas / "voz.wav", sr=16000, mono=True)
    trans = proy.leer_json(d / "transcripcion.json")
    if trans is None or trans.get("_idioma_pedido") != P["letra"].get("idioma"):
        trans = letra.transcribir(voz16, P["letra"].get("idioma") or None, progreso=lambda f: pasos.progreso(0.5 * f))
        trans["_idioma_pedido"] = P["letra"].get("idioma")
        proy.escribir_json(d / "transcripcion.json", trans)
    palabras = proy.leer_json(d / "palabras.json")
    if palabras is None:
        palabras = letra.alinear(voz16, trans, progreso=lambda f: pasos.progreso(0.5 + 0.5 * f))
        proy.escribir_json(d / "palabras.json", palabras)
    fuertes = letra.fuertes(palabras, voz16)
    rej_voz = ritmo.corregir_con_silabas(rej_voz, fuertes)

    # 6. armonía y partes
    pasos.empezar("armonia", "Buscando acordes, tono y partes de la base")
    c_ini, c_fin = float(rej_gd.compas_de(tramo[0])), float(rej_gd.compas_de(tramo[1]))
    n_compases = int(math.ceil(rej_gd.compas_de(dur_gd)))
    acordes = armonia.acordes_por_compas(gd_baj, gd_otr, rej_gd, 0, n_compases, sr)
    pasos.progreso(0.3)
    partes_t = partes.detectar(gd_bat, gd_baj, gd_otr, rej_gd, int(math.floor(c_ini)), int(math.ceil(c_fin)), sr, melodia=gd_mel)
    co, cb, _ = armonia.cromas(gd_baj, gd_otr, sr)
    a, b = int(tramo[0] * sr / 512), int(tramo[1] * sr / 512)
    tono_gd = armonia.tonalidad(co[:, a:b].mean(1) + 0.6 * cb[:, a:b].mean(1))
    pasos.progreso(0.5)
    voz22 = L(pistas / "voz.wav")
    mel_f = pistas / "melodia.npz"
    if mel_f.exists():
        z = np.load(mel_f)
        mel = {k: z[k] for k in z.files}
    else:
        mel = armonia.melodia(voz22, sr)
        np.savez(mel_f, **mel)
    tono_voz = armonia.tonalidad(armonia.croma_voz(mel))

    # 7. estirar la voz al tempo del nivel
    pasos.empezar("estirar", "Estirando la voz al BPM de la base (sin cambiar su tono)")
    mapa = colocar.Mapa(rej_gd, rej_voz, colocar.elegir_factor(rej_gd, rej_voz))
    vel = round(mapa.velocidad, 9)
    if cache.get("velocidad") != vel or not (pistas / "voz_estirada.wav").exists():
        _, adelanto = montar.estirar_voz(pistas / "voz.wav", pistas / "voz_estirada.wav", vel)
        cache.update(velocidad=vel, adelanto=adelanto)
        guardar_cache()
    adelanto = cache["adelanto"]

    # 8. colocar
    pasos.empezar("colocar", "Buscando dónde encaja cada frase")
    frases = letra.frases(palabras)
    secciones, prop = _proponer(pistas, rej_voz, mapa, partes_t, acordes, frases, mel, fuertes, (c_ini, c_fin),
                                P["letra"].get("titulo", ""), proy.preferencias(P.get("preferencias")))
    col = proy.leer_json(d / "colocacion.json")
    if col is None or not col.get("editada"):
        proy.escribir_json(d / "colocacion.json", dict(prop, editada=False))
        col = prop

    # 9. audio para la línea de tiempo
    pasos.empezar("vista", "Preparando el audio para escuchar")
    _vista_tono(d, gd, col["transporte"], pasos.progreso)
    vista = d / "vista"
    vista.mkdir(exist_ok=True)
    V = audio.cargar(pistas / "voz_estirada.wav")
    audio.guardar(vista / "voz.wav", V, flotante=False)

    notas = [[round(float(t), 3), round(float(z), 2), round(float(r), 3)]
             for t, z, r, ok in zip(mel["t"][::3], mel["nota"][::3], mel["rms"][::3], mel["ok"][::3]) if ok]
    analisis = {
        "version": 1,
        "gd": {"duracion": dur_gd, "rejilla": rej_gd.a_dict(), "partes": partes_t,
               "acordes": {str(k): v for k, v in acordes.items()}, "tono": tono_gd},
        "voz": {"duracion": len(voz22) / sr, "rejilla": rej_voz.a_dict(), "idioma": trans["idioma"], "tono": tono_voz,
                "palabras": palabras, "frases": frases, "secciones": secciones, "fuertes": fuertes},
        "mapa": {"f": mapa.f, "velocidad": vel}, "adelanto": adelanto,
        "tramo": tramo, "tramo_compases": [c_ini, c_fin], "notas": notas, "propuesta": prop,
    }
    proy.escribir_json(d / "analisis.json", analisis)
    P["estado"] = "analizado"
    proy.guardar(P)
    pasos.progreso(1)
    return {"transporte": col["transporte"], "clips": len(col["clips"])}


def _proponer(pistas: Path, rej_voz, mapa, partes_t, acordes, frases, mel, fuertes, tramo_c, titulo="", pref=None):
    """Secciones de la letra y propuesta de colocación (rápido: usa lo ya analizado).
    ``pref``: las «Cosas a tener en cuenta» del proyecto (``proyecto.preferencias``)."""
    import numpy as np

    from .motor import audio, colocar, letra, partes

    sr = 22050
    inst = audio.cargar(pistas / "instrumental.wav", sr=sr, mono=True)
    e_inst = partes.db_por_compas(inst, rej_voz, 0, int(rej_voz.compas_de(len(inst) / sr)) + 2, sr)
    energia = lambda c: float(e_inst[int(c)]) if 0 <= int(c) < len(e_inst) else -60.0
    rms_v, tv = np.asarray(mel["rms"]), np.asarray(mel["t"])
    activos = rms_v[rms_v > 0.015]

    def volumen(a_, b_):
        k = (tv >= a_) & (tv < b_)
        if not k.any() or not len(activos):
            return 0.5
        return float(np.mean(activos <= np.percentile(rms_v[k], 90)))

    secciones = letra.secciones(frases, rej_voz, energia, volumen, fuertes, titulo)
    prop = colocar.proponer(mapa, partes_t, acordes, secciones, frases, mel, tramo_c, pref=pref)
    partes_t[:] = prop.pop("partes")       # partes ajustadas a frases de 4 compases (las usa la mezcla)
    return secciones, prop


def proponer(pid: str) -> dict:
    """Vuelve a calcular la propuesta automática con el análisis guardado."""
    import numpy as np

    from .motor import colocar
    from .motor.ritmo import Rejilla

    d = proy.carpeta(pid)
    A = proy.leer_json(d / "analisis.json")
    pasos = Pasos({"colocar": 1, "tono": 3})
    pasos.empezar("colocar", "Buscando dónde encaja cada frase")
    z = np.load(d / "pistas" / "melodia.npz")
    mel = {k: z[k] for k in z.files}
    rv = Rejilla.de_dict(A["voz"]["rejilla"])
    mapa = colocar.Mapa(Rejilla.de_dict(A["gd"]["rejilla"]), rv, A["mapa"]["f"])
    acordes = {int(k): v for k, v in A["gd"]["acordes"].items()}
    P = proy.cargar(pid)
    secciones, prop = _proponer(d / "pistas", rv, mapa, A["gd"]["partes"], acordes, A["voz"]["frases"], mel,
                                A["voz"]["fuertes"], tuple(A["tramo_compases"]), P["letra"].get("titulo", ""),
                                proy.preferencias(P.get("preferencias")))
    A["voz"]["secciones"] = secciones
    A["propuesta"] = prop
    proy.escribir_json(d / "analisis.json", A)
    proy.escribir_json(d / "colocacion.json", dict(prop, editada=False))
    s = int(prop["transporte"])
    if not (d / "vista" / f"gd_t{s:+d}.wav").exists():        # el editor necesita oír la base en ese tono
        from .motor import audio
        pasos.empezar("tono", f"Cambiando el tono de la canción entera ({s:+d})")
        _vista_tono(d, audio.cargar(d / "fuentes" / P["gd"]["copia"]), s, pasos.progreso)
    pasos.progreso(1)
    return {"transporte": s, "clips": len(prop["clips"]), "aviso": prop.get("aviso")}


def _vista_tono(d: Path, gd, semitonos: int, progreso=None) -> Path:
    """Canción de GD con el tono cambiado (entera), para montar y para escuchar."""
    from .motor import audio, montar

    pistas, vista = d / "pistas", d / "vista"
    vista.mkdir(exist_ok=True)
    f = pistas / f"gd_t{int(semitonos):+d}.wav"
    if not f.exists():
        y, info = montar.cambiar_tono(gd, int(semitonos), progreso)
        audio.guardar(f, y)
        proy.escribir_json(pistas / f"gd_t{int(semitonos):+d}.json", info)
    v = vista / f"gd_t{int(semitonos):+d}.wav"
    if not v.exists():
        audio.guardar(v, audio.cargar(f), flotante=False)
    return f


def tono(pid: str, semitonos: int) -> dict:
    from .motor import audio

    d = proy.carpeta(pid)
    P = proy.cargar(pid)
    pasos = Pasos({"tono": 1})
    pasos.empezar("tono", f"Cambiando el tono de la canción entera ({int(semitonos):+d})")
    _vista_tono(d, audio.cargar(d / "fuentes" / P["gd"]["copia"]), int(semitonos), pasos.progreso)
    pasos.progreso(1)
    return {"transporte": int(semitonos)}


# --------------------------------------------------------------------------- montar

def montar_mashup(pid: str, transcribir: bool = True) -> dict:
    from .motor import audio, colocar, montar, verificar
    from .motor.ritmo import Rejilla
    import numpy as np

    P = proy.cargar(pid)
    d = proy.carpeta(pid)
    A = proy.leer_json(d / "analisis.json")
    C = proy.leer_json(d / "colocacion.json")
    if not A or not C:
        raise RuntimeError("Primero hay que analizar las canciones")
    pasos = Pasos({"tono": 3, "voz": 4, "mezcla": 3, "exportar": 1, "verificar": 6})
    s = int(C["transporte"])
    pasos.empezar("tono", "Preparando la canción base")
    original = audio.cargar(d / "fuentes" / P["gd"]["copia"])
    base = audio.cargar(_vista_tono(d, original, s, pasos.progreso))
    mapa = colocar.Mapa(Rejilla.de_dict(A["gd"]["rejilla"]), Rejilla.de_dict(A["voz"]["rejilla"]), A["mapa"]["f"])

    pasos.empezar("voz", "Colocando y procesando la voz")
    V = audio.cargar(d / "pistas" / "voz_estirada.wav")
    tramo = tuple(A["tramo"])
    clips = [c for c in C["clips"] if not c.get("silencio")]
    pref = proy.preferencias(P.get("preferencias"))
    voz, seco, info_clips = montar.construir_voz(base, V, A["adelanto"], clips, mapa, tramo[1], pasos.progreso,
                                                 extra_db=float(pref["volumen_voz"]))

    pasos.empezar("mezcla", "Mezclando")
    out, info_mezcla = montar.mezclar(base, voz, seco, A["gd"]["partes"], mapa, tramo)

    pasos.empezar("exportar", "Exportando el MP3")
    nombre = "".join(c for c in P["nombre"] if c not in '<>:"/\\|?*').strip() or "mashup"
    mp3 = audio.exportar_mp3(out, d / "salida" / f"{nombre}.mp3")
    audio.guardar(d / "salida" / f"{nombre} (solo la voz).wav", voz)

    pasos.empezar("verificar", "Comprobando sync, pulso, letra y volumen")
    inf = verificar.verificar(mp3, original, base, tramo, clips, mapa, A["adelanto"], A["voz"]["fuertes"],
                              A["gd"]["partes"], A["voz"]["idioma"], transcribir=transcribir, progreso=pasos.progreso,
                              voz_sola=seco)
    z = np.load(d / "pistas" / "melodia.npz")
    inf.update(verificar.estructura(clips, mapa, A["gd"]["partes"], A["voz"].get("secciones", []), A["voz"]["frases"],
                                    tuple(A["tramo_compases"]), {k: z[k] for k in z.files},
                                    {int(k): v for k, v in A["gd"]["acordes"].items()}, s,
                                    pref=pref, quitadas=C.get("quitadas", ())))
    inf["todo_ok"] = bool(inf["todo_ok"] and inf["estructura_ok"])
    inf.update(clips=info_clips, mezcla=info_mezcla, transporte=s, archivo=mp3.name,
               tono=proy.leer_json(d / "pistas" / f"gd_t{s:+d}.json", {"semitonos": 0}),
               fecha=time.strftime("%Y-%m-%d %H:%M"))
    proy.escribir_json(d / "salida" / "informe.json", inf)
    P["estado"] = "montado"
    proy.guardar(P)
    return {"archivo": str(mp3), "todo_ok": inf["todo_ok"]}


def main(argv: list[str]) -> int:
    accion = argv[0] if argv else "comprobar"
    t0 = time.time()
    try:
        if accion == "comprobar":
            r = comprobar()
        elif accion == "analizar":
            r = analizar(argv[1])
        elif accion == "proponer":
            r = proponer(argv[1])
        elif accion == "tono":
            r = tono(argv[1], int(argv[2]))
        elif accion == "montar":
            r = montar_mashup(argv[1], transcribir="--sin-letra" not in argv)
        else:
            raise ValueError(f"acción desconocida: {accion}")
        emitir(evento="fin", ok=True, resultado=r, segundos=round(time.time() - t0, 1))
        return 0
    except Exception as e:
        emitir(evento="error", texto=str(e), detalle=traceback.format_exc()[-3000:])
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
