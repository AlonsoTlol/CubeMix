"""La ventana de CubeMix.

Una página web local (``cubemix/web``) dentro de una ventana de escritorio
(pywebview, que en Windows usa el WebView2 que ya trae el sistema). La página
habla con este proceso por HTTP en ``127.0.0.1`` (solo tu PC):

* ``POST /api/<metodo>``  llamadas (crear proyecto, guardar colocación...)
* ``GET  /eventos``        progreso del motor en directo (Server-Sent Events)
* ``GET  /p/<id>/...``     audio del proyecto para la línea de tiempo

El trabajo pesado (IA) lo hace ``cubemix.trabajador`` en otro proceso sin ventana.

    python -m cubemix              abre CubeMix
    python -m cubemix --navegador  solo el servidor (para probar en un navegador)
"""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import NOMBRE, REPO, __version__, proyecto, red, rutas

mimetypes.add_type("font/ttf", ".ttf")
mimetypes.add_type("text/javascript", ".js")
SIN_VENTANA = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


class Motor:
    """Lanza el proceso del motor (uno cada vez) y reparte sus eventos."""

    def __init__(self):
        self.oyentes: list[queue.Queue] = []
        self.proc: subprocess.Popen | None = None
        self.trabajo: dict | None = None
        self.ultimo: dict = {}
        self.estado_motor: dict | None = None
        self.bloqueo = threading.Lock()

    def emitir(self, ev: dict) -> None:
        if self.trabajo:
            ev.setdefault("trabajo", self.trabajo["accion"])
            ev.setdefault("proyecto", self.trabajo.get("proyecto"))
        self.ultimo = ev if ev.get("evento") != "log" else self.ultimo
        for q in list(self.oyentes):
            q.put(ev)

    def ocupado(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def lanzar(self, accion: str, *args: str, al_acabar=None) -> dict:
        with self.bloqueo:
            if self.ocupado():
                return {"ok": False, "error": "El motor ya está trabajando"}
            log = open(rutas.carpeta("registros") / f"{time.strftime('%Y%m%d-%H%M%S')}-{accion}.log", "w", encoding="utf-8")
            self.trabajo = {"accion": accion, "proyecto": args[0] if args else None, "inicio": time.time()}
            self.proc = subprocess.Popen([rutas.python_motor(), "-m", "cubemix.trabajador", accion, *args],
                                         stdout=subprocess.PIPE, stderr=log, env=rutas.entorno_motor(),
                                         cwd=str(rutas.RAIZ), creationflags=SIN_VENTANA, text=True, encoding="utf-8")
            threading.Thread(target=self._leer, args=(self.proc, log, al_acabar), daemon=True).start()
            return {"ok": True}

    def _leer(self, proc, log, al_acabar):
        fin = None
        for linea in proc.stdout:
            try:
                ev = json.loads(linea)
            except json.JSONDecodeError:
                log.write(linea)
                continue
            if ev.get("evento") in ("fin", "error"):
                fin = ev
            self.emitir(ev)
        proc.wait()
        log.close()
        if fin is None:
            fin = {"evento": "error", "texto": "El motor se ha cerrado sin terminar"}
            self.emitir(fin)
        if al_acabar:
            al_acabar(fin)
        self.trabajo = None

    def cancelar(self) -> dict:
        if self.ocupado():
            self.proc.kill()
            return {"ok": True}
        return {"ok": False}


MOTOR = Motor()
VENTANA = None


# --------------------------------------------------------------------------- API

PREPARANDO = threading.Event()     # "Preparar" no usa el proceso del motor: va en un hilo


def api_estado(_):
    return {"version": __version__, "nombre": NOMBRE, "repo": REPO, "motor": MOTOR.estado_motor,
            "ocupado": MOTOR.ocupado(), "trabajo": MOTOR.trabajo, "ultimo": MOTOR.ultimo,
            "ventana": VENTANA is not None, "preparando": PREPARANDO.is_set()}


def comprobar_motor():
    def guardar(ev):
        MOTOR.estado_motor = ({"instalado": True, **ev.get("resultado", {})} if ev.get("ok")
                              else {"instalado": False, "error": ev.get("texto")})
        MOTOR.emitir({"evento": "motor", **MOTOR.estado_motor})
    MOTOR.lanzar("comprobar", al_acabar=guardar)


def api_preparar(_):
    from . import preparar

    if MOTOR.ocupado() or PREPARANDO.is_set():
        return {"ok": False, "error": "El motor está ocupado"}
    PREPARANDO.set()

    def emitir(ev: dict) -> None:
        ev.setdefault("trabajo", "preparar")       # la página reparte los eventos por trabajo
        MOTOR.emitir(ev)

    def al_acabar() -> None:
        PREPARANDO.clear()
        comprobar_motor()

    threading.Thread(target=preparar.instalar, args=(emitir, al_acabar), daemon=True).start()
    return {"ok": True}


def api_elegir_archivo(d):
    if VENTANA is None:
        return {"ruta": None, "motivo": "sin_ventana"}
    import webview

    tipos = ("Audio (*.mp3;*.ogg;*.wav;*.flac;*.m4a;*.opus;*.aac)", "Todos (*.*)")
    r = VENTANA.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False, file_types=tipos)
    return {"ruta": r[0] if r else None}


def api_newgrounds(d):
    return red.info_newgrounds(int(d["id"]))


def api_sfh(d):
    try:
        return {"ok": True, **red.buscar_sfh(d.get("id"), d.get("titulo_gd", ""), d.get("titulo_letra", ""))}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def api_crear(d):
    for k in ("gd", "letra"):
        a = d[k].get("archivo")
        if a and not Path(a).is_file():
            return {"ok": False, "error": f"No encuentro el archivo: {a}"}
    p = proyecto.crear(d.get("nombre") or "Mi mashup", d["gd"], d["letra"], d.get("tramo"))
    return {"ok": True, "id": p["id"]}


def api_proyectos(_):
    return proyecto.listar()


def api_proyecto(d):
    pid = d["id"]
    c = proyecto.carpeta(pid)
    return {"proyecto": proyecto.cargar(pid), "analisis": proyecto.leer_json(c / "analisis.json"),
            "colocacion": proyecto.leer_json(c / "colocacion.json"), "informe": proyecto.leer_json(c / "salida" / "informe.json"),
            "vistas": sorted(f.name for f in (c / "vista").glob("*.wav")) if (c / "vista").exists() else []}


def api_guardar_colocacion(d):
    c = proyecto.carpeta(d["id"])
    col = d["colocacion"]
    col["editada"] = True
    proyecto.escribir_json(c / "colocacion.json", col)
    return {"ok": True}


def api_restaurar_propuesta(d):
    c = proyecto.carpeta(d["id"])
    a = proyecto.leer_json(c / "analisis.json")
    proyecto.escribir_json(c / "colocacion.json", dict(a["propuesta"], editada=False))
    return {"ok": True, "colocacion": proyecto.leer_json(c / "colocacion.json")}


def api_analizar(d):
    return MOTOR.lanzar("analizar", d["id"])


def api_tono(d):
    return MOTOR.lanzar("tono", d["id"], str(int(d["semitonos"])))


def api_montar(d):
    return MOTOR.lanzar("montar", d["id"])


def api_cancelar(_):
    return MOTOR.cancelar()


def api_abrir_carpeta(d):
    c = proyecto.carpeta(d["id"]) / "salida"
    c.mkdir(exist_ok=True)
    if os.name == "nt":
        os.startfile(str(c))  # noqa: S606  (solo cuando el usuario pulsa el botón)
    return {"ok": True}


def api_borrar(d):
    proyecto.borrar(d["id"])
    return {"ok": True}


def api_ajustes(d):
    p = proyecto.cargar(d["id"])
    p.setdefault("ajustes", {}).update(d.get("ajustes", {}))
    if "nombre" in d:
        p["nombre"] = d["nombre"]
    proyecto.guardar(p)
    return {"ok": True}


API = {k[4:]: v for k, v in globals().items() if k.startswith("api_")}


# --------------------------------------------------------------------------- servidor

class Manejador(BaseHTTPRequestHandler):
    server_version = f"CubeMix/{__version__}"
    clave = ""

    def log_message(self, *a):
        pass

    def _enviar(self, codigo: int, cuerpo: bytes, tipo: str, extra: dict | None = None):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _archivo(self, ruta: Path):
        if not ruta.is_file():
            return self._enviar(404, b"no", "text/plain")
        tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        tam = ruta.stat().st_size
        rango = self.headers.get("Range")
        if rango and rango.startswith("bytes="):
            a, _, b = rango[6:].partition("-")
            a = int(a or 0)
            b = int(b) if b else tam - 1
            with open(ruta, "rb") as f:
                f.seek(a)
                datos = f.read(b - a + 1)
            return self._enviar(206, datos, tipo, {"Content-Range": f"bytes {a}-{b}/{tam}", "Accept-Ranges": "bytes"})
        self._enviar(200, ruta.read_bytes(), tipo, {"Accept-Ranges": "bytes"})

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        partes = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        if not partes:
            return self._archivo(rutas.WEB / "index.html")
        if partes[0] == "eventos":
            return self._eventos()
        if partes[0] == "p" and len(partes) >= 4 and partes[2] in ("vista", "salida"):
            base = proyecto.carpeta(partes[1]) / partes[2]
            ruta = (base / "/".join(partes[3:])).resolve()
            if base.resolve() in ruta.parents:
                return self._archivo(ruta)
            return self._enviar(403, b"no", "text/plain")
        ruta = (rutas.WEB / "/".join(partes)).resolve()
        if rutas.WEB.resolve() in ruta.parents:
            return self._archivo(ruta)
        self._enviar(404, b"no", "text/plain")

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        partes = [p for p in url.path.split("/") if p]
        if len(partes) != 2 or partes[0] != "api" or partes[1] not in API:
            return self._enviar(404, b"{}", "application/json")
        if self.headers.get("X-CubeMix") != Manejador.clave:      # solo la página de CubeMix
            return self._enviar(403, b"{}", "application/json")
        n = int(self.headers.get("Content-Length") or 0)
        try:
            datos = json.loads(self.rfile.read(n) or b"{}")
            r = API[partes[1]](datos)
            cuerpo = json.dumps(r, ensure_ascii=False, default=str).encode("utf-8")
            self._enviar(200, cuerpo, "application/json; charset=utf-8")
        except Exception as e:
            self._enviar(500, json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False).encode(), "application/json")

    def _eventos(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        q: queue.Queue = queue.Queue()
        MOTOR.oyentes.append(q)
        try:
            while True:
                try:
                    ev = q.get(timeout=15)
                    self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n".encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": sigo\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            MOTOR.oyentes.remove(q)


def servidor(puerto: int = 0, clave: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    Manejador.clave = clave or secrets.token_hex(16)
    s = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}/?clave={Manejador.clave}"


def main(argv: list[str] | None = None) -> int:
    global VENTANA
    argv = sys.argv[1:] if argv is None else argv
    puerto = int(argv[argv.index("--puerto") + 1]) if "--puerto" in argv else 0
    clave = argv[argv.index("--clave") + 1] if "--clave" in argv else None   # solo para pruebas
    if "--modelos" in argv:                                                 # pruebas: modelos ya descargados
        os.environ["CUBEMIX_MODELOS"] = argv[argv.index("--modelos") + 1]
    srv, url = servidor(puerto, clave)
    comprobar_motor()
    if "--navegador" in argv:
        print(url, flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
    import webview

    oculto = "--oculto" in argv      # prueba: abre la ventana sin enseñarla, mira la página y se cierra
    _id_de_aplicacion()
    VENTANA = webview.create_window(NOMBRE, url, width=1380, height=880, min_size=(1100, 700),
                                    background_color="#140a33", text_select=False, hidden=oculto)
    VENTANA.events.shown += lambda: _poner_icono(VENTANA)

    def prueba():
        VENTANA.events.loaded.wait(60)
        time.sleep(3)
        r = VENTANA.evaluate_js("[document.title, document.querySelector('#chip-motor')?.innerText || '']")
        print("PRUEBA", json.dumps(r, ensure_ascii=False), flush=True)
        VENTANA.destroy()

    webview.start(prueba if oculto else None, private_mode=False, storage_path=str(rutas.carpeta("navegador")))
    MOTOR.cancelar()
    srv.shutdown()
    return 0


def _id_de_aplicacion() -> None:
    """Windows agrupa la ventana como "CubeMix" en la barra de tareas, no como Python."""
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AlonsoTlol.CubeMix")
        except Exception:
            pass


def _poner_icono(ventana) -> None:
    """Pone el icono de CubeMix a la ventana (si no, sale el de Python)."""
    ico = rutas.WEB / "icono.ico"
    if os.name != "nt" or not ico.exists():
        return
    try:
        import ctypes

        hwnd = int(ventana.native.Handle.ToInt64())
        u = ctypes.windll.user32
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        for tipo, lado in ((1, 256), (0, 32)):             # ICON_BIG, ICON_SMALL
            h = u.LoadImageW(None, str(ico), 1, lado, lado, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
            if h:
                u.SendMessageW(hwnd, 0x80, tipo, h)          # WM_SETICON
    except Exception:
        pass
