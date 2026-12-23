"""La ventana de CubeMix.

Una página web local (``cubemix/web``) dentro de una ventana de escritorio
(pywebview: en Windows usa el WebView2 que ya trae el sistema y en Mac el WebKit
del sistema). En Linux, y en Mac si la ventana no se puede abrir, la misma página
se abre en el navegador (Chrome o Chromium en modo aplicación si están; si no, el
navegador de siempre) y CubeMix se cierra solo al cerrar la pestaña. La página
habla con este proceso por HTTP en ``127.0.0.1`` (solo tu PC):

* ``POST /api/<metodo>``  llamadas (crear proyecto, guardar colocación...)
* ``POST /subir``          copia una canción elegida en el navegador a ``datos/subidas``
* ``GET  /eventos``        progreso del motor en directo (Server-Sent Events)
* ``GET  /p/<id>/...``     audio del proyecto para la línea de tiempo

El trabajo pesado (IA) lo hace ``cubemix.trabajador`` en otro proceso sin ventana.
Al abrir, se mira en segundo plano si hay una versión nueva (``cubemix.actualizar``).

    python -m cubemix              abre CubeMix
    python -m cubemix --navegador  solo el servidor (para probar en un navegador)
"""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import NOMBRE, REPO, __version__, actualizar, normas, proyecto, red, rutas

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
        self.pagina_vista = False         # alguna página se ha conectado a /eventos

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
            if ACTUALIZANDO.is_set():
                return {"ok": False, "error": "CubeMix se está actualizando"}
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
ACTUALIZANDO = threading.Event()   # descargando una versión nueva
CERRAR = threading.Event()         # CubeMix tiene que cerrarse (para actualizarse)
ACTUALIZACION: dict | None = None  # la versión nueva publicada, si la hay (actualizar.buscar)
ACTUALIZADA: dict | None = None    # resultado de la última actualización, para avisar una vez
ARGUMENTOS: list[str] = []         # con los que se abrió CubeMix (para volver a abrirlo igual)


def api_estado(_):
    global ACTUALIZADA
    r = {"version": __version__, "nombre": NOMBRE, "repo": REPO, "motor": MOTOR.estado_motor,
         "ocupado": MOTOR.ocupado(), "trabajo": MOTOR.trabajo, "ultimo": MOTOR.ultimo,
         "ventana": VENTANA is not None, "preparando": PREPARANDO.is_set(),
         "actualizacion": ACTUALIZACION, "actualizando": ACTUALIZANDO.is_set(), "actualizada": ACTUALIZADA}
    ACTUALIZADA = None
    return r


def comprobar_motor():
    from . import preparar

    def guardar(ev):
        MOTOR.estado_motor = ({"instalado": True, **ev.get("resultado", {})} if ev.get("ok")
                              else {"instalado": False, "error": ev.get("texto")})
        if ev.get("ok") and not preparar.motor_al_dia():       # una actualización pide otras librerías
            MOTOR.estado_motor = {"instalado": False, "actualizar": True}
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


def buscar_actualizacion() -> None:
    """Pregunta a GitHub si hay versión nueva (en un hilo, al abrir). Sin internet no pasa nada."""
    global ACTUALIZACION
    try:
        ACTUALIZACION = actualizar.buscar()
    except Exception as e:
        print(f"No he podido mirar si hay actualizaciones: {e}", flush=True)
        return
    if ACTUALIZACION:
        MOTOR.emitir({"evento": "actualizacion", **ACTUALIZACION})


def api_actualizar(_):
    """El botón «Actualizar ahora»: descarga la versión nueva, la instala y vuelve a abrir CubeMix.

    Si esta copia no puede actualizarse sola (la de desarrollo, o no hay zip para este
    sistema), abre la página de la versión en el navegador.
    """
    a = ACTUALIZACION
    if not a:
        return {"ok": False, "error": "No hay ninguna versión nueva"}
    if not a.get("instalable"):
        import webbrowser

        webbrowser.open(a["pagina"])
        return {"ok": True, "pagina": True}
    trabajando = MOTOR.ocupado() and (MOTOR.trabajo or {}).get("accion") != "comprobar"
    if trabajando or PREPARANDO.is_set():
        return {"ok": False, "error": "El motor está trabajando: espera a que acabe"}
    if ACTUALIZANDO.is_set():
        return {"ok": False, "error": "Ya se está actualizando"}
    ACTUALIZANDO.set()
    threading.Thread(target=_actualizar, args=(a,), daemon=True).start()
    return {"ok": True}


def _actualizar(a: dict) -> None:
    def progreso(v: float) -> None:
        MOTOR.emitir({"evento": "actualizando", "valor": round(v, 3)})

    try:
        nueva = actualizar.descargar(a, progreso)
        for _ in range(120):                 # la comprobación del motor al abrir dura unos segundos
            if not MOTOR.ocupado():
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("El motor no ha terminado")
        actualizar.lanzar_ayudante(nueva, ARGUMENTOS)
    except Exception as e:
        ACTUALIZANDO.clear()
        MOTOR.emitir({"evento": "actualizando", "error": str(e)})
        return
    MOTOR.emitir({"evento": "actualizando", "valor": 1, "reiniciando": True})
    time.sleep(1.5)                          # que la página llegue a enseñarlo
    CERRAR.set()
    if VENTANA is not None:
        VENTANA.destroy()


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
    normas_ = normas.canciones(d.get("titulo_gd", ""), d.get("letra_completa") or d.get("titulo_letra", ""))
    try:
        return {"ok": True, "normas": normas_,
                **red.buscar_sfh(d.get("id"), d.get("titulo_gd", ""), d.get("titulo_letra", ""))}
    except Exception as e:
        return {"ok": False, "error": str(e), "normas": normas_}      # sin Internet, las normas se miran igual


def api_crear(d):
    for k in ("gd", "letra"):
        a = d[k].get("archivo")
        if a and not Path(a).is_file():
            return {"ok": False, "error": f"No encuentro el archivo: {a}"}
    p = proyecto.crear(d.get("nombre") or "Mi mashup", d["gd"], d["letra"], d.get("tramo"),
                       d.get("preferencias"), d.get("notas", ""))
    return {"ok": True, "id": p["id"]}


def api_proyectos(_):
    return proyecto.listar()


def api_proyecto(d):
    pid = d["id"]
    c = proyecto.carpeta(pid)
    p = proyecto.cargar(pid)
    p["preferencias"] = proyecto.preferencias(p.get("preferencias"))
    a = proyecto.leer_json(c / "analisis.json")
    # letra fuerte: solo para Geometry Dash (normas de Song File Hub); avisa, no bloquea
    fuerte = normas.letra_de_analisis(a) if (p.get("gd") or {}).get("newgrounds") else []
    return {"proyecto": p, "analisis": a, "letra_fuerte": fuerte,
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


def api_proponer(d):
    """Rehace la propuesta automática (p. ej. tras cambiar las «Cosas a tener en cuenta»)."""
    return MOTOR.lanzar("proponer", d["id"])


def api_cancelar(_):
    return MOTOR.cancelar()


def api_abrir_carpeta(d):
    c = proyecto.carpeta(d["id"]) / "salida"
    c.mkdir(exist_ok=True)
    rutas.abrir(c)
    return {"ok": True}


def api_borrar(d):
    proyecto.borrar(d["id"])
    return {"ok": True}


def api_ajustes(d):
    p = proyecto.cargar(d["id"])
    p.setdefault("ajustes", {}).update(d.get("ajustes", {}))
    if "nombre" in d:
        p["nombre"] = d["nombre"]
    if "preferencias" in d:
        p["preferencias"] = proyecto.preferencias(d["preferencias"])
    if "notas" in d:
        p["notas"] = str(d["notas"] or "")[:5000]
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
        if partes == ["subir"]:
            return self._subir(url)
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

    def _subir(self, url):
        """El navegador no da la ruta de un archivo: la página manda la canción y se guarda
        en ``datos/subidas`` (si ya está, con el mismo tamaño, se usa la que hay)."""
        n = int(self.headers.get("Content-Length") or 0)
        if self.headers.get("X-CubeMix") != Manejador.clave:
            return self._rechazar(n, 403, "clave")
        nombre = urllib.parse.parse_qs(url.query).get("nombre", [""])[0]
        nombre = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", Path(nombre).name).strip(" .") or "cancion"
        if Path(nombre).suffix.lower() not in AUDIO or not 0 < n <= MAX_SUBIDA:
            return self._rechazar(n, 400, "no_audio")
        destino = rutas.subidas() / nombre
        i = 1
        while destino.exists() and destino.stat().st_size != n:
            destino = destino.with_name(f"{Path(nombre).stem} ({i}){Path(nombre).suffix}")
            i += 1
        if destino.exists():
            self._leer_y_tirar(n)
        else:
            tmp = destino.with_name(destino.name + ".parcial")
            with open(tmp, "wb") as f:
                quedan = n
                while quedan:
                    trozo = self.rfile.read(min(quedan, 1 << 20))
                    if not trozo:
                        break
                    f.write(trozo)
                    quedan -= len(trozo)
            if quedan:
                tmp.unlink(missing_ok=True)
                return self._enviar(400, json.dumps({"error": "cortado"}).encode(), "application/json")
            tmp.replace(destino)
        self._enviar(200, json.dumps({"ruta": str(destino)}, ensure_ascii=False).encode("utf-8"),
                     "application/json; charset=utf-8")

    def _leer_y_tirar(self, n: int) -> None:
        while n > 0:
            trozo = self.rfile.read(min(n, 1 << 20))
            if not trozo:
                break
            n -= len(trozo)

    def _rechazar(self, n: int, codigo: int, error: str):
        """Contesta con error. Si el navegador aún está mandando el archivo y se corta la
        conexión, solo ve "Failed to fetch": se lee antes (si no es enorme)."""
        if n <= MAX_SUBIDA:
            self._leer_y_tirar(n)
        else:
            self.close_connection = True
        self._enviar(codigo, json.dumps({"error": error}).encode(), "application/json")

    def _eventos(self):
        MOTOR.pagina_vista = True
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


AUDIO = {".mp3", ".ogg", ".wav", ".flac", ".m4a", ".opus", ".aac"}
MAX_SUBIDA = 1 << 30            # 1 GB


def servidor(puerto: int = 0, clave: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    Manejador.clave = clave or secrets.token_hex(16)
    s = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}/?clave={Manejador.clave}"


def main(argv: list[str] | None = None) -> int:
    global ACTUALIZADA, ARGUMENTOS
    argv = sys.argv[1:] if argv is None else argv
    ARGUMENTOS = list(argv)
    puerto = int(argv[argv.index("--puerto") + 1]) if "--puerto" in argv else 0
    clave = argv[argv.index("--clave") + 1] if "--clave" in argv else None   # solo para pruebas
    if "--modelos" in argv:                                                 # pruebas: modelos ya descargados
        os.environ["CUBEMIX_MODELOS"] = argv[argv.index("--modelos") + 1]
    srv, url = servidor(puerto, clave)
    comprobar_motor()
    ACTUALIZADA = actualizar.resultado_anterior()
    threading.Thread(target=actualizar.limpiar, daemon=True).start()
    threading.Thread(target=buscar_actualizacion, daemon=True).start()
    if "--navegador" in argv:        # pruebas: solo el servidor, sin abrir nada
        print(url, flush=True)
        try:
            while not CERRAR.wait(1):
                pass
        except KeyboardInterrupt:
            pass
        MOTOR.cancelar()
        srv.shutdown()
        return 0
    if rutas.SISTEMA == "linux" or not _ventana(url, "--oculto" in argv):
        _en_navegador(url)
    MOTOR.cancelar()
    srv.shutdown()
    return 0


def _ventana(url: str, oculto: bool) -> bool:
    """La ventana propia de CubeMix (Windows y Mac). Devuelve False si no se ha podido abrir."""
    global VENTANA

    def prueba():         # --oculto: abre la ventana sin enseñarla, mira la página y se cierra
        VENTANA.events.loaded.wait(60)
        time.sleep(3)
        r = VENTANA.evaluate_js("[document.title, document.querySelector('#chip-motor')?.innerText || '']")
        print("PRUEBA", json.dumps(r, ensure_ascii=False), flush=True)
        VENTANA.destroy()

    try:
        _desbloquear()
        import webview

        _id_de_aplicacion()
        if oculto:            # la prueba oculta no suena (música del menú)
            url += ("&" if "?" in url else "?") + "silencio"
        VENTANA = webview.create_window(NOMBRE, url, width=1380, height=880, min_size=(1100, 700),
                                        background_color="#140a33", text_select=False, hidden=oculto)
        VENTANA.events.shown += lambda: _poner_icono(VENTANA)
        webview.start(prueba if oculto else None, private_mode=False, storage_path=str(rutas.carpeta("navegador")))
    except Exception as e:
        VENTANA = None
        if MOTOR.pagina_vista:              # la ventana llegó a funcionar: no abrir otra
            return True
        print(f"No se ha podido abrir la ventana ({e}); voy al navegador.", flush=True)
        _apuntar(f"No se ha podido abrir la ventana: {e!r}")
        return False
    return True


def _desbloquear() -> None:
    """Windows marca lo que viene de un zip descargado ("Zone.Identifier") y .NET se niega
    entonces a cargar las DLL de pythonnet y WebView2: la ventana no se abre y CubeMix
    acababa en el navegador. Se quita la marca a las DLL que van con CubeMix (también a
    las de una actualización)."""
    if os.name != "nt":
        return
    for carpeta in {Path(sys.prefix), Path(sys.base_prefix)}:
        for raiz, _, archivos in os.walk(carpeta):
            for f in archivos:
                if f.lower().endswith((".dll", ".exe", ".pyd")):
                    try:
                        os.remove(os.path.join(raiz, f) + ":Zone.Identifier")
                    except OSError:
                        pass


def _apuntar(texto: str) -> None:
    """Deja el error en datos/registro.txt (con pythonw no hay consola donde verlo)."""
    try:
        with open(rutas.datos() / "registro.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + texto + "\n")
    except OSError:
        pass


def _en_navegador(url: str) -> None:
    """Abre CubeMix en el navegador y espera. Se cierra solo cuando no queda ninguna página
    de CubeMix abierta (30 s; la desconexión se nota al siguiente latido, cada 15 s)
    y el motor no está trabajando."""
    print(f"\nCubeMix está abierto en tu navegador. Si no lo ves, copia esta dirección:\n  {url}\n"
          "Para cerrarlo, cierra la pestaña de CubeMix (o pulsa Ctrl+C aquí).\n", flush=True)
    _abrir_navegador(url)
    sola, espera = 0.0, 0.0
    try:
        while not CERRAR.is_set():
            time.sleep(1)
            if not MOTOR.pagina_vista:
                espera += 1
                if espera > 600:             # nadie la ha abierto en 10 minutos
                    return
                continue
            sola = 0 if (MOTOR.oyentes or MOTOR.ocupado() or PREPARANDO.is_set()) else sola + 1
            if sola >= 30:
                return
    except KeyboardInterrupt:
        return


def _abrir_navegador(url: str) -> None:
    """Chrome, Chromium, Brave o Edge en modo aplicación (una ventana sin pestañas ni barra);
    si no hay ninguno, el navegador predeterminado."""
    import webbrowser

    if os.name == "nt":                 # Edge viene con Windows: ventana de aplicación, no una pestaña
        bases = [os.environ.get(v, "") for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                    r"BraveSoftware\Brave-Browser\Application\brave.exe"):
            for b in bases:
                ruta = os.path.join(b, rel)
                if b and os.path.exists(ruta):
                    try:
                        subprocess.Popen([ruta, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        return
                    except OSError:
                        pass
    if rutas.SISTEMA == "linux":
        for exe in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser",
                    "microsoft-edge", "microsoft-edge-stable"):
            ruta = shutil.which(exe)
            if ruta:
                try:
                    subprocess.Popen([ruta, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
                    return
                except OSError:
                    pass
    webbrowser.open(url)


def _id_de_aplicacion() -> None:
    """Windows agrupa la ventana como "CubeMix" en la barra de tareas, no como Python;
    en Mac, el Dock y el menú dicen "CubeMix" y llevan su icono."""
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AlonsoTlol.CubeMix")
        except Exception:
            pass
    elif rutas.SISTEMA == "mac":
        try:
            import AppKit
            import Foundation

            info = Foundation.NSBundle.mainBundle().infoDictionary()
            info["CFBundleName"] = NOMBRE
            img = AppKit.NSImage.alloc().initWithContentsOfFile_(str(rutas.WEB / "icono.png"))
            if img:
                AppKit.NSApplication.sharedApplication().setApplicationIconImage_(img)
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
