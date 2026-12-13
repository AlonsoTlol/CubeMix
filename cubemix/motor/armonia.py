"""Tono y acordes.

* Tono global con los perfiles de Krumhansl sobre el croma.
* Un acorde por compás (tríadas mayores y menores) con el croma de "otros" y el
  del bajo (el bajo pesa 0,6), como en el montaje a mano.
* La melodía de la voz (pyin) para puntuar cada frase contra los acordes del
  nivel: nota del acorde +1, de la escala +0,4, choque de semitono -0,8, fuera -1.
"""

from __future__ import annotations

import numpy as np

SR = 22050
NOTAS = "C C# D D# E F F# G G# A A# B".split()
MAYOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MENOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
TRIADAS = {NOTAS[i] + q: tuple((i + x) % 12 for x in iv) for i in range(12) for q, iv in (("", (0, 4, 7)), ("m", (0, 3, 7)))}


def tonalidad(croma_medio: np.ndarray) -> dict:
    """Tonalidad más probable: ``{"nombre": "Am", "tonica": 9, "modo": "menor", "puntos": 0.8}``."""
    r = []
    for k in range(12):
        r.append((float(np.corrcoef(np.roll(MAYOR, k), croma_medio)[0, 1]), k, "mayor"))
        r.append((float(np.corrcoef(np.roll(MENOR, k), croma_medio)[0, 1]), k, "menor"))
    r.sort(reverse=True)
    s, k, modo = r[0]
    return {"nombre": NOTAS[k] + ("m" if modo == "menor" else ""), "tonica": k, "modo": modo, "puntos": round(s, 3)}


def escala(tonica: int, modo: str) -> set[int]:
    iv = (0, 2, 4, 5, 7, 9, 11) if modo == "mayor" else (0, 2, 3, 5, 7, 8, 10)
    return {(tonica + x) % 12 for x in iv}


def cromas(bajo: np.ndarray, otros: np.ndarray, sr: int = SR, hop: int = 512):
    import librosa

    co = librosa.feature.chroma_cqt(y=otros, sr=sr, hop_length=hop)
    cb = librosa.feature.chroma_cqt(y=bajo, sr=sr, hop_length=hop, fmin=librosa.note_to_hz("C1"), n_octaves=3)
    n = min(co.shape[1], cb.shape[1])
    t = np.arange(n) * hop / sr
    return co[:, :n], cb[:, :n], t


def acordes_por_compas(bajo, otros, rejilla, c0: int, c1: int, sr: int = SR) -> dict[int, dict]:
    """Acorde y tonalidad local de cada compás ``c0``..``c1-1`` (índices de la rejilla)."""
    co, cb, t = cromas(bajo, otros, sr)
    v_por_compas = {}
    for c in range(c0, c1):
        a = rejilla.tiempo(c)
        k = (t >= a) & (t < a + rejilla.compas)
        if not k.any():
            continue
        v_por_compas[c] = co[:, k].mean(1) + 0.6 * cb[:, k].mean(1)
    out = {}
    for c, v in v_por_compas.items():
        ac = max(TRIADAS, key=lambda q: sum(v[j] for j in TRIADAS[q]))
        # tonalidad local: 8 compases alrededor
        cerca = [v_por_compas[x] for x in range(c - 4, c + 4) if x in v_por_compas]
        ton = tonalidad(np.mean(cerca, axis=0))
        out[c] = {"acorde": ac, "tono_local": ton["nombre"], "tonica": ton["tonica"], "modo": ton["modo"],
                  "fuerza": round(float(v.sum()), 3)}
    return out


def melodia(voz: np.ndarray, sr: int = SR, hop: int = 256) -> dict:
    """Nota MIDI de la voz en cada instante (pyin), con su volumen, para puntuar frases."""
    import librosa

    f, ok, _ = librosa.pyin(voz, fmin=70, fmax=900, sr=sr, hop_length=hop)
    rms = librosa.feature.rms(y=voz, hop_length=hop)[0][: len(f)]
    t = np.arange(len(f)) * hop / sr
    with np.errstate(divide="ignore", invalid="ignore"):
        z = 69 + 12 * np.log2(f / 440)
    ok = ok & (rms > 0.015) & np.isfinite(z)
    return {"t": t, "nota": np.where(ok, z, np.nan), "rms": rms, "ok": ok}


def croma_voz(mel: dict) -> np.ndarray:
    """Croma de la melodía de la voz (para su tonalidad)."""
    h = np.zeros(12)
    for z, r in zip(mel["nota"][mel["ok"]], mel["rms"][mel["ok"]]):
        h[int(round(z)) % 12] += r
    return h


def puntuar_nota(pc: int, acorde: str, esc: set[int]) -> float:
    a = TRIADAS[acorde]
    if pc in a:
        return 1.0
    if any((pc - x) % 12 in (1, 11) for x in a):
        return -0.8
    return 0.4 if pc in esc else -1.0


def puntuar_tramo(mel: dict, a: float, b: float, a_destino, acordes: dict[int, dict], transporte: int) -> float | None:
    """Encaje armónico de la voz entre ``a`` y ``b`` (s de la canción con letra).

    ``a_destino(t)`` da el compás (float) del nivel donde suena el instante ``t``.
    ``transporte``: semitonos que se mueve la canción de GD (la voz nunca cambia de
    tono, así que equivale a mover la voz ``-transporte`` respecto a los acordes).
    Devuelve -1..1 o None si apenas hay voz.
    """
    t = mel["t"]
    s = w = 0.0
    for i in np.where(mel["ok"] & (t >= a) & (t < b))[0]:
        c = int(np.floor(a_destino(t[i])))
        info = acordes.get(c)
        if info is None:
            continue
        # mover la canción +n equivale a mover la voz -n respecto a sus acordes originales
        pc = int(round(mel["nota"][i] - transporte)) % 12
        s += mel["rms"][i] * puntuar_nota(pc, info["acorde"], escala(info["tonica"], info["modo"]))
        w += mel["rms"][i]
    return s / w if w > 0.5 else None


def puntuar_ventanas(mel: dict, a: float, b: float, a_destino, acordes: dict[int, dict], transporte: int,
                     ancho: int = 2) -> dict[int, float]:
    """Como ``puntuar_tramo``, pero por ventanas de ``ancho`` compases del nivel.

    La media de un clip largo esconde los choques: un estribillo que va bien en
    12 compases y choca en 2 (un cambio de acordes) se oye mal. Devuelve
    ``{compás donde empieza la ventana: nota}``; solo las ventanas con voz.
    """
    t = mel["t"]
    acum: dict[int, list[float]] = {}
    for i in np.where(mel["ok"] & (t >= a) & (t < b))[0]:
        c = int(np.floor(a_destino(t[i])))
        info = acordes.get(c)
        if info is None:
            continue
        pc = int(round(mel["nota"][i] - transporte)) % 12
        v = acum.setdefault(c - c % ancho, [0.0, 0.0])
        v[0] += mel["rms"][i] * puntuar_nota(pc, info["acorde"], escala(info["tonica"], info["modo"]))
        v[1] += mel["rms"][i]
    if not acum:
        return {}
    # una ventana con solo el final de una nota no cuenta (daría -1 por dos fotogramas)
    minimo = max(0.25, 0.25 * float(np.median([w for _, w in acum.values()])))
    return {c: s / w for c, (s, w) in sorted(acum.items()) if w >= minimo}
