"""CubeMix: junta la voz de una canción con la música de otra, gratis y con IA local (también para NONGs de Geometry Dash).

Este paquete tiene dos mitades:

* ``cubemix.motor``: el análisis y el montaje (IA, ritmo, acordes, letra, mezcla).
  Necesita torch y compañía, que se instalan la primera vez (ver ``cubemix.preparar``).
* ``cubemix.app`` y ``cubemix/web``: la ventana. Solo necesita pywebview y la
  biblioteca estándar, para que abra al momento aunque el motor no esté instalado.
"""

__version__ = "0.1.1"
NOMBRE = "CubeMix"
REPO = "AlonsoTlol/CubeMix"


def _sin_paquetes_del_usuario() -> None:
    """Quita de ``sys.path`` la carpeta de paquetes personal del usuario (``AppData\\Roaming\\Python``).

    El Python del zip la añade aunque esté aislado con ``._pth``; si el usuario tiene
    ahí otra versión de numpy o torch, se mezclaría con la de CubeMix.
    """
    import site
    import sys

    try:
        propia = site.getusersitepackages()
    except Exception:
        return
    sys.path[:] = [p for p in sys.path if p != propia]


_sin_paquetes_del_usuario()
