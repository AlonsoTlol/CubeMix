"""Arranca CubeMix (doble clic, sin consola). Equivale a ``python -m cubemix``."""
import os
import sys

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
os.chdir(RAIZ)

from cubemix.app import main  # noqa: E402

sys.exit(main())
