"""Pantalla "Preparar": instala el motor de IA la primera vez.

El zip de CubeMix es pequeño (Python + la ventana). Lo pesado se descarga aquí,
una sola vez, dentro de ``datos/``:

1. Mira si hay una gráfica NVIDIA (``nvidia-smi``).
2. Instala torch con CUDA 12.8 (unos 2,5 GB) o sin CUDA (unos 200 MB), el resto
   de librerías del motor con las versiones probadas (``requisitos/motor-fijado.txt``)
   y ffmpeg (paquete imageio-ffmpeg, se copia a ``datos/motor/bin/ffmpeg.exe``),
   todo en ``datos/motor``. Solo paquetes ya compilados (``--only-binary``): el
   Python del zip no puede compilar nada.
3. Descarga los modelos de IA en ``datos/modelos``: Whisper (large-v3 con
   NVIDIA, medium sin ella), BS-Roformer, Demucs y los alineadores de inglés y
   español. Los demás idiomas se descargan solos la primera vez que hagan falta.

Si se corta, se puede repetir: pip y las descargas siguen donde iban.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import time

from . import rutas

SIN_VENTANA = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
INDICE = {"cuda": "https://download.pytorch.org/whl/cu128", "cpu": "https://download.pytorch.org/whl/cpu"}


def hay_nvidia() -> str | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True,
                           timeout=15, creationflags=SIN_VENTANA)
        nombre = r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None
        return nombre
    except Exception:
        return None


def _pip(args: list[str], emitir, ini: float, fin: float, total_aprox: int) -> None:
    cmd = [rutas.python_motor(), "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
           "--progress-bar", "off", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace", creationflags=SIN_VENTANA, env=rutas.entorno_motor())
    vistos = 0
    for linea in p.stdout:
        linea = linea.strip()
        m = re.match(r"(Collecting|Downloading|Using cached|Installing collected)\s+(\S+)", linea)
        if m:
            vistos += 1
            emitir({"evento": "progreso", "valor": round(ini + (fin - ini) * min(0.95, vistos / total_aprox), 4),
                    "paso": "librerias", "detalle": m.group(2)[:60]})
    if p.wait() != 0:
        raise RuntimeError("No se han podido instalar las librerías (¿sin internet?). Mira datos/registros.")


def _poner_ffmpeg(destino: str) -> None:
    """Copia el ffmpeg de imageio-ffmpeg a ``datos/motor/bin/ffmpeg.exe`` (audio-separator lo busca por nombre)."""
    hallados = sorted(glob.glob(os.path.join(destino, "imageio_ffmpeg", "binaries", "ffmpeg-*")))
    if not hallados:
        raise RuntimeError("No ha llegado ffmpeg (paquete imageio-ffmpeg).")
    bin_ = os.path.join(destino, "bin")
    os.makedirs(bin_, exist_ok=True)
    shutil.copy2(hallados[-1], os.path.join(bin_, "ffmpeg.exe" if os.name == "nt" else "ffmpeg"))


def instalar(emitir, al_acabar=None) -> None:
    t0 = time.time()
    log = rutas.carpeta("registros") / f"{time.strftime('%Y%m%d-%H%M%S')}-preparar.log"
    try:
        emitir({"evento": "paso", "id": "grafica", "texto": "Buscando la gráfica"})
        g = hay_nvidia()
        modo = "cuda" if g else "cpu"
        emitir({"evento": "aviso", "texto": f"Gráfica NVIDIA: {g}" if g else "Sin gráfica NVIDIA: modo procesador (más lento)"})
        req = rutas.RAIZ / "requisitos"
        destino = str(rutas.motor())
        emitir({"evento": "paso", "id": "librerias", "texto": "Descargando el motor de IA (puede tardar un rato)"})
        torch_req = [l.strip() for l in (req / f"torch-{modo}.txt").read_text(encoding="utf-8").splitlines()
                     if l.strip() and not l.startswith("#")]
        _pip(["--target", destino, "--upgrade", "--only-binary", ":all:", "--extra-index-url", INDICE[modo], *torch_req,
              "-r", str(req / "motor-fijado.txt"), "imageio-ffmpeg==0.8.2"],   # BS-Roformer va con torch: no hace falta onnxruntime-gpu
             emitir, 0.02, 0.75, 110)
        _poner_ffmpeg(destino)
        emitir({"evento": "paso", "id": "modelos", "texto": "Descargando los modelos de IA"})
        p = subprocess.Popen([rutas.python_motor(), "-m", "cubemix.modelos"], stdout=subprocess.PIPE,
                             stderr=open(log, "a", encoding="utf-8"), text=True, encoding="utf-8",
                             creationflags=SIN_VENTANA, env=rutas.entorno_motor(), cwd=str(rutas.RAIZ))
        for linea in p.stdout:
            m = re.match(r"(\d+)/(\d+) (.*)", linea.strip())
            if m:
                i, n = int(m.group(1)), int(m.group(2))
                emitir({"evento": "progreso", "valor": round(0.75 + 0.25 * i / n, 4), "paso": "modelos", "detalle": m.group(3)})
        if p.wait() != 0:
            raise RuntimeError("No se han podido descargar los modelos. Mira datos/registros.")
        emitir({"evento": "fin", "ok": True, "trabajo": "preparar", "segundos": round(time.time() - t0)})
    except Exception as e:
        emitir({"evento": "error", "trabajo": "preparar", "texto": str(e)})
    if al_acabar:
        al_acabar()


if __name__ == "__main__":
    print(hay_nvidia())
    sys.exit(0)
