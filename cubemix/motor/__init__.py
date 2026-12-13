"""El motor de CubeMix: análisis y montaje. Necesita las librerías de ``requisitos/motor.txt``."""

import os
import warnings

from .. import rutas

rutas.activar_motor()      # numpy, torch... instalados por "Preparar" en datos/motor
# los modelos se guardan dentro de CubeMix (datos/modelos), no en la carpeta del usuario
os.environ.setdefault("HF_HOME", str(rutas.modelos() / "huggingface"))
os.environ.setdefault("TORCH_HOME", str(rutas.modelos() / "torch"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
warnings.filterwarnings("ignore")

# audio-separator busca ffmpeg en el PATH: le ponemos delante el de CubeMix
try:
    os.environ["PATH"] = os.path.dirname(rutas.ffmpeg()) + os.pathsep + os.environ.get("PATH", "")
except FileNotFoundError:
    pass
