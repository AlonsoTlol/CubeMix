"""Proponer qué trozo de letra va en cada parte del nivel.

El modelo es el del montaje a mano: cada **clip** es un trozo de la voz
(``a``-``b`` segundos de la canción con letra) que se mueve ``k`` compases. Un
instante ``t`` de la voz suena en el nivel en::

    destino(t) = origen_gd + compas_gd * (f * compas_voz(t) + k)

``f`` es cuántos compases del nivel dura un compás de la voz (1 casi siempre;
2 si la voz va a medio tiempo). Como ``k`` es un número entero de compases,
cada sílaba conserva su sitio dentro del compás: la letra no se descoloca.

Normas que sigue la propuesta:

* El BPM manda la canción de GD: la voz se estira en el tiempo para ajustarse.
* El estribillo entra como en la canción original respecto al golpe de la parte
  (el «ooh» de Blinding Lights en el golpe del drop).
* Estribillos en los drops, estrofas en las partes suaves; nada de gritos sobre
  partes suaves; los drops no se llenan del todo de voz.
* Se respeta el orden de la canción y cada sección se usa una vez.
* Cada opción se puntúa con los acordes del nivel (ver ``armonia.puntuar_tramo``).
* El tono: la voz NUNCA cambia de tono. Si hace falta, se mueve la canción de GD
  entera (``transporte`` en semitonos), y se prefiere no moverla.
"""

from __future__ import annotations

import difflib
import math
from dataclasses import dataclass

import numpy as np

from . import armonia
from .ritmo import Rejilla

CAPACIDAD = {"drop": 0.85, "media": 0.85, "suave": 0.8, "intro": 0.5, "final": 0.6}
ZONA = {"drop": "d", "media": "m", "suave": "s", "intro": "s", "final": "d"}
AFINIDAD = {  # (tipo de parte, tipo de sección) -> extra
    ("drop", "estribillo"): 0.6, ("drop", "pre"): 0.0, ("drop", "estrofa"): -0.1,
    ("media", "estribillo"): 0.3, ("media", "pre"): 0.25, ("media", "estrofa"): 0.25,
    ("suave", "estribillo"): -0.15, ("suave", "pre"): 0.45, ("suave", "estrofa"): 0.4,
    ("intro", "estribillo"): -0.3, ("intro", "pre"): 0.15, ("intro", "estrofa"): 0.2,
}


@dataclass
class Mapa:
    gd: Rejilla
    voz: Rejilla
    f: float = 1.0

    @property
    def velocidad(self) -> float:
        """Velocidad a la que se reproduce la voz (para ffmpeg atempo)."""
        return self.voz.compas / (self.gd.compas * self.f)

    def compas_destino(self, t, k):
        return self.f * self.voz.compas_de(t) + k

    def destino(self, t, k):
        return self.gd.origen + self.gd.compas * self.compas_destino(t, k)


def elegir_factor(gd: Rejilla, voz: Rejilla) -> float:
    r = voz.compas / gd.compas
    return min((0.5, 1.0, 2.0), key=lambda f: abs(math.log(r / f)))


def _recortar(sec: dict, frases: dict[int, dict], mapa: Mapa, k: int, limite: float):
    """Frases de la sección (desde el principio) que caben antes del compás ``limite``."""
    elegidas = []
    for fid in sec["frases"]:
        f = frases[fid]
        if mapa.compas_destino(f["b"], k) > limite:
            break
        elegidas.append(f)
    return elegidas


def proponer(mapa: Mapa, partes: list[dict], acordes: dict[int, dict], secciones: list[dict],
             frases: list[dict], mel: dict, tramo_compases: tuple[float, float],
             transportes=range(-3, 4)) -> dict:
    """Prueba cada transporte de la canción de GD y se queda con la mejor colocación."""
    resultados = []
    for s in transportes:
        clips, puntos = _voraz(mapa, partes, acordes, secciones, frases, mel, tramo_compases, s)
        total = puntos - 0.03 * abs(s)      # cambiar de tono tiene un coste pequeño (deriva, limitador)
        resultados.append((total, s, clips))
    resultados.sort(key=lambda r: -r[0])
    total, s, clips = resultados[0]
    return {"transporte": s, "clips": clips, "puntos": round(total, 3),
            "alternativas": [{"transporte": r[1], "puntos": round(r[0], 3)} for r in resultados]}


def _voraz(mapa, partes, acordes, secciones, frases_l, mel, tramo, s):
    frases = {f["id"]: f for f in frases_l}
    c_ini, c_fin = tramo
    usadas = set()
    siguiente = 0
    clips = []
    total = 0.0
    for n_p, p in enumerate(partes):
        ini, fin = max(p["ini"], math.ceil(c_ini)), min(p["fin"], math.floor(c_fin))
        antes_de_drop = n_p + 1 < len(partes) and partes[n_p + 1]["tipo"] == "drop" and p["tipo"] != "drop"
        tipos = {x["id"]: x["tipo"] for x in secciones}
        largo = fin - ini
        if largo < 2 or (p["tipo"] == "intro" and largo < 8):
            continue
        cap = CAPACIDAD.get(p["tipo"], 0.8) * largo
        pos, ocupado = ini, 0.0
        en_parte = []
        while pos < fin - 1:
            mejor = None
            for sec, k, extra in _candidatas(secciones, usadas, mapa, pos, fin, antes_de_drop, tipos, clips[-1] if clips else None):
                limite = min(fin + 0.5, ini + cap + 1, c_fin - 0.25)
                fr = _recortar(sec, frases, mapa, k, limite)
                if not fr:
                    continue
                a, b = fr[0]["a"], fr[-1]["b"]
                dur = mapa.compas_destino(b, k) - (pos)
                ac = armonia.puntuar_tramo(mel, a, b, lambda t, k=k: mapa.compas_destino(t, k), acordes, s)
                if ac is None:
                    continue
                pt = ac + AFINIDAD.get((p["tipo"], sec["tipo"]), 0.0)
                if sec["id"] < siguiente:
                    pt -= 0.4                           # mejor seguir el orden de la canción...
                else:
                    pt -= 0.025 * (sec["id"] - siguiente)   # ...sin saltarse media canción
                if p["tipo"] in ("suave", "intro") and sec.get("intensidad", 0.5) > 0.75:
                    pt -= 0.5                           # gritos sobre una parte suave no pegan
                pt -= 0.15 * max(0, len(sec["frases"]) - len(fr)) / max(1, len(sec["frases"]))
                texto = " ".join(f["texto"] for f in fr)
                if any(difflib.SequenceMatcher(None, texto, c["texto"]).ratio() > 0.7 for c in clips):
                    pt -= 0.8                               # la misma letra otra vez: mejor algo distinto
                n_palabras = sum(len(f["texto"].split()) for f in fr)
                if n_palabras < 3:
                    continue                                # un «oh» suelto no es una frase
                if mapa.f * (b - a) / mapa.voz.compas < 1.5:
                    pt -= 0.3                               # trocitos sueltos: mejor frases enteras
                pt += extra                                 # como en el original (bloques seguidos, pre -> drop)
                if mejor is None or pt > mejor[0]:
                    mejor = (pt, sec, k, a, b, dur, fr)
            if mejor is None or mejor[0] < 0.05:
                break
            pt, sec, k, a, b, dur, fr = mejor
            usadas.add(sec["id"])
            siguiente = sec["id"] + 1
            clip = {"a": round(a, 3), "b": round(b, 3), "k": k, "zona": ZONA.get(p["tipo"], "m"), "db": 0.0,
                    "eco": 0.0, "texto": " ".join(f["texto"] for f in fr), "seccion": sec["id"],
                    "parte": p["tipo"], "puntos": round(pt, 2)}
            clips.append(clip)
            en_parte.append(clip)
            total += pt * dur
            ocupado += dur
            fin_clip = mapa.compas_destino(b, k)
            pos = max(pos, ini + 4 * math.ceil((fin_clip - ini - 0.25) / 4))
            if ocupado >= cap - 1:
                break
        if en_parte and p["tipo"] in ("drop", "media"):
            en_parte[-1]["eco"] = 0.35                 # eco al acabar la frase final de la parte
    for i, c in enumerate(clips):
        c["id"] = i
    return clips, total / max(1.0, c_fin - c_ini)


def _candidatas(secciones, usadas, mapa, pos, fin, antes_de_drop, tipos, anterior):
    """(sección, salto, extra) posibles en ``pos``:

    * con su golpe al empezar el hueco;
    * si es la que sigue en el original a la última colocada, con el MISMO salto
      (bloques seguidos como en la canción: extra +0,25);
    * si después viene un drop, colocada para que la sección que la sigue en el
      original (el estribillo) caiga justo en el golpe del drop (extra +0,3).
    """
    por_id = {s["id"]: s for s in secciones}
    for sec in secciones:
        if sec["id"] in usadas:
            continue
        k0 = int(round(pos - mapa.f * sec["golpe"]))
        yield sec, k0, 0.0
        if anterior and sec["id"] == anterior["seccion"] + 1:
            ka = anterior["k"]
            if mapa.compas_destino(sec["a"], ka) >= mapa.compas_destino(anterior["b"], ka) - 0.01 and ka != k0:
                yield sec, ka, 0.25
        if antes_de_drop:
            sig = por_id.get(sec["id"] + 1)
            if sig is not None and tipos.get(sig["id"]) == "estribillo":
                k1 = int(round(fin - mapa.f * sig["golpe"]))
                extra = 0.3
            else:
                k1 = int(round(fin - mapa.f * (sec["golpe"] + sec["compases"])))
                extra = 0.0
            if k1 > k0:
                yield sec, k1, extra


def puntuar_clip(mapa: Mapa, clip: dict, acordes: dict[int, dict], mel: dict, transporte: int) -> float | None:
    return armonia.puntuar_tramo(mel, clip["a"], clip["b"], lambda t: mapa.compas_destino(t, clip["k"]), acordes, transporte)
