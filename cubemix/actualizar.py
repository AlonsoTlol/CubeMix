"""Actualizaciones de CubeMix desde GitHub Releases.

Cómo va:

1. **Buscar** (al abrir CubeMix, en segundo plano): se pide a GitHub cuál es la última
   versión publicada (``api.github.com/repos/<REPO>/releases/latest``). Solo va esa
   petición, sin ningún dato del usuario. Si hay una más nueva que la instalada, la
   página enseña el botón «¡Nueva versión!». ``CUBEMIX_SIN_ACTUALIZACIONES=1`` lo apaga.
2. **Descargar**: el zip de este sistema (``CubeMix-<versión>-windows|linux|mac.zip``)
   va a ``datos/actualizacion``; se comprueba su huella SHA-256 (la que publica GitHub)
   y se descomprime al lado (con permisos y enlaces, para Linux y Mac).
3. **Instalar**: CubeMix lanza este módulo con el Python *nuevo* (el de la carpeta
   descomprimida) y se cierra. Ese ayudante espera a que CubeMix se haya cerrado, aparta
   los archivos del programa a ``.cubemix-vieja``, copia los nuevos y vuelve a abrir
   CubeMix. Si algo falla, devuelve los viejos a su sitio y CubeMix lo avisa al abrir.

``datos/`` (proyectos, motor de IA, modelos) nunca se toca. Si la versión nueva
necesita otras librerías para el motor, CubeMix lo nota al abrir y pide «Preparar»
otra vez (ver ``preparar.motor_al_dia``).

Para probar sin GitHub, ``CUBEMIX_ACTUALIZACIONES`` cambia la dirección de la que se
lee la última versión (un JSON como el de la API de GitHub).

    python -m cubemix.actualizar aplicar <raiz> <nueva> <pid> <orden json>   (lo lanza CubeMix)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import zipfile
from pathlib import Path

from . import REPO, __version__, red, rutas

VIEJA = ".cubemix-vieja"          # dentro de la carpeta de CubeMix: así apartar es solo renombrar
NO_SE_TOCA = {"datos", VIEJA}


def url_ultima() -> str:
    return os.environ.get("CUBEMIX_ACTUALIZACIONES") or f"https://api.github.com/repos/{REPO}/releases/latest"


def trabajo() -> Path:
    return rutas.carpeta("actualizacion")


def numero(v: str) -> tuple[int, ...] | None:
    """``"v0.2.10"`` -> ``(0, 2, 10)``; ``None`` si no es una versión normal (p. ej. ``"0.2-beta"``)."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", str(v).strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def empaquetado() -> bool:
    """¿Esta copia es la del zip (con su carpeta ``python``)? La de desarrollo no se actualiza sola."""
    py = rutas.RAIZ / "python"
    try:
        return py.is_dir() and Path(sys.executable).resolve().is_relative_to(py.resolve())
    except OSError:
        return False


# --------------------------------------------------------------------------- 1. buscar

def buscar() -> dict | None:
    """La versión publicada más nueva que la instalada, o ``None``.

    Devuelve ``{"version", "notas", "pagina", "zip", "megas", "sha256", "instalable"}``.
    ``instalable`` es False si no hay zip para este sistema o si es la copia de
    desarrollo: entonces el botón abre la página de la versión.
    """
    if os.environ.get("CUBEMIX_SIN_ACTUALIZACIONES"):
        return None
    pet = urllib.request.Request(url_ultima(), headers={"User-Agent": red.AGENTE, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(pet, timeout=15, context=red.contexto_ssl()) as r:
        d = json.loads(r.read())
    if d.get("draft") or d.get("prerelease"):
        return None
    nueva, actual = numero(d.get("tag_name", "")), numero(__version__)
    if not nueva or not actual or nueva <= actual:
        return None
    zipo = next((a for a in d.get("assets", []) if str(a.get("name", "")).lower().endswith(f"-{rutas.SISTEMA}.zip")), None)
    digest = str((zipo or {}).get("digest") or "")
    return {
        "version": ".".join(map(str, nueva)),
        "notas": str(d.get("body") or "")[:4000],
        "pagina": d.get("html_url") or f"https://github.com/{REPO}/releases/latest",
        "zip": zipo and zipo.get("browser_download_url"),
        "megas": round((zipo or {}).get("size", 0) / 2 ** 20, 1),
        "bytes": (zipo or {}).get("size", 0),
        "sha256": digest[7:].lower() if digest.startswith("sha256:") else None,
        "instalable": bool(zipo) and empaquetado(),
    }


# --------------------------------------------------------------------------- 2. descargar

def descargar(info: dict, progreso=None) -> Path:
    """Descarga y descomprime la versión nueva. Devuelve su carpeta (la que tiene ``cubemix/``)."""
    destino = Path(tempfile.mkdtemp(prefix=f"nueva-{info['version']}-", dir=trabajo()))
    archivo = destino.parent / (destino.name + ".zip")
    try:
        _descargar(info, archivo, destino, progreso)
    except BaseException:
        _borrar(archivo)
        _borrar(destino)
        raise
    return destino


def _descargar(info: dict, archivo: Path, destino: Path, progreso) -> None:
    h = hashlib.sha256()
    pet = urllib.request.Request(info["zip"], headers={"User-Agent": red.AGENTE})
    with urllib.request.urlopen(pet, timeout=60, context=red.contexto_ssl()) as r, open(archivo, "wb") as f:
        total = int(r.headers.get("Content-Length") or info.get("bytes") or 0)
        hecho = 0
        while True:
            b = r.read(1 << 18)
            if not b:
                break
            f.write(b)
            h.update(b)
            hecho += len(b)
            if progreso and total:
                progreso(min(hecho / total, 1.0) * 0.9)
    if info.get("bytes") and hecho != info["bytes"]:
        raise RuntimeError(f"La descarga ha llegado incompleta ({hecho} de {info['bytes']} bytes)")
    if info.get("sha256") and h.hexdigest() != info["sha256"]:
        raise RuntimeError("La descarga no coincide con la que publicó GitHub (huella SHA-256 distinta)")
    descomprimir(archivo, destino)
    archivo.unlink()
    if progreso:
        progreso(0.97)
    _comprobar_copia(destino, info["version"])


def descomprimir(archivo: Path, destino: Path) -> None:
    """Descomprime el zip de CubeMix quitando su carpeta de arriba (``CubeMix/``).

    A diferencia de ``zipfile.extractall``, conserva los permisos de ejecución y los
    enlaces simbólicos que guarda ``empaquetar/hacer_zip.py`` para Linux y Mac, y
    rechaza rutas que salgan de la carpeta.
    """
    base = destino.resolve()
    with zipfile.ZipFile(archivo) as z:
        nombres = [i.filename for i in z.infolist()]
        arriba = {n.split("/", 1)[0] for n in nombres}
        quitar = len(next(iter(arriba))) + 1 if len(arriba) == 1 and all("/" in n for n in nombres) else 0
        for i in z.infolist():
            rel = i.filename[quitar:]
            if not rel:
                continue
            partes = rel.rstrip("/").split("/")
            if "\\" in rel or rel.startswith("/") or any(p in ("", ".", "..") or ":" in p for p in partes):
                raise RuntimeError(f"Ruta rara en el zip: {i.filename}")
            ruta = destino.joinpath(*partes)
            if i.is_dir():
                ruta.mkdir(parents=True, exist_ok=True)
                continue
            ruta.parent.mkdir(parents=True, exist_ok=True)
            modo = i.external_attr >> 16
            if stat.S_ISLNK(modo) and os.name != "nt":
                objetivo = z.read(i).decode("utf-8")
                if objetivo.startswith("/") or not (ruta.parent / objetivo).resolve().is_relative_to(base):
                    raise RuntimeError(f"Enlace raro en el zip: {i.filename} -> {objetivo}")
                os.symlink(objetivo, ruta)
                continue
            with z.open(i) as f, open(ruta, "wb") as o:
                shutil.copyfileobj(f, o, 1 << 20)
            if os.name != "nt" and modo & 0o777:
                os.chmod(ruta, modo & 0o777)


def _comprobar_copia(carpeta: Path, version: str) -> None:
    """Que lo descomprimido sea de verdad CubeMix y la versión anunciada."""
    init = carpeta / "cubemix" / "__init__.py"
    py = _python_de(carpeta)
    if not init.is_file() or not py.exists():
        raise RuntimeError("El zip descargado no parece CubeMix (faltan cubemix/ o python/)")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', init.read_text(encoding="utf-8"))
    if not m or numero(m.group(1)) != numero(version):
        raise RuntimeError(f"El zip descargado es la versión {m and m.group(1)}, no la {version}")


def _python_de(raiz: Path) -> Path:
    if os.name == "nt":
        return raiz / "python" / "pythonw.exe"
    return raiz / "python" / "bin" / "python3"


# --------------------------------------------------------------------------- 3. instalar

def orden_para_abrir(raiz: Path, argumentos: list[str]) -> list[str]:
    """Cómo se vuelve a abrir CubeMix después de actualizar (igual que lo abren sus lanzadores)."""
    if os.name == "nt" and (raiz / "CubeMix.exe").exists():
        return [str(raiz / "CubeMix.exe"), *argumentos]
    return [str(_python_de(raiz)), "-m", "cubemix", *argumentos]


def lanzar_ayudante(nueva: Path, argumentos: list[str]) -> None:
    """Lanza el ayudante con el Python nuevo; CubeMix tiene que cerrarse justo después."""
    orden = orden_para_abrir(rutas.RAIZ, argumentos)
    cmd = [str(_python_de(nueva)), "-m", "cubemix.actualizar", "aplicar",
           str(rutas.RAIZ), str(nueva), str(os.getpid()), json.dumps(orden)]
    _lanzar_suelto(cmd, nueva)


def _entorno() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env["PYTHONNOUSERSITE"] = "1"
    return env


def _lanzar_suelto(cmd: list[str], cwd: Path) -> None:
    """Lanza un proceso que sigue vivo cuando se cierra el que lo lanza."""
    comun = dict(cwd=str(cwd), env=_entorno(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, close_fds=True)
    if os.name != "nt":
        subprocess.Popen(cmd, start_new_session=True, **comun)
        return
    suelto = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    try:       # si CubeMix va dentro de un "job" de Windows, que el ayudante no muera con él
        subprocess.Popen(cmd, creationflags=suelto | subprocess.CREATE_BREAKAWAY_FROM_JOB, **comun)
    except OSError:
        subprocess.Popen(cmd, creationflags=suelto, **comun)


def aplicar(raiz: Path, nueva: Path, pid: int, orden: list[str]) -> None:
    """El ayudante: cambia los archivos del programa y vuelve a abrir CubeMix."""
    datos = Path(os.environ.get("CUBEMIX_DATOS") or raiz / "datos") / "actualizacion"   # como rutas.datos()
    datos.mkdir(parents=True, exist_ok=True)
    log = open(datos / "actualizacion.log", "a", encoding="utf-8")

    def apunta(texto: str) -> None:
        log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {texto}\n")
        log.flush()

    apunta(f"Actualizando {raiz} con {nueva}")
    if not _esperar_cierre(pid, 120):
        apunta("CubeMix no se ha cerrado en 2 minutos: no se cambia nada")
        _resultado(datos, {"error": "CubeMix no se cerró a tiempo"})
        return
    nombres = sorted(p.name for p in nueva.iterdir() if p.name not in NO_SE_TOCA)
    vieja = raiz / VIEJA
    apartados, empezados = [], []
    try:
        if vieja.exists():
            shutil.rmtree(vieja)
        vieja.mkdir()
        for n in nombres:                      # 1) apartar lo viejo (renombrar: instantáneo)
            if (raiz / n).exists() or (raiz / n).is_symlink():
                _mover(raiz / n, vieja / n)
                apartados.append(n)
        for n in nombres:                      # 2) copiar lo nuevo
            empezados.append(n)
            o = nueva / n
            if o.is_dir() and not o.is_symlink():
                shutil.copytree(o, raiz / n, symlinks=True)
            else:
                shutil.copy2(o, raiz / n, follow_symlinks=False)
        version = re.search(r'__version__\s*=\s*"([^"]+)"', (raiz / "cubemix" / "__init__.py").read_text(encoding="utf-8")).group(1)
        apunta(f"Hecho: versión {version}")
        _resultado(datos, {"hecha": version})
    except Exception:
        apunta("Falló; vuelvo a dejar la versión de antes\n" + traceback.format_exc())
        for n in empezados:
            _borrar(raiz / n)
        for n in apartados:
            try:
                _mover(vieja / n, raiz / n)
            except OSError:
                apunta(f"No he podido devolver {n}: está en {vieja / n}")
        _resultado(datos, {"error": "No se han podido cambiar los archivos (mira datos/actualizacion/actualizacion.log)"})
    try:
        _lanzar_suelto(orden, raiz)
        apunta("CubeMix abierto otra vez")
    except OSError as e:
        apunta(f"No he podido volver a abrir CubeMix: {e}")
    log.close()


def _esperar_cierre(pid: int, segundos: float) -> bool:
    if os.name == "nt":
        import ctypes

        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x00100000, False, pid)          # SYNCHRONIZE
        if not h:
            return True                                    # ya no existe
        try:
            return k.WaitForSingleObject(h, int(segundos * 1000)) == 0
        finally:
            k.CloseHandle(h)
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        try:                                               # Linux: un proceso "zombi" ya ha terminado
            if Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] == "Z":
                return True
        except (OSError, IndexError):
            pass
        time.sleep(0.2)
    return False


def _mover(origen: Path, destino: Path, segundos: float = 60) -> None:
    """Renombra; si Windows dice que algo está en uso (el motor cerrándose), reintenta un rato."""
    fin = time.time() + segundos
    while True:
        try:
            os.replace(origen, destino)
            return
        except OSError:
            if time.time() > fin:
                raise
            time.sleep(0.5)


def _borrar(p: Path) -> None:
    if p.is_symlink() or p.is_file():
        p.unlink(missing_ok=True)
    elif p.exists():
        shutil.rmtree(p, ignore_errors=True)


def _resultado(datos: Path, r: dict) -> None:
    (datos / "resultado.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------------- al abrir

def resultado_anterior() -> dict | None:
    """Si se acaba de actualizar: ``{"hecha": "0.1.1"}`` o ``{"error": "..."}`` (solo una vez)."""
    p = rutas.datos() / "actualizacion" / "resultado.json"
    if not p.exists():
        return None
    try:
        r = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        r = None
    p.unlink(missing_ok=True)
    return r


def limpiar() -> None:
    """Borra lo que quedó de una actualización (la versión vieja apartada y las descargas).

    El ayudante puede seguir vivo unos segundos (usa el Python de la descarga), así
    que se reintenta un rato. Solo se borra lo que ya estaba al abrir CubeMix.
    """
    t = rutas.datos() / "actualizacion"
    restos = [rutas.RAIZ / VIEJA] + ([p for p in t.iterdir() if p.name.startswith("nueva-")] if t.exists() else [])
    for _ in range(30):
        restos = [p for p in restos if p.exists()]
        for p in restos:
            _borrar(p)
        if not any(p.exists() for p in restos):
            return
        time.sleep(2)


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "aplicar":
        aplicar(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]), json.loads(sys.argv[5]))
    else:
        print(__doc__)
