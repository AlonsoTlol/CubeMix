"""Montar el mashup: el mismo proceso que el montaje a mano aprobado (Maths x Blinding Lights v4).

1. **Tono de la canción de GD** (solo si hace falta): la canción ENTERA, de principio
   a fin, con ``pedalboard.time_stretch`` (estirado 1,0 + cambio de tono). Eso la
   desplaza de forma irregular (hasta ~76 ms), así que se mide el retraso cada 2 s
   con la envolvente de 2-8 kHz y se corrige; y como los picos suben, limitador
   suave a toda la canción.
2. **Voz estirada** con ffmpeg ``atempo`` (WSOLA, sin cambiar el tono), y se mide
   cuánto la desplaza el estirado (+8 a +12 ms) para compensarlo.
3. **Cada clip**: fundidos cortos, filtros, compresor, ecualización, de-esser,
   nivel relativo a la música que suena debajo (según la zona) y saturación suave.
4. **Mezcla**: reverb y eco, se aparta la banda 280-5200 Hz de la música solo
   mientras suena la voz (menos en los drops) y limitador. Fuera de donde hay voz
   y fuera del tramo, la canción queda exactamente igual.
"""

from __future__ import annotations

import numpy as np

from . import audio
from .audio import SR

# nivel de la voz respecto a los LUFS de la música en ese trozo, por zona
NIVEL = {"s": -0.6, "m": -1.2, "d": -1.6}
REVERB = {"s": 0.17, "m": 0.08, "d": 0.10}
# cuánto se aparta la banda de la voz en la música (1 = del todo, según la parte)
APARTAR = {"suave": 0.45, "intro": 0.8, "media": 0.8, "drop": 0.7, "final": 0.7}


# --------------------------------------------------------------------------- tono

def cambiar_tono(base: np.ndarray, semitonos: float, progreso=None) -> tuple[np.ndarray, dict]:
    """Cambia el tono de la canción ENTERA sin cambiar su velocidad, y la deja clavada en su sitio."""
    import pedalboard as pb
    from scipy.ndimage import median_filter

    if not semitonos:
        return base.astype(np.float32), {"semitonos": 0}
    P = pb.time_stretch(base.astype(np.float32), SR, stretch_factor=1.0, pitch_shift_in_semitones=float(semitonos),
                        high_quality=True, preserve_formants=False)
    if progreso:
        progreso(0.5)
    n = base.shape[1]
    r = audio.retrasos(base, P)
    ok = r[:, 2] > 0.5
    if ok.sum() >= 3:
        d = np.interp(np.arange(n) / SR, r[ok, 0], median_filter(r[ok, 1], 5))
        fuente = (np.arange(n) / SR + d) * SR
        Q = np.stack([np.interp(fuente, np.arange(P.shape[1]), ch) for ch in P]).astype(np.float32)
    else:
        Q = P[:, :n]
    r2 = audio.retrasos(base, Q)
    ok2 = r2[:, 2] > 0.5
    if progreso:
        progreso(0.75)
    Q, lim = audio.limitador_suave(Q)
    info = {"semitonos": semitonos,
            "retraso_antes_ms": round(float(np.abs(r[ok, 1]).max()) * 1000, 1) if ok.any() else None,
            "retraso_despues_ms": round(float(np.median(np.abs(r2[ok2, 1]))) * 1000, 1) if ok2.any() else None,
            "retraso_despues_max_ms": round(float(np.abs(r2[ok2, 1]).max()) * 1000, 1) if ok2.any() else None,
            "limitador": lim}
    return Q[:, :n], info


# --------------------------------------------------------------------------- voz

def deriva(voz_original: np.ndarray, estirada: np.ndarray, velocidad: float) -> float:
    """Cuánto va tarde (s) la voz estirada respecto a donde debería estar."""
    import librosa

    env = lambda y: np.log(librosa.feature.rms(y=y, frame_length=512, hop_length=128)[0] + 1e-3)
    o, v = env(voz_original), env(estirada.mean(0) if estirada.ndim == 2 else estirada)
    to, tv = np.arange(len(o)) * 128 / SR, np.arange(len(v)) * 128 / SR
    dur = len(voz_original) / SR
    r = []
    for c in np.arange(10, max(11, dur - 10), 6):
        g = np.arange(c, c + 4, 0.001)
        e = np.interp(g, to, o)
        if e.std() > 0.3:
            mejor = max((np.corrcoef(e, np.interp(g / velocidad + d, tv, v))[0, 1], d) for d in np.arange(-0.05, 0.051, 0.002))
            r.append(mejor[1])
    return float(np.median(r)) if r else 0.0


def estirar_voz(voz_wav, salida_wav, velocidad: float) -> tuple[np.ndarray, float]:
    """Voz al tempo del nivel (sin cambiar el tono) y su adelanto de compensación (s)."""
    V = audio.estirar_tiempo(voz_wav, salida_wav, velocidad)
    original = audio.cargar(voz_wav, mono=True)
    return V, -deriva(original, V, velocidad)


# --------------------------------------------------------------------------- clips

def _procesar_clip(x: np.ndarray, zona: str, objetivo_lufs: float) -> np.ndarray:
    import pedalboard as pb
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import fftconvolve, firwin

    fx = [pb.HighpassFilter(90), pb.HighpassFilter(80), pb.Compressor(-26, 2.4, 8, 120), pb.PeakFilter(280, -2.5, 0.9),
          pb.PeakFilter(3000, 3.0 if zona in "dm" else 1.5, 0.8), pb.HighShelfFilter(8000, 2.0)]
    y = pb.Pedalboard(fx)(np.pad(x, ((0, 0), (0, 2205))).astype(np.float32), SR)
    paso_bajo = firwin(257, 5500, fs=SR)
    for c in range(y.shape[0]):           # de-esser
        s = y[c] - fftconvolve(y[c], paso_bajo, "same")
        e, r = gaussian_filter1d(np.abs(s), 200), gaussian_filter1d(np.abs(y[c]), 200) + 1e-6
        y[c] -= s * np.clip((e / r - 0.4) * 1.5, 0, 0.55)
    y = y * 10 ** ((objetivo_lufs - audio.lufs(y)) / 20)
    activo = np.abs(y) > 1e-3
    if activo.any():
        u = 3.2 * np.sqrt(np.mean(y[activo] ** 2))
        ay = np.abs(y)
        y = np.sign(y) * np.where(ay > u * 0.7, u * 0.7 + u * 0.3 * np.tanh((ay - u * 0.7) / (u * 0.3)), ay)
    return y.astype(np.float32)


def construir_voz(base: np.ndarray, V: np.ndarray, adelanto: float, clips: list[dict], mapa, fin_tramo: float,
                  progreso=None, extra_db: float = 0.0) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Coloca y procesa cada clip. Devuelve (voz con efectos, voz seca, informe por clip).
    ``extra_db``: «volumen de la voz» de las preferencias, sobre el nivel automático."""
    import pedalboard as pb

    N = base.shape[1]
    vel = mapa.velocidad
    pulso = mapa.gd.pulso
    seco, dly, rev = (np.zeros((2, N), np.float32) for _ in range(3))
    info = []
    pre = 0.25
    for n, c in enumerate(clips):
        a, b, k, z = c["a"], c["b"], c["k"], c.get("zona", "m")
        i0 = max(0, int(round((a - pre) / vel * SR)))
        x = V[:, i0:int((b + pre) / vel * SR)].copy()
        if x.shape[1] < 100:
            continue
        t = i0 / SR * vel + np.arange(x.shape[1]) / SR * vel
        x *= (np.clip((t - a + 0.012) / 0.012, 0, 1) * np.clip((b + 0.04 - t) / 0.04, 0, 1)).astype(np.float32)
        ini, fin = mapa.destino(a, k), mapa.destino(b, k)
        musica = audio.lufs(base[:, int(max(0, ini - 0.3) * SR):int(max(0, fin + 0.3) * SR)])
        objetivo = musica + NIVEL.get(z, -1.2) + float(c.get("db", 0)) + extra_db
        y = _procesar_clip(x, z, objetivo)
        j = int(round((mapa.destino(i0 / SR * vel, k) + adelanto) * SR))
        if j < 0:
            y, j = y[:, -j:], 0
        m = min(y.shape[1], N - j)
        if m <= 0:
            continue
        y = y[:, :m]
        seco[:, j:j + m] += y
        rev[:, j:j + m] += y * REVERB.get(z, 0.1)
        eco = float(c.get("eco", 0))
        if eco:
            q = int((fin - 0.6) * SR) - j
            dly[:, j:j + m] += y * np.clip((np.arange(m) - q) / (0.1 * SR), 0, 1).astype(np.float32) * eco
        info.append({"id": c.get("id", n), "ini": round(ini, 3), "fin": round(fin, 3), "musica_lufs": round(musica, 1),
                     "voz_lufs": round(objetivo, 1)})
        if progreso:
            progreso((n + 1) / len(clips))
    eco = np.zeros((2, N), np.float32)
    xd = pb.Pedalboard([pb.HighpassFilter(350), pb.LowpassFilter(4200)])(dly.mean(0).astype(np.float32), SR)
    for n in range(1, 5):
        k = int(n * 0.75 * pulso * SR)
        if k >= N:
            break
        eco[n % 2, k:] += xd[:-k] * 0.42 * 0.6 ** (n - 1)
        eco[1 - n % 2, k:] += xd[:-k] * 0.15 * 0.6 ** (n - 1)
    rv = pb.Pedalboard([pb.HighpassFilter(300), pb.Reverb(room_size=0.62, damping=0.55, wet_level=1, dry_level=0, width=1),
                        pb.LowpassFilter(8000)])(rev, SR)
    f = np.clip((fin_tramo - 0.02 - np.arange(N) / SR) / 1.2, 0, 1).astype(np.float32)
    return (seco + eco + rv) * f, seco * f, info


# --------------------------------------------------------------------------- mezcla

def mezclar(base: np.ndarray, voz: np.ndarray, seco: np.ndarray, partes: list[dict], mapa,
            tramo: tuple[float, float]) -> tuple[np.ndarray, dict]:
    """Mezcla final. Fuera de la voz y fuera del tramo devuelve ``base`` sin tocar."""
    from scipy.ndimage import uniform_filter1d
    from scipy.signal import fftconvolve, firwin

    N = base.shape[1]
    m = base.astype(np.float32)
    ini_t, fin_t = tramo
    # envolvente de "hay voz" (ataque 15 ms, caída 200 ms)
    nivel = uniform_filter1d(np.abs(seco).max(0), int(0.03 * SR))
    on = (nivel > 10 ** (-32 / 20)).astype(float)[::64]
    ka, kr = np.exp(-64 / (0.015 * SR)), np.exp(-64 / (0.20 * SR))
    o, v = np.zeros(len(on)), 0.0
    for i, x in enumerate(on):
        v = x + (v - x) * (ka if x > v else kr)
        o[i] = v
    e = np.interp(np.arange(N), np.arange(len(o)) * 64, o).astype(np.float32)
    # cuánto se aparta la música según la parte
    fz = np.full(N, 0.8, np.float32)
    for p in partes:
        a, b = int(mapa.gd.tiempo(p["ini"]) * SR), int(mapa.gd.tiempo(p["fin"]) * SR)
        fz[max(0, a):max(0, b)] = APARTAR.get(p["tipo"], 0.8)
    banda = fftconvolve(m.mean(0), firwin(2047, [280, 5200], fs=SR, pass_zero=False), "same").astype(np.float32)
    ef = e * fz
    mz = (m - banda * (1 - 10 ** (-4.5 / 20 * ef))) * 10 ** (-2.2 / 20 * ef) + voz
    out, lim = audio.limitador_suave(mz)
    t = np.arange(N) / SR
    act = uniform_filter1d((uniform_filter1d(np.abs(voz).max(0), 2205) > 1e-4).astype(np.float32), int(0.2 * SR))
    q = np.clip(act * 2, 0, 1) * np.clip((fin_t - t) / 0.04, 0, 1) * np.clip((t - ini_t) / 0.04, 0, 1)
    q = q.astype(np.float32)
    out = out * q + m * (1 - q)
    return out, {"limitador": lim, "pico": round(float(np.abs(out).max()), 3), "pico_base": round(float(np.abs(m).max()), 3)}
