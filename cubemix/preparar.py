"""Pantalla "Preparar": instala el motor de IA la primera vez.

El zip de CubeMix es pequeño (Python + la ventana). Lo pesado se descarga aquí,
una sola vez, dentro de ``datos/``:

1. Mira si hay una gráfica NVIDIA (``nvidia-smi``). En Mac no hay: va por el procesador.
2. Instala torch con CUDA 12.8 (unos 2,5 GB en Windows, más en Linux) o sin CUDA
   (unos 200 MB; ``torch-mac.txt`` en Mac), el resto de librerías del motor con las
   versiones probadas (``requisitos/motor-fijado.txt``) y ffmpeg (paquete
   imageio-ffmpeg, se copia a ``datos/motor/bin/ffmpeg[.exe]``), todo en
   ``datos/motor``. Solo paquetes ya compilados (``--only-binary``): el Python del
   zip no puede compilar nada.

   Fuera de Windows, audio-separator pide ``diffq``, que solo se publica sin
   compilar. CubeMix no lo usa (solo hace falta para los modelos Demucs cuantizados
   de audio-separator), así que audio-separator se instala aparte con ``--no-deps``:
   sus demás dependencias ya están en ``motor-fijado.txt``.
3. Descarga los modelos de IA en ``datos/modelos``: Whisper (large-v3 con
   NVIDIA, medium sin ella), BS-Roformer, Demucs y los alineadores de inglés y
   español. Los demás idiomas se descargan solos la primera vez que hagan falta.

Si se corta, se puede repetir: pip y las descargas siguen donde iban.
"""

from __future__ import annotations

import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from . import rutas

SIN_VENTANA = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
INDICE = {"cuda": "https://download.pytorch.org/whl/cu128", "cpu": "https://download.pytorch.org/whl/cpu",
          "mac": None}                     # en Mac, torch sale del índice normal (PyPI)
APARTE = ("audio-separator", "diffq-fixed")   # fuera de Windows: ver arriba
MARCA = "cubemix-requisitos.txt"           # en datos/motor: huella de los requisitos instalados


def huella(modo: str) -> str:
    """Huella de los requisitos del motor para ``modo`` (sin comentarios ni líneas vacías)."""
    req = rutas.RAIZ / "requisitos"
    lineas = []
    for f in ("motor-fijado.txt", f"torch-{modo}.txt"):
        lineas += [l.strip() for l in (req / f).read_text(encoding="utf-8").splitlines()
                   if l.strip() and not l.strip().startswith("#")]
    return hashlib.sha256("\n".join(lineas).encode()).hexdigest()


def motor_al_dia() -> bool:
    """¿Las librerías de ``datos/motor`` son las que pide esta versión de CubeMix?

    "Preparar" deja en ``datos/motor`` la huella de los requisitos con los que instaló.
    Si una actualización los cambia, la huella ya no coincide y hay que preparar otra
    vez (pip solo baja lo que haga falta de su caché o de internet). Un motor instalado
    antes de que existiera la huella (0.1.0) se da por bueno. En la copia de desarrollo
    las librerías van en el venv y aquí no hay nada que mirar.
    """
    m = rutas.motor()
    torch = sorted(m.glob("torch-*.dist-info"))
    if not torch:
        return True
    modo = "mac" if rutas.SISTEMA == "mac" else ("cuda" if "+cu" in torch[0].name else "cpu")
    try:
        actual = huella(modo)
    except OSError:
        return True
    p = m / MARCA
    if not p.exists():
        p.write_text(actual, encoding="utf-8")
        return True
    return p.read_text(encoding="utf-8").strip() == actual


def hay_nvidia() -> str | None:
    if rutas.SISTEMA == "mac":
        return None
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
    estado = _latido(emitir, "librerias", ini, fin, args[args.index("--target") + 1] if "--target" in args else None)
    vistos = 0
    for linea in p.stdout:
        linea = linea.strip()
        m = re.match(r"(Collecting|Downloading|Using cached|Installing collected)\s+(\S+)", linea)
        if m:
            vistos += 1
            estado["valor"] = max(estado["valor"], ini + (fin - ini) * min(0.95, vistos / total_aprox))
            estado["ultima"] = time.time()
            emitir({"evento": "progreso", "valor": round(estado["valor"], 4),
                    "paso": "librerias", "detalle": m.group(2)[:60]})
    estado["fin"] = True
    if p.wait() != 0:
        raise RuntimeError("No se han podido instalar las librerías (¿sin internet?). Mira datos/registros.")


def _latido(emitir, paso: str, ini: float, fin: float, carpeta: str | None) -> dict:
    """pip y la descarga de modelos se quedan callados varios minutos (torch y BS-Roformer
    son unos GB) y la barra parecía colgada (se quedaba en el 69 %). Mientras no digan nada,
    cada 2 s la barra avanza un poquito y la pantalla dice cuánto lleva y cuántos MB van.
    Devuelve el estado: quien trabaja pone ``valor`` y ``ultima`` al avanzar, y ``fin``."""
    estado = {"valor": ini, "ultima": time.time(), "fin": False}

    def latir():
        t0, mb, n = time.time(), 0, 0
        while not estado["fin"]:
            time.sleep(2)
            if estado["fin"] or time.time() - estado["ultima"] < 4:
                continue
            n += 1
            if carpeta and n % 3 == 1:
                mb = _tamano_mb(carpeta)
            estado["valor"] += (fin - 0.005 - estado["valor"]) * 0.01
            emitir({"evento": "progreso", "valor": round(estado["valor"], 4), "paso": paso,
                    "espera": round(time.time() - t0), "mb": mb})

    threading.Thread(target=latir, daemon=True).start()
    return estado


def _tamano_mb(carpeta: str) -> int:
    total = 0
    for raiz, _, archivos in os.walk(carpeta):
        for f in archivos:
            try:
                total += os.path.getsize(os.path.join(raiz, f))
            except OSError:
                pass
    return round(total / 2 ** 20)


def _poner_ffmpeg(destino: str) -> None:
    """Copia el ffmpeg de imageio-ffmpeg a ``datos/motor/bin/ffmpeg[.exe]`` (audio-separator lo busca por nombre)."""
    hallados = sorted(glob.glob(os.path.join(destino, "imageio_ffmpeg", "binaries", "ffmpeg-*")))
    if not hallados:
        raise RuntimeError("No ha llegado ffmpeg (paquete imageio-ffmpeg).")
    bin_ = os.path.join(destino, "bin")
    os.makedirs(bin_, exist_ok=True)
    final = os.path.join(bin_, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    shutil.copy2(hallados[-1], final)
    if os.name != "nt":
        os.chmod(final, 0o755)


def _requisitos(req, destino: str) -> list[str]:
    """Los argumentos de pip para las librerías del motor (menos torch)."""
    fijado = req / "motor-fijado.txt"
    if rutas.SISTEMA == "windows":
        return ["-r", str(fijado)]
    lineas = fijado.read_text(encoding="utf-8").splitlines()
    sin = [l for l in lineas if l.split("==")[0].strip().lower() not in APARTE]
    filtrado = os.path.join(destino, "motor-fijado-sin-diffq.txt")
    with open(filtrado, "w", encoding="utf-8") as f:
        f.write("\n".join(sin) + "\n")
    return ["-r", filtrado]


def _audio_separator(req) -> str:
    for l in (req / "motor-fijado.txt").read_text(encoding="utf-8").splitlines():
        if l.lower().startswith("audio-separator=="):
            return l.strip()
    raise RuntimeError("Falta audio-separator en motor-fijado.txt")


def instalar(emitir, al_acabar=None) -> None:
    t0 = time.time()
    log = rutas.carpeta("registros") / f"{time.strftime('%Y%m%d-%H%M%S')}-preparar.log"
    try:
        emitir({"evento": "paso", "id": "grafica", "texto": "Buscando la gráfica"})
        g = hay_nvidia()
        modo = "mac" if rutas.SISTEMA == "mac" else ("cuda" if g else "cpu")
        emitir({"evento": "aviso", "texto": f"Gráfica NVIDIA: {g}" if g else "Sin gráfica NVIDIA: modo procesador (más lento)"})
        req = rutas.RAIZ / "requisitos"
        destino = str(rutas.motor())
        emitir({"evento": "paso", "id": "librerias", "texto": "Descargando el motor de IA (puede tardar un rato)"})
        torch_req = [l.strip() for l in (req / f"torch-{modo}.txt").read_text(encoding="utf-8").splitlines()
                     if l.strip() and not l.startswith("#")]
        indice = ["--extra-index-url", INDICE[modo]] if INDICE[modo] else []
        _pip(["--target", destino, "--upgrade", "--only-binary", ":all:", *indice, *torch_req,
              *_requisitos(req, destino), "imageio-ffmpeg==0.8.2"],   # BS-Roformer va con torch: no hace falta onnxruntime-gpu
             emitir, 0.02, 0.72, 110)
        if rutas.SISTEMA != "windows":
            _pip(["--target", destino, "--upgrade", "--only-binary", ":all:", "--no-deps", _audio_separator(req)],
                 emitir, 0.72, 0.75, 2)
        _poner_ffmpeg(destino)
        (rutas.motor() / MARCA).write_text(huella(modo), encoding="utf-8")
        emitir({"evento": "paso", "id": "modelos", "texto": "Descargando los modelos de IA"})
        p = subprocess.Popen([rutas.python_motor(), "-m", "cubemix.modelos"], stdout=subprocess.PIPE,
                             stderr=open(log, "a", encoding="utf-8"), text=True, encoding="utf-8",
                             creationflags=SIN_VENTANA, env=rutas.entorno_motor(), cwd=str(rutas.RAIZ))
        estado = _latido(emitir, "modelos", 0.75, 1.0, str(rutas.carpeta("modelos")))
        for linea in p.stdout:
            m = re.match(r"(\d+)/(\d+) (.*)", linea.strip())
            if m:
                i, n = int(m.group(1)), int(m.group(2))
                estado["valor"] = max(estado["valor"], 0.75 + 0.25 * i / n)
                estado["ultima"] = time.time()
                emitir({"evento": "progreso", "valor": round(estado["valor"], 4), "paso": "modelos", "detalle": m.group(3)})
        estado["fin"] = True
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
