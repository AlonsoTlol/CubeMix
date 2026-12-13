"""Monta el zip de CubeMix para Windows (lo que se sube a Releases).

    venv\\Scripts\\python.exe empaquetar\\hacer_zip.py

Deja ``dist/CubeMix/`` (la carpeta lista para probar) y ``dist/CubeMix-<versión>-windows.zip``.

Qué lleva el zip (unos 15 MB):

* ``CubeMix.exe``: el lanzador (``empaquetar/Lanzador.cs``, compilado con el csc de
  .NET Framework 4 que trae Windows).
* ``python/``: un Python 3.12 "embebido" hecho a partir del Python con el que se
  creó el venv (los mismos archivos que el paquete *embeddable* de python.org):
  ``python.exe``, sus DLL, la biblioteca estándar compilada en ``python312.zip``
  y ``Lib/site-packages`` con pip y pywebview. El archivo ``python312._pth`` lo
  aísla de cualquier otro Python del PC.
* ``cubemix/``, ``requisitos/``, licencias y README.

Lo pesado (torch, modelos de IA, ffmpeg) NO va en el zip: lo descarga la pantalla
"Preparar" la primera vez (``cubemix/preparar.py``).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from cubemix import __version__  # noqa: E402

DIST = RAIZ / "dist"
CARPETA = DIST / "CubeMix"
PY = CARPETA / "python"
BASE = Path(sys.base_prefix)                        # el Python con el que se creó el venv
VER = f"{sys.version_info.major}{sys.version_info.minor}"   # "312"

# lo que no hace falta de la biblioteca estándar
FUERA_STDLIB = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "venv", "lib2to3",
                "__pycache__", "pydoc_data"}
FUERA_DLLS = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "_testcapi.pyd", "_testinternalcapi.pyd",
              "_testbuffer.pyd", "_testimportmultiple.pyd", "_testmultiphase.pyd", "_testsinglephase.pyd",
              "_testclinic.pyd", "_testconsole.pyd", "xxlimited.pyd", "xxlimited_35.pyd"}
INTERFAZ = ["pip", "pywebview==6.2.1"]


def paso(texto: str) -> None:
    print(f"\n== {texto}", flush=True)


def python_embebido() -> None:
    paso(f"Python {sys.version.split()[0]} embebido desde {BASE}")
    PY.mkdir(parents=True)
    for n in ("python.exe", "pythonw.exe", "python3.dll", f"python{VER}.dll", "vcruntime140.dll",
              "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(BASE / n, PY / n)
    for f in (BASE / "DLLs").iterdir():
        if f.suffix.lower() in (".pyd", ".dll") and f.name not in FUERA_DLLS:
            shutil.copy2(f, PY / f.name)
    # biblioteca estándar compilada (.pyc) dentro de python312.zip
    with zipfile.PyZipFile(PY / f"python{VER}.zip", "w", compression=zipfile.ZIP_DEFLATED, optimize=0) as z:
        for f in sorted((BASE / "Lib").iterdir()):
            if f.name in FUERA_STDLIB:
                continue
            if f.is_file() and f.suffix == ".py":
                z.writepy(str(f))
            elif f.is_dir() and (f / "__init__.py").exists():
                z.writepy(str(f), filterfunc=lambda p: "__pycache__" not in p and os.sep + "test" not in p)
    (PY / "Lib" / "site-packages").mkdir(parents=True)
    # ._pth: rutas fijas (python312.zip, esta carpeta, la carpeta de CubeMix y site-packages)
    (PY / f"python{VER}._pth").write_text(f"python{VER}.zip\n.\n..\nLib\\site-packages\nimport site\n", encoding="utf-8")


def librerias_interfaz() -> None:
    paso("pip y pywebview en python/Lib/site-packages")
    sp = PY / "Lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                    "--target", str(sp), *INTERFAZ], check=True)
    shutil.rmtree(sp / "bin", ignore_errors=True)
    for p in sp.rglob("__pycache__"):
        shutil.rmtree(p, ignore_errors=True)


def aplicacion() -> None:
    paso("CubeMix")
    ignorar = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(RAIZ / "cubemix", CARPETA / "cubemix", ignore=ignorar)
    shutil.copytree(RAIZ / "requisitos", CARPETA / "requisitos", ignore=ignorar)
    for n in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copy2(RAIZ / n, CARPETA / n)
    shutil.copy2(RAIZ / "empaquetar" / "LEEME.txt", CARPETA / "LEEME.txt")


def lanzador() -> None:
    paso("CubeMix.exe")
    fw = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319"
    subprocess.run([str(fw / "csc.exe"), "-nologo", "-target:winexe", "-optimize",
                    f"-out:{CARPETA / 'CubeMix.exe'}", f"-win32icon:{RAIZ / 'cubemix' / 'web' / 'icono.ico'}",
                    "-r:System.Windows.Forms.dll", str(RAIZ / "empaquetar" / "Lanzador.cs")], check=True)


def comprimir() -> Path:
    destino = DIST / f"CubeMix-{__version__}-windows.zip"
    paso(f"Comprimiendo {destino.name}")
    with zipfile.ZipFile(destino, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(CARPETA.rglob("*")):
            if f.is_file():
                z.write(f, Path("CubeMix") / f.relative_to(CARPETA))
    return destino


def main() -> int:
    if sys.version_info[:2] != (3, 12):
        print("Hace falta el Python 3.12 del venv")
        return 1
    if CARPETA.exists():
        shutil.rmtree(CARPETA)          # solo la carpeta de salida de este script
    DIST.mkdir(exist_ok=True)
    python_embebido()
    librerias_interfaz()
    aplicacion()
    lanzador()
    z = comprimir()
    print(f"\nListo: {z} ({z.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
