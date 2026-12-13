"""Tempo, pulso y compás.

Lección aprendida: la fase de los ataques NO distingue el pulso del contratiempo
(en Shape of You el compás quedó medio pulso mal y toda la letra fue a
contratiempo). Por eso el pulso y el inicio de compás se deciden siempre con
varias pruebas a la vez:

1. **Golpes**: bombo en 1 y 3, caja en 2 y 4, y los golpes en el pulso y no a mitad.
2. **Acordes**: los cambios de acorde caen al empezar el compás.
3. **Primera nota**: la primera nota de la canción suele caer en un inicio de compás.
4. **Sílabas** (solo en la canción con letra, cuando ya está alineada): el
   75-85 % de las sílabas fuertes caen en el pulso.

Se prueban 8 rejillas candidatas (pulso o contratiempo x 4 posibles inicios de
compás) y gana la que más pruebas apoyan.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

SR = 22050
HOP = 64


@dataclass
class Rejilla:
    """Rejilla de compases de una canción: el compás ``c`` empieza en ``origen + c * compas``."""

    bpm: float
    origen: float          # segundos: inicio de un compás (el 0), entre 0 y la duración de un compás
    pulsos: int = 4        # pulsos por compás
    confianza: str = "alta"
    pruebas: dict = field(default_factory=dict)

    @property
    def pulso(self) -> float:
        return 60.0 / self.bpm

    @property
    def compas(self) -> float:
        return self.pulsos * self.pulso

    def tiempo(self, c: float) -> float:
        return self.origen + c * self.compas

    def compas_de(self, t):
        return (np.asarray(t) - self.origen) / self.compas

    def a_dict(self) -> dict:
        d = asdict(self)
        d["pulso"] = self.pulso
        d["compas"] = self.compas
        return d

    @classmethod
    def de_dict(cls, d: dict) -> "Rejilla":
        return cls(bpm=d["bpm"], origen=d["origen"], pulsos=d.get("pulsos", 4),
                   confianza=d.get("confianza", "alta"), pruebas=d.get("pruebas", {}))


# --------------------------------------------------------------------------- tempo

def _fuerza_tempo(o: np.ndarray, t: np.ndarray, bpms: np.ndarray) -> np.ndarray:
    """|transformada de Fourier| de la curva de ataques a la frecuencia de cada BPM."""
    out = np.empty(len(bpms))
    for i in range(0, len(bpms), 128):
        f = bpms[i:i + 128, None] / 60.0
        out[i:i + 128] = np.abs(np.exp(-2j * np.pi * f * t[None, :]) @ o)
    return out


def bpm_aproximado(y: np.ndarray, sr: int = SR) -> float:
    """BPM de toda la canción: el que mejor encaja una rejilla constante en los ataques."""
    import librosa

    h = 256
    o = librosa.onset.onset_strength(y=y, sr=sr, hop_length=h)
    o = o - o.mean()
    t = np.arange(len(o)) * h / sr
    bpms = np.arange(60, 200, 0.05)
    s = _fuerza_tempo(o, t, bpms)
    mejor = float(bpms[int(s.argmax())])
    # misma familia (x2, /2): nos quedamos con la que tenga un pico claro dentro de 80-200
    if mejor < 80:
        doble = mejor * 2
        k = np.abs(bpms - doble) < 0.6
        if k.any():
            mejor = float(bpms[k][s[k].argmax()])
    return mejor


def afinar_bpm(y: np.ndarray, sr: int, bpm0: float, a: float, b: float) -> float:
    """Afina el BPM a 0,005 dentro del tramo ``a``-``b`` (s) con ataques cada 2,9 ms."""
    import librosa

    trozo = y[int(a * sr):int(b * sr)]
    o = librosa.onset.onset_strength(y=trozo, sr=sr, hop_length=HOP)
    o = np.maximum(0, o - o.mean())
    t = np.arange(len(o)) * HOP / sr
    bpms = np.arange(bpm0 - 0.6, bpm0 + 0.6, 0.005)
    return float(bpms[int(_fuerza_tempo(o, t, bpms).argmax())])


# --------------------------------------------------------------------------- pruebas

def _ataques_banda(S, fr, lo, hi):
    e = np.log(S[(fr >= lo) & (fr < hi)].sum(0) + 1e-3)
    return np.maximum(0, np.diff(e, prepend=e[0]))


def _fase(o, t, p):
    z = np.sum(o * np.exp(2j * np.pi * t / p))
    return float((np.angle(z) / 2 / np.pi * p) % p), float(abs(z) / (o.sum() + 1e-9))


def _perfil(o, t, inicio, p, pulsos=4):
    """Media de ataques en cada medio pulso del compás (8 posiciones en 4/4)."""
    pos = ((t - inicio) / p) % pulsos * 2          # en medios pulsos
    idx = np.round(pos).astype(int) % (2 * pulsos)
    cerca = np.abs(pos - np.round(pos)) < 0.24       # +-0,12 pulsos
    return np.array([o[cerca & (idx == i)].mean() if np.any(cerca & (idx == i)) else 0.0 for i in range(2 * pulsos)])


def _estandarizar(v):
    v = np.asarray(v, dtype=float)
    return (v - v.mean()) / (v.std() + 1e-9)


def analizar(mezcla: np.ndarray, sr: int = SR, bateria: np.ndarray | None = None,
             armonia: np.ndarray | None = None, tramo: tuple[float, float] | None = None,
             bpm: float | None = None) -> Rejilla:
    """Mide BPM, pulso e inicio de compás con las tres pruebas.

    ``mezcla``, ``bateria`` y ``armonia`` (bajo + otros) son mono a ``sr``.
    ``tramo`` limita el análisis (p. ej. la parte que usa el nivel).
    """
    import librosa

    dur = len(mezcla) / sr
    a, b = tramo if tramo else (0.0, dur)
    a, b = max(0.0, a), min(dur, b)
    bpm0 = bpm or bpm_aproximado(mezcla[int(a * sr):int(b * sr)], sr)
    bpm_f = afinar_bpm(mezcla, sr, bpm0, a, b)
    p = 60.0 / bpm_f
    bar = 4 * p

    golpes = bateria if bateria is not None else mezcla
    S = np.abs(librosa.stft(golpes[int(a * sr):int(b * sr)], n_fft=1024, hop_length=HOP))
    fr = librosa.fft_frequencies(sr=sr, n_fft=1024)
    t = a + np.arange(S.shape[1]) * HOP / sr
    todo = _ataques_banda(S, fr, 0, 20000)
    bombo = _ataques_banda(S, fr, 0, 150)
    caja = _ataques_banda(S, fr, 1500, 5000)
    f0, coh = _fase(todo, t, p)

    # 8 candidatas: pulso / contratiempo x 4 inicios de compás
    cand = [((f0 + m * p / 2 + q * p) % bar, m, q) for m in (0, 1) for q in range(4)]

    # prueba 1: golpes
    pg = []
    for ini, _, _ in cand:
        K, C = _perfil(bombo, t, ini, p), _perfil(caja, t, ini, p)
        nk, nc = K.mean() + 1e-9, C.mean() + 1e-9
        enteros = slice(0, 8, 2)
        medios = slice(1, 8, 2)
        s = ((K[0] + K[4]) - (K[2] + K[6])) / nk + ((C[2] + C[6]) - (C[0] + C[4])) / nc
        s += 2 * (K[enteros].mean() - K[medios].mean()) / nk + (C[enteros].mean() - C[medios].mean()) / nc
        pg.append(s)

    # prueba 2: cambios de acorde
    arm = armonia if armonia is not None else mezcla
    pa = [0.0] * 8
    try:
        Cr = librosa.feature.chroma_cqt(y=arm, sr=sr, hop_length=256)
        Cr = Cr / (np.linalg.norm(Cr, axis=0) + 1e-9)
        w = max(2, int(p * 0.8 * sr / 256))
        cambio = {}
        for mitad in range(8):          # medio pulso dentro del compás, desde f0
            dd = []
            for c in range(int((a - f0) / bar) + 1, int((b - f0) / bar) - 1):
                i = int((f0 + c * bar + mitad * p / 2) * sr / 256)
                if i - w < 0 or i + w > Cr.shape[1]:
                    continue
                L, R = Cr[:, i - w:i].mean(1), Cr[:, i:i + w].mean(1)
                dd.append(1 - L @ R / (np.linalg.norm(L) * np.linalg.norm(R) + 1e-9))
            cambio[mitad] = float(np.mean(dd)) if dd else 0.0
        media = np.mean(list(cambio.values())) + 1e-9
        pa = [(cambio[(m + 2 * q) % 8] - media) / media for _, m, q in cand]
    except Exception:
        pass

    # prueba 3: primera nota
    pn = [0.0] * 8
    on = librosa.onset.onset_detect(y=mezcla, sr=sr, hop_length=HOP, units="time", delta=0.1)
    rms = librosa.feature.rms(y=mezcla, hop_length=512)[0]
    umbral = 0.05 * rms.max()
    primera = None
    for x in on:
        i = int(x * sr / 512)
        if rms[i:i + 20].max(initial=0) > umbral:
            primera = float(x)
            break
    if primera is not None:
        for j, (ini, _, _) in enumerate(cand):
            pos = ((primera - ini) / p) % 4
            dist_compas = min(pos, 4 - pos)
            dist_pulso = abs(pos - round(pos))
            pn[j] = 1.0 if dist_compas < 0.15 else (0.2 if dist_pulso < 0.15 else -1.0)

    total = _estandarizar(pg) + _estandarizar(pa) + 0.5 * _estandarizar(pn)
    j = int(np.argmax(total))
    votos = {
        "golpes": int(np.argmax(pg)) == j,
        "acordes": int(np.argmax(pa)) == j,
        "primera_nota": pn[j] >= 1.0,
    }
    n = sum(votos.values())
    confianza = "alta" if n >= 2 and votos["golpes"] else ("media" if n >= 2 or votos["golpes"] else "baja")
    origen = cand[j][0] % bar
    orden = np.argsort(-total)
    return Rejilla(
        bpm=round(bpm_f, 3), origen=round(float(origen), 4), confianza=confianza,
        pruebas={
            "votos": votos, "coinciden": n, "coherencia_pulso": round(coh, 3),
            "contratiempo": bool(cand[j][1]), "primera_nota": primera,
            "candidatas": [{"origen": round(float(cand[k][0]), 4), "puntos": round(float(total[k]), 2)} for k in orden[:4]],
        })


def prueba_silabas(rejilla: Rejilla, tiempos_fuertes, adelanto: float = 0.03) -> dict:
    """% de sílabas fuertes en el pulso y a contratiempo con esta rejilla.

    ``adelanto``: el alineador marca el comienzo de la consonante; el golpe de la
    sílaba (la vocal) llega unos 30 ms después.
    """
    q = ((np.asarray(tiempos_fuertes) + adelanto - rejilla.origen) / rejilla.pulso) % 1
    if len(q) == 0:
        return {"en_pulso": None, "contratiempo": None, "n": 0}
    return {"en_pulso": round(float(np.mean(np.minimum(q, 1 - q) < 0.15)), 3),
            "contratiempo": round(float(np.mean(np.abs(q - 0.5) < 0.15)), 3), "n": int(len(q))}


def corregir_con_silabas(rejilla: Rejilla, tiempos_fuertes) -> Rejilla:
    """Cuarta prueba: si las sílabas fuertes caen claramente a contratiempo, la rejilla
    está medio pulso mal (el error de Shape of You) y se mueve medio pulso."""
    r = prueba_silabas(rejilla, tiempos_fuertes)
    rejilla.pruebas["silabas"] = r
    if r["n"] >= 12 and r["contratiempo"] is not None and r["contratiempo"] > r["en_pulso"] + 0.15:
        rejilla.origen = round((rejilla.origen + rejilla.pulso / 2) % rejilla.compas, 4)
        rejilla.pruebas["corregida_medio_pulso"] = True
        rejilla.pruebas["silabas"] = prueba_silabas(rejilla, tiempos_fuertes)
    return rejilla
