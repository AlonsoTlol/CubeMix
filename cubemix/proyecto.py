"""Un proyecto = un mashup, en su propia carpeta dentro de ``datos/proyectos``.

    <id>/
      proyecto.json      nombre, canciones, tramo, estado
      fuentes/           copia de las canciones elegidas (los archivos del usuario no se tocan)
      pistas/            voz separada, pistas para medir, canción de GD con el tono cambiado
      analisis.json      ritmo, partes, acordes, letra alineada...
      colocacion.json    qué trozo de letra va en cada compás (lo que se edita en la línea de tiempo)
      vista/             audio ligero para escuchar en la línea de tiempo
      salida/            el MP3 final y el informe de comprobaciones

Solo biblioteca estándar: lo usa también la ventana.
"""

from __future__ import annotations

import json
import re
import shutil
import time
import unicodedata
from pathlib import Path

from . import rutas


def _slug(texto: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s[:40] or "mashup"


def carpeta(pid: str) -> Path:
    p = (rutas.proyectos() / pid).resolve()
    if rutas.proyectos().resolve() not in p.parents:
        raise ValueError("proyecto no válido")
    return p


def leer_json(ruta: Path, defecto=None):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def _a_json(o):
    """Números de numpy y similares -> números normales."""
    if hasattr(o, "item"):
        return o.item()
    if hasattr(o, "tolist"):
        return o.tolist()
    return str(o)


def escribir_json(ruta: Path, datos) -> None:
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1, default=_a_json), encoding="utf-8")
    tmp.replace(ruta)


def crear(nombre: str, gd: dict, letra: dict, tramo: list[float] | None = None) -> dict:
    """``gd``: ``{"newgrounds": id}`` o ``{"archivo": ruta}``; ``letra``: ``{"archivo": ruta}``.
    Se COPIAN los archivos: los originales del usuario no se tocan nunca."""
    pid = time.strftime("%Y%m%d-%H%M%S-") + _slug(nombre)
    d = carpeta(pid)
    (d / "fuentes").mkdir(parents=True, exist_ok=True)
    info_gd = dict(gd)
    if gd.get("archivo"):
        src = Path(gd["archivo"])
        dst = d / "fuentes" / ("gd" + src.suffix.lower())
        shutil.copy2(src, dst)
        info_gd["copia"] = dst.name
        info_gd.setdefault("titulo", src.stem)
    src = Path(letra["archivo"])
    dst = d / "fuentes" / ("letra" + src.suffix.lower())
    shutil.copy2(src, dst)
    info_letra = dict(letra, copia=dst.name)
    info_letra.setdefault("titulo", src.stem)
    p = {"id": pid, "nombre": nombre, "creado": time.strftime("%Y-%m-%d %H:%M"), "gd": info_gd, "letra": info_letra,
         "tramo": tramo, "estado": "nuevo", "ajustes": {"separador": "roformer"}}
    escribir_json(d / "proyecto.json", p)
    return p


def cargar(pid: str) -> dict:
    p = leer_json(carpeta(pid) / "proyecto.json")
    if p is None:
        raise FileNotFoundError(pid)
    return p


def guardar(p: dict) -> None:
    escribir_json(carpeta(p["id"]) / "proyecto.json", p)


def listar() -> list[dict]:
    out = []
    for d in sorted(rutas.proyectos().iterdir(), reverse=True):
        p = leer_json(d / "proyecto.json")
        if p:
            out.append({k: p.get(k) for k in ("id", "nombre", "creado", "estado")} |
                       {"gd": p["gd"].get("titulo"), "letra": p["letra"].get("titulo"),
                        "mp3": next((f.name for f in (d / "salida").glob("*.mp3")), None) if (d / "salida").exists() else None})
    return out


def borrar(pid: str) -> None:
    """Mueve el proyecto a ``datos/papelera`` (no se borra del todo)."""
    d = carpeta(pid)
    destino = rutas.carpeta("papelera") / d.name
    shutil.move(str(d), str(destino))
