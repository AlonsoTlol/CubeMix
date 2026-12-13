"""Monta los zips de CubeMix (lo que se sube a Releases).

    venv\\Scripts\\python.exe empaquetar\\hacer_zip.py            los tres
    venv\\Scripts\\python.exe empaquetar\\hacer_zip.py linux      solo uno (windows, linux o mac)

Todos llevan lo mismo de CubeMix (``cubemix/``, ``requisitos/``, licencias y un
LEEME) y un Python 3.12 propio. Lo pesado (torch, modelos de IA, ffmpeg) NO va en
el zip: lo descarga la pantalla "Preparar" la primera vez (``cubemix/preparar.py``).

Windows (``dist/CubeMix-<versión>-windows.zip``, unos 15 MB; deja también
``dist/CubeMix/``, la carpeta lista para probar):

* ``CubeMix.exe``: el lanzador (``empaquetar/windows/Lanzador.cs``, compilado con
  el csc de .NET Framework 4 que trae Windows).
* ``python/``: un Python "embebido" hecho a partir del Python con el que se creó
  el venv (los mismos archivos que el paquete *embeddable* de python.org):
  ``python.exe``, sus DLL, la biblioteca estándar compilada en ``python312.zip``
  y ``Lib/site-packages`` con pip y pywebview. El archivo ``python312._pth`` lo
  aísla de cualquier otro Python del PC.

Linux y Mac (``dist/CubeMix-<versión>-linux.zip`` y ``-mac.zip``):

* ``CubeMix.sh`` / ``CubeMix.command``: el lanzador (``empaquetar/linux`` y ``mac``).
* ``python/``: el Python 3.12 de python-build-standalone (Astral), para Linux
  x86_64 y para Mac con chip Apple, sin lo que CubeMix no usa (tkinter, pruebas,
  cabeceras...), más pip y, en Mac, pywebview con pyobjc. Las librerías se
  instalan desde aquí con uv, que sabe elegir las de otro sistema.
* El zip guarda los permisos (ejecutables) y los enlaces simbólicos del Python.

En Linux CubeMix se abre en el navegador (ver ``cubemix/app.py``): no lleva pywebview.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
EMPAQUETAR = RAIZ / "empaquetar"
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

# Python para Linux y Mac: python-build-standalone (https://github.com/astral-sh/python-build-standalone)
PBS = "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/"
PYTHON_UNIX = {
    "linux": ("cpython-3.12.16+20261211-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz",
              "cd332a11067f6b347839bc5f88a350b0bc00437a1e1db7629d66e03a7d4fba56"),
    "mac": ("cpython-3.12.16+20261211-aarch64-apple-darwin-install_only_stripped.tar.gz",
            "3bd0bed8be496ce15ab7cd4e6d0426a43d72c238c3e101a618f078b8204ce937"),
}
PLATAFORMA_UV = {"linux": "x86_64-manylinux_2_28", "mac": "aarch64-apple-darwin"}
INTERFAZ_UNIX = {"linux": ["pip"], "mac": ["pip", "pywebview==6.2.1"]}
LANZADOR_UNIX = {"linux": "CubeMix.sh", "mac": "CubeMix.command"}
MACOS_MINIMO = "14.0"           # algunas librerías del motor (av, onnxruntime) solo existen desde macOS 14
EJECUTABLES = (".so", ".dylib")


def paso(texto: str) -> None:
    print(f"\n== {texto}", flush=True)


# --------------------------------------------------------------------------- Windows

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
    _limpiar(sp)


def aplicacion() -> None:
    paso("CubeMix")
    ignorar = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(RAIZ / "cubemix", CARPETA / "cubemix", ignore=ignorar)
    shutil.copytree(RAIZ / "requisitos", CARPETA / "requisitos", ignore=ignorar)
    for n in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copy2(RAIZ / n, CARPETA / n)
    shutil.copy2(EMPAQUETAR / "windows" / "LEEME.txt", CARPETA / "LEEME.txt")


def lanzador() -> None:
    paso("CubeMix.exe")
    fw = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319"
    subprocess.run([str(fw / "csc.exe"), "-nologo", "-target:winexe", "-optimize",
                    f"-out:{CARPETA / 'CubeMix.exe'}", f"-win32icon:{RAIZ / 'cubemix' / 'web' / 'icono.ico'}",
                    "-r:System.Windows.Forms.dll", str(EMPAQUETAR / "windows" / "Lanzador.cs")], check=True)


def zip_windows() -> Path:
    if CARPETA.exists():
        shutil.rmtree(CARPETA)          # solo la carpeta de salida de este script
    python_embebido()
    librerias_interfaz()
    aplicacion()
    lanzador()
    destino = DIST / f"CubeMix-{__version__}-windows.zip"
    paso(f"Comprimiendo {destino.name}")
    with zipfile.ZipFile(destino, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(CARPETA.rglob("*")):
            if f.is_file():
                z.write(f, Path("CubeMix") / f.relative_to(CARPETA))
    return destino


# --------------------------------------------------------------------------- Linux y Mac

def descargar(nombre: str, huella: str) -> Path:
    """Descarga (una vez) el Python de python-build-standalone y comprueba su huella SHA-256."""
    cache = DIST / "descargas"
    cache.mkdir(parents=True, exist_ok=True)
    destino = cache / nombre
    if not destino.exists():
        paso(f"Descargando {nombre}")
        tmp = destino.with_name(nombre + ".parcial")
        with urllib.request.urlopen(PBS + nombre.replace("+", "%2B"), timeout=120) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        tmp.replace(destino)
    h = hashlib.sha256(destino.read_bytes()).hexdigest()
    if h != huella:
        destino.unlink()
        raise RuntimeError(f"La huella de {nombre} no coincide ({h}): se ha borrado, vuelve a intentarlo.")
    return destino


def fuera_python(ruta: str) -> bool:
    """¿Se queda fuera del zip este archivo del Python de Linux/Mac? (ruta dentro de ``python/``)"""
    p = ruta.split("/")
    if "__pycache__" in p or p[0] in ("include", "share"):
        return True
    if p[0] == "bin":
        return p[-1] not in ("python3", "python3.12", "python")          # fuera idle, pydoc, 2to3, -config
    if p[0] == "lib" and len(p) > 1:
        if p[1] != "python3.12":
            return not p[1].startswith("libpython")                       # fuera tcl, tk, itcl, pkgconfig
        if len(p) > 2 and (p[2] in FUERA_STDLIB or p[2].startswith("config-3.12")):
            return True
        if len(p) > 3 and p[2] == "lib-dynload" and p[3].startswith(("_tkinter", "_test", "xxlimited")):
            return True
    return False


def librerias_unix(sistema: str) -> Path:
    """pip (y en Mac pywebview con pyobjc) para el Python de ese sistema, con uv."""
    paso(f"{' y '.join(INTERFAZ_UNIX[sistema])} para {sistema}")
    sp = DIST / f"_site-packages-{sistema}"
    if sp.exists():
        shutil.rmtree(sp)
    env = dict(os.environ, MACOSX_DEPLOYMENT_TARGET=MACOS_MINIMO)
    subprocess.run([sys.executable, "-m", "uv", "pip", "install", "--quiet", "--target", str(sp),
                    "--python-version", "3.12", "--python-platform", PLATAFORMA_UV[sistema],
                    *INTERFAZ_UNIX[sistema]], check=True, env=env)
    _limpiar(sp)
    # pywebview trae en webview/lib lo de Windows (WebView2) y Android: en Mac no se usa
    lib = sp / "webview" / "lib"
    if lib.exists():
        shutil.rmtree(lib)
        lib.mkdir()
    # (los .exe de pip/_vendor/distlib van en pip en todos los sistemas: solo se usan en Windows)
    raros = [f.name for f in sp.rglob("*") if f.suffix.lower() in (".pyd", ".dll")
             or (f.suffix.lower() == ".exe" and "distlib" not in f.parts)]
    if raros:
        raise RuntimeError(f"Han llegado archivos de Windows al Python de {sistema}: {raros[:5]}")
    return sp


class ZipUnix:
    """Un zip que guarda permisos y enlaces simbólicos (los respetan unzip y la Utilidad de Archivo)."""

    def __init__(self, destino: Path):
        self.z = zipfile.ZipFile(destino, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9)
        self.fecha = time.localtime()[:6]

    def _info(self, nombre: str, modo: int) -> zipfile.ZipInfo:
        zi = zipfile.ZipInfo(nombre, self.fecha)
        zi.create_system = 3                      # Unix: así se leen los permisos de external_attr
        zi.external_attr = modo << 16
        zi.compress_type = zipfile.ZIP_DEFLATED
        return zi

    def archivo(self, nombre: str, datos: bytes, permisos: int = 0o644) -> None:
        self.z.writestr(self._info(nombre, stat.S_IFREG | permisos), datos)

    def enlace(self, nombre: str, destino: str) -> None:
        zi = self._info(nombre, stat.S_IFLNK | 0o777)
        zi.compress_type = zipfile.ZIP_STORED
        self.z.writestr(zi, destino)

    def carpeta(self, origen: Path, dentro: str) -> None:
        for f in sorted(origen.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
                ejecutable = f.suffix in EJECUTABLES or ".so." in f.name
                self.archivo(f"{dentro}/{f.relative_to(origen).as_posix()}", f.read_bytes(),
                             0o755 if ejecutable else 0o644)

    def cerrar(self) -> None:
        self.z.close()


def zip_unix(sistema: str) -> Path:
    tar = descargar(*PYTHON_UNIX[sistema])
    sp = librerias_unix(sistema)
    destino = DIST / f"CubeMix-{__version__}-{sistema}.zip"
    paso(f"Comprimiendo {destino.name}")
    z = ZipUnix(destino)
    with tarfile.open(tar) as t:
        for m in t.getmembers():
            if not m.name.startswith("python/") or m.isdir() or fuera_python(m.name[len("python/"):]):
                continue
            if m.issym():
                z.enlace(f"CubeMix/{m.name}", m.linkname)
            elif m.isfile() or m.islnk():
                z.archivo(f"CubeMix/{m.name}", t.extractfile(m).read(), m.mode & 0o777)
    z.carpeta(sp, "CubeMix/python/lib/python3.12/site-packages")
    z.carpeta(RAIZ / "cubemix", "CubeMix/cubemix")
    z.carpeta(RAIZ / "requisitos", "CubeMix/requisitos")
    for n in ("LICENSE", "THIRD_PARTY.md"):
        z.archivo(f"CubeMix/{n}", (RAIZ / n).read_bytes())
    z.archivo("CubeMix/LEEME.txt", (EMPAQUETAR / sistema / "LEEME.txt").read_bytes())
    lanz = LANZADOR_UNIX[sistema]
    z.archivo(f"CubeMix/{lanz}", (EMPAQUETAR / sistema / lanz).read_bytes().replace(b"\r\n", b"\n"), 0o755)
    z.cerrar()
    shutil.rmtree(sp)
    return destino


# --------------------------------------------------------------------------- común

def _limpiar(sp: Path) -> None:
    shutil.rmtree(sp / "bin", ignore_errors=True)
    for p in list(sp.rglob("__pycache__")):
        shutil.rmtree(p, ignore_errors=True)


def main(argv: list[str]) -> int:
    if sys.version_info[:2] != (3, 12):
        print("Hace falta el Python 3.12 del venv")
        return 1
    sistemas = argv or ["windows", "linux", "mac"]
    if any(s not in ("windows", "linux", "mac") for s in sistemas):
        print(__doc__)
        return 1
    DIST.mkdir(exist_ok=True)
    hechos = [zip_windows() if s == "windows" else zip_unix(s) for s in sistemas]
    print()
    for z in hechos:
        print(f"Listo: {z} ({z.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
