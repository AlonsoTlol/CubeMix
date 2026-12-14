"""Comprobaciones finales del mashup (obligatorias, siempre se hacen al exportar).

1. **Sync**: mismo número de muestras que el MP3 de GD y desfase cada 10 s
   (envolvente 2-8 kHz) contra la canción original. Se mide sobre el MP3 ya
   exportado y vuelto a leer, que es lo que usará el juego.
2. **Fuera del tramo**: la canción tiene que quedar igual (salvo el tono, que si
   cambia, cambia la canción entera).
3. **Sílabas fuertes en el pulso**: % en el mashup comparado con el % en la
   canción original (el estirado no debe descolocarlas).
4. **La letra se entiende**: Whisper transcribe la mezcla y se compara con la letra.
5. **Sonoridad por partes** (LUFS) comparada con la canción de GD.
6. **Estructura** (``estructura``): lo que hace que un mashup suene mal aunque
   todo lo anterior esté bien. El estribillo en el golpe, los drops con voz, la
   letra en orden y sin cortar, los choques con los acordes, los huecos y el final.
"""

from __future__ import annotations

import difflib

import numpy as np

from . import audio, letra, ritmo
from .audio import SR


def _palabras(texto: str) -> list[str]:
    return letra.palabras_de(texto)


def _donde_caen(voz_sola: np.ndarray, esperados: list[float], margen: float = 0.08) -> tuple[list[float], float | None]:
    """Busca en la voz ya montada el ataque real más cercano a cada sílaba esperada."""
    import librosa

    if voz_sola is None or not esperados:
        return list(esperados), None
    mono = voz_sola.mean(0) if voz_sola.ndim == 2 else voz_sola
    on = librosa.onset.onset_detect(y=mono, sr=SR, hop_length=128, units="time", backtrack=False)
    reales, desv = [], []
    for t in esperados:
        if len(on):
            j = int(np.argmin(np.abs(on - t)))
            if abs(on[j] - t) <= margen:
                reales.append(float(on[j]))
                desv.append(float(on[j] - t))
                continue
        reales.append(t)
    return reales, (round(float(np.median(desv)) * 1000, 1) if desv else None)


def verificar(mp3, original: np.ndarray, base: np.ndarray, tramo: tuple[float, float], clips: list[dict],
              mapa, adelanto: float, fuertes_voz: list[float], partes: list[dict], idioma: str | None,
              transcribir: bool = True, progreso=None, voz_sola: np.ndarray | None = None) -> dict:
    out = audio.cargar(mp3)
    inf: dict = {}
    ini_t, fin_t = tramo

    # 1. sync
    inf["muestras"] = {"mashup": int(out.shape[1]), "gd": int(original.shape[1]),
                       "iguales": int(out.shape[1]) == int(original.shape[1])}
    n = min(out.shape[1], original.shape[1])
    # a) la música del mashup (la canción de GD, con el tono cambiado si hace falta) contra la original
    rm = audio.retrasos(original[:, :n], base[:, :n], paso=10)
    # b) el MP3 final contra la original, sin las ventanas donde manda la voz
    #    (la voz también tiene golpes en 2-8 kHz y confunde la medida)
    r = audio.retrasos(original[:, :n], out[:, :n], paso=10)
    if voz_sola is not None:
        ev, em = audio.envolvente_agudos(voz_sola), audio.envolvente_agudos(out)
        def voz_manda(c):
            sl = slice(max(0, int((c - 2) * SR)), int((c + 2) * SR))
            return float(np.mean(ev[sl] ** 2)) > 0.25 * float(np.mean(em[sl] ** 2) + 1e-12)
        r = np.array([f for f in r if not voz_manda(f[0])]).reshape(-1, 3)
    filas = np.concatenate([rm, r])
    ok = filas[:, 2] > 0.5
    desf = np.abs(filas[ok, 1]) * 1000 if ok.any() else np.array([0.0])
    okm = rm[:, 2] > 0.5
    inf["desfase_ms"] = {"maximo": round(float(desf.max()), 1), "mediana": round(float(np.median(desf)), 1),
                         "cada_10s": [round(float(x), 1) for x in (rm[okm, 1] * 1000)],
                         "ventanas_mp3": int(len(r))}
    inf["sync_ok"] = bool(inf["muestras"]["iguales"] and desf.max() <= 12)
    if progreso:
        progreso(0.2)

    # 2. fuera del tramo
    fuera = np.ones(n, bool)
    fuera[int(max(0, ini_t - 0.05) * SR):int((fin_t + 0.05) * SR)] = False
    if fuera.any():
        d = out[:, :n][:, fuera] - base[:, :n][:, fuera]
        rel = 10 * np.log10(np.mean(d ** 2) / (np.mean(base[:, :n][:, fuera] ** 2) + 1e-12) + 1e-12)
        inf["fuera_del_tramo_db"] = round(float(rel), 1)     # < -30 dB: igual (lo que cambia es el MP3)
        inf["fuera_ok"] = bool(rel < -30)

    # 3. sílabas fuertes: dónde deberían caer y dónde caen de verdad en la voz montada
    # (el adelanto ya compensa el desplazamiento del estirado, así que deberían caer en destino(t))
    destino, de_origen, ataque_orig = [], [], []
    for c in clips:
        for t in fuertes_voz:
            if c["a"] <= t <= c["b"]:
                destino.append(mapa.destino(t, c["k"]))
                de_origen.append(t)
    reales, desvio = _donde_caen(voz_sola, destino)
    en_original = ritmo.prueba_silabas(mapa.voz, de_origen)
    en_mashup = ritmo.prueba_silabas(mapa.gd, reales)
    inf["silabas"] = {"mashup": en_mashup, "original": en_original, "desvio_mediana_ms": desvio}
    inf["silabas_ok"] = bool(en_mashup["n"] == 0 or (
        en_mashup["en_pulso"] >= en_original["en_pulso"] - 0.1 and en_mashup["en_pulso"] > en_mashup["contratiempo"]))
    if progreso:
        progreso(0.35)

    # 4. la letra se entiende
    if transcribir and clips:
        import librosa

        y16 = librosa.resample(out.mean(0), orig_sr=SR, target_sr=16000)
        bloques = []
        for c in sorted(clips, key=lambda c: mapa.destino(c["a"], c["k"])):
            a, b = mapa.destino(c["a"], c["k"]) - 0.3, mapa.destino(c["b"], c["k"]) + 0.5
            if bloques and a - bloques[-1][1] < 2 and b - bloques[-1][0] < 28:
                bloques[-1] = (bloques[-1][0], b, bloques[-1][2] + " " + c["texto"])
            else:
                bloques.append((a, b, c["texto"]))
        trozos = []
        letra._dll_cuda()
        from faster_whisper import WhisperModel
        import torch

        cuda = torch.cuda.is_available()
        w = WhisperModel("large-v3" if cuda else "medium", device="cuda" if cuda else "cpu",
                         compute_type="float16" if cuda else "int8")
        aciertos = total = 0
        for i, (a, b, esperado) in enumerate(bloques):
            segs = list(w.transcribe(y16[int(max(0, a) * 16000):int(b * 16000)], language=idioma,
                                     condition_on_previous_text=False, beam_size=8, no_speech_threshold=1.0)[0])
            oido = " ".join(s.text.strip() for s in segs)
            pe, po = _palabras(esperado), _palabras(oido)
            m = difflib.SequenceMatcher(None, pe, po)
            bien = sum(bl.size for bl in m.get_matching_blocks())
            aciertos += bien
            total += len(pe)
            trozos.append({"ini": round(a, 1), "fin": round(b, 1), "esperado": esperado, "oido": oido,
                           "se_entiende": round(bien / max(1, len(pe)), 2)})
            if progreso:
                progreso(0.35 + 0.5 * (i + 1) / len(bloques))
        del w
        inf["letra"] = {"se_entiende": round(aciertos / max(1, total), 2), "trozos": trozos}
        inf["letra_ok"] = bool(aciertos / max(1, total) >= 0.6)

    # 5. LUFS por partes
    filas = []
    for p in partes:
        a, b = max(ini_t, mapa.gd.tiempo(p["ini"])), min(fin_t, mapa.gd.tiempo(p["fin"]))
        if b - a < 2:
            continue
        s = slice(int(a * SR), int(b * SR))
        lm, lb = audio.lufs(out[:, s]), audio.lufs(base[:, s])
        filas.append({"parte": p["tipo"], "ini": round(a, 1), "fin": round(b, 1), "mashup": round(lm, 1),
                      "original": round(lb, 1), "diferencia": round(lm - lb, 1)})
    inf["lufs"] = filas
    inf["lufs_ok"] = bool(all(abs(f["diferencia"]) <= 2.0 for f in filas))
    inf["pico"] = round(float(np.abs(out).max()), 3)
    if progreso:
        progreso(1.0)
    inf["todo_ok"] = all(inf.get(k, True) for k in ("sync_ok", "fuera_ok", "silabas_ok", "letra_ok", "lufs_ok"))
    return inf


# --------------------------------------------------------------------------- estructura

def estructura(clips: list[dict], mapa, partes: list[dict], secciones: list[dict], frases: list[dict],
               tramo_c: tuple[float, float], mel: dict, acordes: dict[int, dict], transporte: int,
               pref: dict | None = None, quitadas=()) -> dict:
    """Revisa la colocación como la revisaría alguien que monta mashups a mano.

    Devuelve ``{"estructura_ok": bool, "estructura": [{"id", "compas"}...]}``; cada
    aviso dice qué falla y en qué compás del nivel (la interfaz lo traduce). Lo que el
    usuario ha pedido (``pref``: drops sin voz, solo el estribillo, frases quitadas)
    no cuenta como fallo.
    """
    from . import armonia

    c_ini, c_fin = tramo_c
    x = mapa.compas_destino
    sec = {s["id"]: s for s in secciones}
    de_frase = {fid: s["id"] for s in secciones for fid in s["frases"]}
    fr = {f["id"]: f for f in frases}
    avisos = []

    def aviso(ident, compas):
        avisos.append({"id": ident, "compas": int(round(compas))})

    cl = sorted((c for c in clips if not c.get("silencio")), key=lambda c: x(c["a"], c["k"]))
    if not cl:
        return {"estructura_ok": False, "estructura": [{"id": "sin_voz", "compas": int(c_ini)}]}

    def frases_de(c):
        return [f for f in frases if f["a"] >= c["a"] - 0.05 and f["b"] <= c["b"] + 0.05]

    tramos = [(x(c["a"], c["k"]), x(c["b"], c["k"])) for c in cl]
    drops = [p for p in partes if p["tipo"] == "drop" and p["ini"] >= c_ini - 0.5 and p["ini"] < c_fin - 4]
    ancla = drops[0]["ini"] if drops else None

    # 1. el golpe del estribillo, en el primer tiempo de una frase de 4 compases
    for c in cl:
        for f in frases_de(c):
            s = sec.get(de_frase.get(f["id"]))
            if s and s.get("con_titulo") and s["frases"][0] == f["id"] and ancla is not None:
                g = mapa.f * s["golpe"] + c["k"]
                if c_ini <= g < c_fin and abs((g - ancla) / 4 - round((g - ancla) / 4)) * 4 > 0.15:
                    aviso("golpe_fuera", g)
    # 2. cada drop empieza con un estribillo o sigue el bloque de antes (mismo k)
    for p in drops:
        dentro = [n for n, (a, b) in enumerate(tramos) if b > p["ini"] + 0.5 and a < p["ini"] + 2]
        if not dentro:
            continue
        n = dentro[0]
        c = cl[n]
        cabeza = any(sec.get(de_frase.get(f["id"]), {}).get("con_titulo") for f in frases_de(c))
        sigue = n > 0 and cl[n - 1]["k"] == c["k"]
        if not cabeza and not sigue:
            aviso("drop_sin_estribillo", p["ini"])
    # 3. letra entera: ni trocitos pegados a otra frase ni estribillos cortados
    for n, (c, (a, b)) in enumerate(zip(cl, tramos)):
        vecinos = [m for m in (n - 1, n + 1) if 0 <= m < len(cl) and cl[m]["k"] != c["k"]
                   and min(abs(tramos[m][0] - b), abs(a - tramos[m][1])) < 1.0]
        if b - a < 2 and vecinos:
            aviso("trocito", a)
    por_k: dict[int, set[int]] = {}
    for c in cl:
        por_k.setdefault(c["k"], set()).update(f["id"] for f in frases_de(c))
    for k, ids in por_k.items():
        for i in {de_frase.get(f) for f in ids}:
            s = sec.get(i)
            if not s or s.get("tipo") != "estribillo":
                continue
            faltan = [f for f in s["frases"] if f not in ids and f not in quitadas]
            cortado = [f for f in faltan if c_ini <= x(fr[f]["a"], k) and x(fr[f]["b"], k) <= c_fin - 0.5
                       and min(s["frases"]) < f < max(ids)]
            if cortado:
                aviso("estribillo_cortado", x(fr[cortado[0]]["a"], k))
    # 4. siempre hacia delante en la canción (puede volver un estribillo; la entrada y el
    #    cierre con eco largo pueden venir de cualquier sitio)
    visto = -1
    for n, c in enumerate(cl):
        ids = [de_frase.get(f["id"], -1) for f in frases_de(c)]
        if not ids:
            continue
        cierre = n == len(cl) - 1 and float(c.get("eco", 0)) >= 0.5
        entrada = n == 0 and len(cl) > 1
        if min(ids) < visto and not cierre and not entrada and sec.get(min(ids), {}).get("tipo") != "estribillo":
            aviso("desordenado", tramos[n][0])
        if not cierre and not entrada:
            visto = max(visto, max(ids))
    # 5. choques con los acordes, por ventanas de 2 compases
    for c in cl:
        v = armonia.puntuar_ventanas(mel, c["a"], c["b"], lambda t, k=c["k"]: x(t, k), acordes, transporte)
        for compas, nota in v.items():
            if nota < 0:
                aviso("choque", compas)
    # 6. huecos: al empezar, antes de un drop y drops casi sin voz
    pref = pref or {}
    solo_estribillo = pref.get("letra") == "estribillo"
    if tramos[0][0] - c_ini > 4 and not solo_estribillo:
        aviso("hueco_inicio", c_ini)
    for p in drops:
        fin = min(p["fin"], c_fin)
        voz = sum(max(0.0, min(b, fin) - max(a, p["ini"])) for a, b in tramos)
        if voz < 0.6 * (fin - p["ini"]) and pref.get("drops", "normal") == "normal" and not solo_estribillo:
            aviso("drop_vacio", p["ini"])
        antes = [b for a, b in tramos if b <= p["ini"] + 0.5]
        if (voz > 0 and antes and p["ini"] - max(antes) > 2 and not any(a < p["ini"] < b for a, b in tramos)
                and pref.get("drops", "normal") == "normal"):        # con «poca» voz, el silencio es lo pedido
            aviso("hueco_antes_drop", max(antes))
    # 7. el final: con eco y acabando antes de que se acabe el tramo
    a, b = tramos[-1]
    if b > c_fin - 1.5 or float(cl[-1].get("eco", 0)) <= 0:
        aviso("final", b)
    return {"estructura_ok": not avisos, "estructura": avisos}
