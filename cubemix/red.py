"""Lo que CubeMix pide a internet: canciones de Newgrounds (como hace el juego) y
la lista pública de Song File Hub. Solo biblioteca estándar, para que funcione
aunque el motor no esté instalado. Nunca se envían datos del usuario: solo el ID
de la canción.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__, rutas

AGENTE = f"CubeMix/{__version__}"
SFH_URL = "https://api.songfilehub.com/v2/songs"


def contexto_ssl() -> ssl.SSLContext:
    """Certificados para HTTPS. Windows usa los suyos; al Python de Linux y Mac
    (python-build-standalone) se le añaden los de certifi que trae pip, porque no
    siempre encuentra los del sistema."""
    ctx = ssl.create_default_context()
    if os.name != "nt":
        try:
            from pip._vendor import certifi

            ctx.load_verify_locations(certifi.where())
        except Exception:
            pass
    return ctx


def _pedir(url: str, datos: bytes | None = None, agente: str | None = AGENTE, tiempo: float = 60) -> bytes:
    cab = {"Accept": "*/*"}
    if agente is not None:
        cab["User-Agent"] = agente
    else:
        cab["User-Agent"] = ""
    if datos is not None:
        cab["Content-Type"] = "application/x-www-form-urlencoded"
    with urllib.request.urlopen(urllib.request.Request(url, data=datos, headers=cab), timeout=tiempo,
                                context=contexto_ssl()) as r:
        return r.read()


# --------------------------------------------------------------------------- Newgrounds

def info_newgrounds(id_cancion: int) -> dict:
    """Título, artista y enlace de descarga de una canción de GD por su ID.

    Se pregunta a los servidores de GD igual que el juego (``getGJSongInfo``). Si
    no contestan, se usa la descarga directa de Newgrounds. Las canciones de la
    biblioteca de GD 2.2 (ID >= 10.000.000) vienen de su CDN.
    """
    id_cancion = int(id_cancion)
    if id_cancion >= 10_000_000:
        return {"id": id_cancion, "titulo": f"Canción {id_cancion} (biblioteca de GD)", "artista": "",
                "url": f"https://geometrydashfiles.b-cdn.net/music/{id_cancion}.ogg", "fuente": "biblioteca"}
    try:
        cuerpo = urllib.parse.urlencode({"songID": id_cancion, "secret": "Wmfd2893gb7"}).encode()
        r = _pedir("https://www.boomlings.com/database/getGJSongInfo.php", cuerpo, agente=None, tiempo=20).decode("utf-8", "replace")
        if r and not r.startswith("-"):
            partes = r.split("~|~")
            d = {partes[i]: partes[i + 1] for i in range(0, len(partes) - 1, 2)}
            url = urllib.parse.unquote(d.get("10", ""))
            if url:
                return {"id": id_cancion, "titulo": d.get("2", ""), "artista": d.get("4", ""), "url": url,
                        "megas": d.get("5", ""), "fuente": "gd"}
    except Exception:
        pass
    return {"id": id_cancion, "titulo": f"Newgrounds {id_cancion}", "artista": "",
            "url": f"https://www.newgrounds.com/audio/download/{id_cancion}", "fuente": "newgrounds"}


def descargar_newgrounds(id_cancion: int, progreso=None) -> tuple[Path, dict]:
    """Descarga (o reutiliza) la canción. Devuelve (ruta, info)."""
    info = info_newgrounds(id_cancion)
    ext = ".ogg" if info["url"].lower().split("?")[0].endswith(".ogg") else ".mp3"
    destino = rutas.carpeta("cache/newgrounds") / f"{int(id_cancion)}{ext}"
    if destino.exists() and destino.stat().st_size > 10_000:
        return destino, info
    req = urllib.request.Request(info["url"], headers={"User-Agent": AGENTE})
    tmp = destino.with_suffix(destino.suffix + ".parcial")
    with urllib.request.urlopen(req, timeout=120, context=contexto_ssl()) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        hecho = 0
        while True:
            b = r.read(1 << 16)
            if not b:
                break
            f.write(b)
            hecho += len(b)
            if progreso and total:
                progreso(hecho / total)
    if tmp.stat().st_size < 10_000:
        tmp.unlink()
        raise RuntimeError("Newgrounds no ha dado la canción (¿ID mal escrito o canción retirada?)")
    tmp.replace(destino)
    return destino, info


# --------------------------------------------------------------------------- Song File Hub

COMUNES = set("the you and feat with for your are not but all que los las del con por una".split())


def _normal(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


def lista_sfh(forzar: bool = False) -> list[dict]:
    """Lista pública de Song File Hub, guardada como mucho un día."""
    p = rutas.cache() / "sfh.json"
    if forzar or not p.exists() or time.time() - p.stat().st_mtime > 86400:
        b = _pedir(SFH_URL, tiempo=90)
        json.loads(b)
        p.write_bytes(b)
    return json.loads(p.read_text(encoding="utf-8"))


def buscar_sfh(id_cancion: int | None, titulo_gd: str = "", titulo_letra: str = "") -> dict:
    """¿Existe ya este mashup?

    Busca por ID de la canción de GD y también por título (las canciones oficiales
    salen por nombre, p. ej. «Clubstep»). Devuelve las entradas con esa canción de
    GD y, entre ellas, las que nombran la canción de la letra.
    """
    d = lista_sfh()
    tg = _normal(titulo_gd)
    tl = [w for w in _normal(titulo_letra).split() if len(w) >= 3 and w not in COMUNES]
    rx_gd = re.compile(r"\b" + re.escape(tg) + r"\b") if len(tg) >= 4 else None
    misma = [x for x in d if (id_cancion and str(x.get("songID")) == str(id_cancion))
             or (rx_gd and rx_gd.search(_normal(x.get("songName", ""))))]

    def coincide(x):
        n = set(_normal(x.get("songName", "")).split())
        return bool(tl) and all(w in n for w in tl)
    mashups = [x for x in misma if coincide(x)]
    campos = ("songName", "songID", "name", "state", "downloads", "songURL", "ytVideoID")
    limpia = lambda x: {k: (x.get(k).strip() if isinstance(x.get(k), str) else x.get(k)) for k in campos}
    return {"total_lista": len(d), "con_esta_cancion": len(misma),
            "mismo_mashup": [limpia(x) for x in mashups[:20]],
            "ejemplos": [limpia(x) for x in misma if x.get("state") == "mashup"][:10]}
