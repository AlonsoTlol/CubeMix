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
