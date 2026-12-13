"""Leer, escribir, exportar y medir audio.

Todo el motor trabaja a 44,1 kHz con arrays float de forma ``(canales, muestras)``.

Sobre el sync: el MP3 de GD se decodifica con librosa (libsndfile/mpg123, que
respeta el retardo del codificador que indica la cabecera LAME) y el mashup se
exporta con ffmpeg/libmp3lame, que escribe esa misma cabecera. Así, decodificado
de la misma forma, el mashup empieza en la misma muestra y dura lo mismo que el
original: sync 0 ms.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from .. import rutas

SR = 44100


def cargar(ruta, sr: int = SR, mono: bool = False) -> np.ndarray:
    """Carga un audio a ``sr`` Hz. En estéreo devuelve siempre 2 canales."""
    import librosa

    x, _ = librosa.load(str(ruta), sr=sr, mono=mono)
    if not mono and x.ndim == 1:
        x = np.stack([x, x])
    if not mono and x.shape[0] > 2:
        x = x[:2]
    return x.astype(np.float32)


def guardar(ruta, x: np.ndarray, sr: int = SR, flotante: bool = True) -> Path:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    datos = x.T if x.ndim == 2 else x
    sf.write(str(ruta), datos.astype(np.float32), sr, subtype="FLOAT" if flotante else "PCM_16")
    return ruta


def exportar_mp3(x: np.ndarray, ruta, sr: int = SR, kbps: int = 320) -> Path:
    """Exporta a MP3 con libmp3lame (como el mashup aprobado: WAV float -> 320 kbps)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "mezcla.wav"
        guardar(wav, x, sr)
        ejecutar_ffmpeg(["-i", str(wav), "-c:a", "libmp3lame", "-b:a", f"{kbps}k", str(ruta)])
    return ruta


def ejecutar_ffmpeg(args: list[str]) -> None:
    creacion = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    r = subprocess.run([rutas.ffmpeg(), "-y", "-v", "error", *args], capture_output=True, text=True,
                       creationflags=creacion)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg ha fallado: {r.stderr.strip()[-500:]}")


def estirar_tiempo(entrada, salida, velocidad: float) -> np.ndarray:
    """Cambia la velocidad SIN cambiar el tono con el atempo de ffmpeg (WSOLA).

    Es lo que suena más natural en la voz para cambios pequeños: los vocoder de
    fase la dejan robótica. ``velocidad`` > 1 acelera (dura menos).
    """
    filtros = []
    v = float(velocidad)
    # atempo acepta 0,5..100; para valores más bajos se encadena
    while v < 0.5:
        filtros.append("atempo=0.5")
        v /= 0.5
    filtros.append(f"atempo={v:.9f}")
    ejecutar_ffmpeg(["-i", str(entrada), "-af", ",".join(filtros), "-c:a", "pcm_f32le", str(salida)])
    y, _ = sf.read(str(salida), dtype="float32", always_2d=True)
    return y.T


def lufs(x: np.ndarray, sr: int = SR) -> float:
    """Sonoridad integrada (LUFS). Para trozos en silencio devuelve -40."""
    import pyloudnorm as pl

    x = np.atleast_2d(x)
    n = int(0.42 * sr)
    if x.shape[-1] < n:
        x = np.pad(x, ((0, 0), (0, n - x.shape[-1])))
    v = pl.Meter(sr, block_size=0.4).integrated_loudness(x.T.astype(np.float64))
    return float(v) if np.isfinite(v) else -40.0


def limitador_suave(x: np.ndarray, sr: int = SR, techo: float = 0.985, rodilla: float = 0.78) -> tuple[np.ndarray, dict]:
    """Limitador transparente: baja la ganancia con anticipación y redondea los picos.

    1. Ganancia con anticipación (6 ms) para que los picos no pasen de 1,3.
    2. Sobremuestreo x4 y saturación suave (tanh) a partir de ``rodilla`` hasta ``techo``.
    Es lo que se usaba en el montaje a mano, tanto al cambiar de tono la canción
    (los picos suben) como en la mezcla final.
    """
    import librosa
    from scipy.ndimage import minimum_filter1d, uniform_filter1d

    x = np.asarray(x, dtype=np.float32)
    n = x.shape[-1]
    pico = np.abs(x).max(0)
    w = int(0.006 * sr)
    g = minimum_filter1d(np.minimum(1, 1.3 / np.maximum(pico, 1e-9)), 2 * w + 1)
    largo = int(0.06 * sr)
    g = np.minimum(uniform_filter1d(g, 2 * w + 1), uniform_filter1d(minimum_filter1d(g, largo), largo)).astype(np.float32)
    y = np.empty_like(x)
    # por trozos para no gastar mucha memoria con el sobremuestreo
    trozo, borde = 30 * sr, sr // 2
    for i0 in range(0, n, trozo):
        a, b = max(0, i0 - borde), min(n, i0 + trozo + borde)
        up = librosa.resample(x[:, a:b] * g[a:b], orig_sr=sr, target_sr=4 * sr, res_type="soxr_hq")
        au = np.abs(up)
        up = np.sign(up) * np.where(au > rodilla, rodilla + (techo - rodilla) * np.tanh((au - rodilla) / (techo - rodilla)), au)
        down = librosa.resample(up, orig_sr=4 * sr, target_sr=sr, res_type="soxr_hq")
        down = down[:, : b - a]
        y[:, i0:min(n, i0 + trozo)] = down[:, i0 - a:i0 - a + min(trozo, n - i0)]
    info = {"reduccion_max_db": round(float(20 * np.log10(max(g.min(), 1e-9))), 2), "pico": round(float(np.abs(y).max()), 3)}
    return y, info


def envolvente_agudos(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """Envolvente de la banda 2-8 kHz: marca muy bien los golpes (sirve para medir desfases)."""
    from scipy.signal import butter, sosfiltfilt

    sos = butter(4, [2000, 8000], btype="band", fs=sr, output="sos")
    mono = x.mean(0) if x.ndim == 2 else x
    return np.abs(sosfiltfilt(sos, mono)).astype(np.float32)


def retrasos(ref: np.ndarray, otra: np.ndarray, sr: int = SR, paso: float = 2.0, ventana: float = 4.0,
             maximo: float = 0.15) -> np.ndarray:
    """Retraso de ``otra`` respecto a ``ref`` cada ``paso`` segundos.

    Devuelve filas ``(centro_s, retraso_s, parecido)``; positivo = ``otra`` va tarde.
    """
    e0, e1 = envolvente_agudos(ref, sr), envolvente_agudos(otra, sr)
    n = min(len(e0), len(e1))
    filas = []
    L = int(maximo * sr)
    for t0 in np.arange(0, n / sr - ventana, paso):
        sl = slice(int(t0 * sr), int((t0 + ventana) * sr))
        a0, a1 = e0[sl].astype(np.float64), e1[sl].astype(np.float64)
        if a0.std() < 1e-4 or a1.std() < 1e-4:
            continue
        m = 2 ** int(np.ceil(np.log2(len(a0) * 2)))
        c = np.fft.irfft(np.fft.rfft(a1, m) * np.conj(np.fft.rfft(a0, m)), m)
        cc = np.concatenate([c[-L:], c[: L + 1]])
        i = int(cc.argmax()) - L
        filas.append((t0 + ventana / 2, i / sr, cc.max() / (np.sqrt((a0 @ a0) * (a1 @ a1)) + 1e-12)))
    return np.array(filas).reshape(-1, 3)
