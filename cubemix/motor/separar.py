"""Separar la voz y las pistas con IA.

* **Voz** de la canción con letra: BS-Roformer (``model_bs_roformer_ep_317_sdr_12.9755``)
  con audio-separator, opciones por defecto. Es la que mejor suena. Si falla o
  el usuario lo elige, Demucs ``htdemucs_ft``.
* **Pistas para medir** (batería, bajo, otros, melodía) de las dos canciones:
  Demucs ``htdemucs_ft`` con ``shifts=2, overlap=0.25``. Solo se usan para medir
  ritmo, acordes y partes, nunca suenan en el mashup. Sin gráfica NVIDIA se usa
  ``htdemucs`` sin shifts (unas 4 veces más rápido).
"""

from __future__ import annotations

import logging
import random
import sys
from pathlib import Path

import numpy as np

from .. import rutas
from . import audio

ROFORMER = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"


def dispositivo() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def voz_roformer(entrada: Path, carpeta: Path) -> tuple[Path, Path]:
    """Devuelve (voz.wav, instrumental.wav)."""
    from audio_separator.separator import Separator

    if sys.platform == "darwin":
        # En Mac, audio-separator usaría la gráfica (MPS) y pide un torch más nuevo que el
        # nuestro para ello: con el procesador va más lento, pero el resultado es el mismo.
        import torch

        torch.backends.mps.is_available = lambda: False

    carpeta.mkdir(parents=True, exist_ok=True)
    tmp = carpeta / "_roformer"
    tmp.mkdir(exist_ok=True)
    sep = Separator(model_file_dir=str(rutas.modelos() / "audio-separator"), output_dir=str(tmp),
                    output_format="WAV", log_level=logging.WARNING)
    sep.load_model(model_filename=ROFORMER)
    salidas = [tmp / Path(f).name for f in sep.separate(str(entrada))]
    voz = next(f for f in salidas if "(vocals)" in f.name.lower())
    inst = next(f for f in salidas if "(instrumental)" in f.name.lower())
    destino_voz, destino_inst = carpeta / "voz.wav", carpeta / "instrumental.wav"
    voz.replace(destino_voz)
    inst.replace(destino_inst)
    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()
    return destino_voz, destino_inst


def pistas_demucs(entrada: Path, carpeta: Path, prefijo: str, x: np.ndarray | None = None) -> dict[str, Path]:
    """Separa en batería, bajo, otros y voz/melodía. Devuelve ``{nombre: ruta}``."""
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    dev = dispositivo()
    modelo = get_model("htdemucs_ft" if dev == "cuda" else "htdemucs").to(dev).eval()
    if x is None:
        x = audio.cargar(entrada, sr=audio.SR)
    w = torch.tensor(x)
    ref = w.mean(0)
    mu, sd = ref.mean(), ref.std()
    # shifts mueve el audio un trozo al azar en cada pasada: con la semilla fija, analizar
    # dos veces la misma canción da las mismas pistas (y las mismas partes)
    random.seed(0)
    torch.manual_seed(0)
    with torch.no_grad():
        o = apply_model(modelo, ((w - mu) / sd)[None], device=dev, shifts=2 if dev == "cuda" else 0,
                        overlap=0.25, progress=False)[0].cpu() * sd + mu
    out = {}
    nombres = {"drums": "bateria", "bass": "bajo", "other": "otros", "vocals": "voz"}
    for n, s in zip(modelo.sources, o):
        out[nombres.get(n, n)] = audio.guardar(carpeta / f"{prefijo}_{nombres.get(n, n)}.wav", s.numpy())
    del modelo
    if dev == "cuda":
        torch.cuda.empty_cache()
    return out


def voz_demucs(entrada: Path, carpeta: Path) -> tuple[Path, Path]:
    """Alternativa a Roformer: la voz de Demucs, y el resto sumado como instrumental."""
    p = pistas_demucs(entrada, carpeta, "_demucs")
    voz = audio.cargar(p["voz"])
    resto = sum(audio.cargar(p[k]) for k in ("bateria", "bajo", "otros"))
    v, i = audio.guardar(carpeta / "voz.wav", voz), audio.guardar(carpeta / "instrumental.wav", resto)
    for f in p.values():
        f.unlink(missing_ok=True)
    return v, i
