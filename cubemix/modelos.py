"""Descarga los modelos de IA (lo llama "Preparar"). Escribe ``i/n texto`` por cada paso.

    python -m cubemix.modelos
"""

from __future__ import annotations

import sys


def main() -> int:
    from .motor import letra, separar  # configura HF_HOME/TORCH_HOME dentro de datos/modelos

    import torch
    from huggingface_hub import snapshot_download

    cuda = torch.cuda.is_available()
    pasos = [
        ("Whisper " + ("large-v3" if cuda else "medium"),
         lambda: snapshot_download("Systran/faster-whisper-" + ("large-v3" if cuda else "medium"), allow_patterns=WHISPER)),
        ("BS-Roformer (voz)", _roformer),
        ("Demucs (pistas)", _demucs),
        ("Alineador inglés", lambda: alineador(letra.ALINEADORES["en"])),
        ("Alineador español", lambda: alineador(letra.ALINEADORES["es"])),
    ]
    for i, (nombre, f) in enumerate(pasos):
        print(f"{i}/{len(pasos)} {nombre}", flush=True)
        f()
    print(f"{len(pasos)}/{len(pasos)} listo", flush=True)
    return 0


# Solo los archivos que se usan. Los repositorios traen además registros de evaluación
# con nombres larguísimos que pasan del límite de 260 caracteres de Windows, y pesos
# para otras librerías (flax, modelo de lenguaje) que ocupan más de 1 GB.
WHISPER = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
ALINEADOR = ["config.json", "preprocessor_config.json", "vocab.json", "special_tokens_map.json",
             "tokenizer_config.json", "added_tokens.json"]


def alineador(repo: str) -> str:
    """Descarga un alineador wav2vec2: configuración, vocabulario y los pesos de PyTorch
    (``model.safetensors`` si lo hay; si no, ``pytorch_model.bin``)."""
    from huggingface_hub import HfApi, snapshot_download

    archivos = set(HfApi().list_repo_files(repo))
    pesos = "model.safetensors" if "model.safetensors" in archivos else "pytorch_model.bin"
    return snapshot_download(repo, allow_patterns=ALINEADOR + [pesos])


def _roformer():
    import logging

    from audio_separator.separator import Separator

    from . import rutas
    from .motor.separar import ROFORMER

    Separator(model_file_dir=str(rutas.modelos() / "audio-separator"), output_dir=str(rutas.cache()),
              log_level=logging.WARNING).load_model(model_filename=ROFORMER)


def _demucs():
    import torch
    from demucs.pretrained import get_model

    get_model("htdemucs_ft" if torch.cuda.is_available() else "htdemucs")


if __name__ == "__main__":
    sys.exit(main())
