"""Dónde guarda CubeMix cada cosa.

CubeMix es portable: todo va dentro de su carpeta, en ``datos/``, salvo que la
variable de entorno ``CUBEMIX_DATOS`` diga otra carpeta.

    datos/
      motor/        librerías del motor (torch, librosa...) instaladas por "Preparar"
      modelos/      modelos de IA descargados (Whisper, BS-Roformer, Demucs, wav2vec2)
      proyectos/    un subdirectorio por mashup
      cache/        lista de Song File Hub, canciones de Newgrounds descargadas
      subidas/      canciones elegidas desde el navegador (Linux, o Mac sin ventana propia)
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent / "web"
SISTEMA = "windows" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux")


def datos() -> Path:
    return Path(os.environ.get("CUBEMIX_DATOS") or RAIZ / "datos")


def carpeta(nombre: str) -> Path:
    p = datos() / nombre
    p.mkdir(parents=True, exist_ok=True)
    return p


def motor() -> Path:
    return carpeta("motor")


def modelos() -> Path:
    """Modelos de IA (``datos/modelos``; ``CUBEMIX_MODELOS`` lo cambia, para pruebas)."""
    otra = os.environ.get("CUBEMIX_MODELOS")
    if otra:
        Path(otra).mkdir(parents=True, exist_ok=True)
        return Path(otra)
    return carpeta("modelos")


def proyectos() -> Path:
    return carpeta("proyectos")


def cache() -> Path:
    return carpeta("cache")


def subidas() -> Path:
    return carpeta("subidas")


def abrir(ruta: Path) -> None:
    """Abre una carpeta en el explorador de archivos del sistema."""
    if SISTEMA == "windows":
        os.startfile(str(ruta))  # noqa: S606  (solo cuando el usuario pulsa el botón)
    else:
        subprocess.Popen(["open" if SISTEMA == "mac" else "xdg-open", str(ruta)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ffmpeg() -> str:
    """El ffmpeg que usa el motor, por orden:

    1. ``CUBEMIX_FFMPEG`` (para pruebas);
    2. ``herramientas/ffmpeg[.exe]`` (copia de desarrollo);
    3. ``datos/motor/bin/ffmpeg[.exe]``, el que instala "Preparar" (sale del paquete imageio-ffmpeg);
    4. el del sistema.
    """
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    for c in (os.environ.get("CUBEMIX_FFMPEG"), RAIZ / "herramientas" / exe, motor() / "bin" / exe):
        if c and Path(c).exists():
            return str(c)
    sistema = shutil.which("ffmpeg")
    if sistema:
        return sistema
    raise FileNotFoundError("No encuentro ffmpeg. Vuelve a abrir CubeMix para que lo prepare.")


def activar_motor() -> None:
    """Añade ``datos/motor`` (las librerías que instala "Preparar") a ``sys.path``.

    El Python que va dentro del zip tiene un archivo ``._pth`` y por eso no lee
    ``PYTHONPATH``: hay que añadirlo desde el código, antes de importar numpy o torch.
    """
    import site

    m = str(motor())
    if m not in sys.path:
        site.addsitedir(m)


def python_motor() -> str:
    """El intérprete que ejecuta el motor: el mismo que la ventana."""
    exe = Path(sys.executable)
    # pythonw.exe no tiene consola: para el motor (que escribe progreso por stdout) usamos python.exe
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def entorno_motor() -> dict:
    """Variables de entorno para el proceso del motor: dónde están las librerías y los modelos."""
    env = dict(os.environ)
    extra = [str(RAIZ), str(motor())]
    env["PYTHONPATH"] = os.pathsep.join(extra + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    m = modelos()
    env.setdefault("HF_HOME", str(m / "huggingface"))
    env.setdefault("TORCH_HOME", str(m / "torch"))
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONNOUSERSITE"] = "1"          # que no se cuelen librerías de otro Python del usuario
    if SISTEMA == "linux":
        # faster-whisper (CTranslate2) busca las librerías de CUDA por nombre: están en los
        # paquetes nvidia-* que instala torch. Tiene que ir en LD_LIBRARY_PATH antes de arrancar.
        libs = sorted(glob.glob(str(motor() / "nvidia" / "*" / "lib")))
        if libs:
            env["LD_LIBRARY_PATH"] = os.pathsep.join(libs + ([env["LD_LIBRARY_PATH"]] if env.get("LD_LIBRARY_PATH") else []))
    return env
