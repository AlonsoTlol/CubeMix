"""Proponer qué trozo de letra va en cada parte del nivel.

El modelo es el del montaje a mano: cada **clip** es un trozo de la voz
(``a``-``b`` segundos de la canción con letra) que se mueve ``k`` compases. Un
instante ``t`` de la voz suena en el nivel en::

    destino(t) = origen_gd + compas_gd * (f * compas_voz(t) + k)

``f`` es cuántos compases del nivel dura un compás de la voz (1 casi siempre;
2 si la voz va a medio tiempo). Como ``k`` es un número entero de compases,
cada sílaba conserva su sitio dentro del compás: la letra no se descoloca.

La propuesta copia cómo se hicieron a mano los mashups aprobados
(``docs/ejemplos-mashups-aprobados.md``):

1. **El golpe manda.** Cada drop empieza con un estribillo entero, colocado para
   que su golpe (el «ooh» de Blinding Lights) caiga en el primer tiempo del drop,
   igual que en la canción original. Los estribillos van en el orden de la canción.
2. **Bloques largos con un solo k.** Lo que sigue al estribillo en la canción
   sigue con el mismo ``k``; y lo que lo precede (el pre-estribillo) también, para
   que llegue sin corte al golpe. Solo se cambia de ``k`` al cambiar de parte.
   En un drop se elige entre seguir el bloque anterior o empezar otro estribillo
   según cómo encaja con los acordes (por ventanas de 2 compases: un choque
   corto se oye aunque la media sea buena).
3. **Siempre hacia delante** en la canción; los estribillos no se cortan a media
   frase y no se rellenan huecos con trocitos sueltos.
4. **Entrada y final.** Si el tramo empieza en silencio, una frase corta del
   principio de la canción; al final, una frase de cierre con eco largo que se
   apaga antes de que acabe el tramo.
5. **El tono:** la voz NUNCA cambia de tono. Si hace falta, se mueve la canción
   de GD entera (``transporte`` en semitonos), y se prefiere no moverla.
"""

from __future__ import annotations

import difflib
import math
from dataclasses import dataclass, field

import numpy as np

from . import armonia
from .partes import ajustar_a_frases
from .ritmo import Rejilla

ZONA = {"drop": "d", "media": "m", "suave": "s", "intro": "s", "final": "m"}
ECO_BLOQUE = 0.35          # eco al acabar cada bloque (la frase no se corta en seco)
ECO_FINAL, DB_FINAL = 0.6, 0.3
NOTA_MINIMA = 0.1          # por debajo, mejor dejar la parte sin voz
NO_PEGA = 0.3              # media de acordes por debajo de esto: avisar al usuario
CHOQUE = 0.0               # una ventana de 2 compases por debajo de esto choca con los acordes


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


def puntuar_clip(mapa: Mapa, clip: dict, acordes: dict[int, dict], mel: dict, transporte: int) -> float | None:
    return armonia.puntuar_tramo(mel, clip["a"], clip["b"], lambda t: mapa.compas_destino(t, clip["k"]), acordes, transporte)


# --------------------------------------------------------------------------- propuesta

def proponer(mapa: Mapa, partes: list[dict], acordes: dict[int, dict], secciones: list[dict],
             frases: list[dict], mel: dict, tramo_compases: tuple[float, float],
             transportes=range(-3, 4)) -> dict:
    """Prueba cada transporte de la canción de GD y se queda con la mejor colocación."""
    partes = ajustar_a_frases(partes)
    resultados = []
    for s in transportes:
        plan = _Plan(mapa, partes, acordes, secciones, frases, mel, tramo_compases, s)
        clips, nota = plan.hacer()
        total = nota - 0.03 * abs(s)        # cambiar de tono tiene un coste pequeño (deriva, limitador)
        resultados.append((total, s, clips, plan.media))
    resultados.sort(key=lambda r: -r[0])
    total, s, clips, media = resultados[0]
    out = {"transporte": s, "clips": clips, "puntos": round(total, 3), "partes": partes,
           "alternativas": [{"transporte": r[1], "puntos": round(r[0], 3)} for r in resultados]}
    if not clips or media < NO_PEGA:
        out["aviso"] = "no_pega"            # mejor decirlo que montar algo que suena mal
    return out


@dataclass
class _Grupo:
    """Frases seguidas de la canción que suenan con el mismo ``k``."""
    k: int
    bloque: int
    frases: list[dict]
    papel: str = "bloque"                   # bloque, entrada o final
    nota: float = 0.0


@dataclass
class _Plan:
    mapa: Mapa
    partes: list[dict]
    acordes: dict
    secciones: list[dict]
    frases_l: list[dict]
    mel: dict
    tramo: tuple[float, float]
    s: int
    grupos: list[_Grupo] = field(default_factory=list)
    media: float = 0.0

    def __post_init__(self):
        self.frases = {f["id"]: f for f in self.frases_l}
        self.sec = {x["id"]: x for x in self.secciones}
        self.de_frase = {fid: x["id"] for x in self.secciones for fid in x["frases"]}
        self.c_ini, self.c_fin = self.tramo
        self.n_bloques = 0
        # el final: la última parte, si no es un drop y es corta
        ult = self.partes[-1] if self.partes else None
        self.parte_final = (ult if ult and ult["tipo"] != "drop" and len(self.partes) > 1
                            and 3 <= min(ult["fin"], self.c_fin) - ult["ini"] <= 10 else None)
        self.limite_final = self.parte_final["ini"] - 0.25 if self.parte_final else self.c_fin - 1.5
        drops = [p for p in self.partes if p["tipo"] == "drop"]
        self.mel_drop = max((p.get("melodia_db") or -99 for p in drops), default=-99)

    # ---- medidas

    def x(self, t, k):
        return self.mapa.compas_destino(t, k)

    def nota(self, frs: list[dict], k: int, choque: float = CHOQUE) -> float | None:
        """Encaje con los acordes: mitad la media y mitad la peor ventana de 2 compases.
        ``None`` si apenas hay voz o si alguna ventana choca (un choque corto se oye
        aunque la media sea buena: el estribillo encima de un cambio de acordes)."""
        if not frs:
            return None
        a, b = frs[0]["a"], frs[-1]["b"]
        media = armonia.puntuar_tramo(self.mel, a, b, lambda t: self.x(t, k), self.acordes, self.s)
        if media is None:
            return None
        v = armonia.puntuar_ventanas(self.mel, a, b, lambda t: self.x(t, k), self.acordes, self.s)
        peor = min(v.values()) if v else media
        if peor < choque:
            return None
        return 0.5 * media + 0.5 * min(peor, media)

    def ocupado(self):
        for g in self.grupos:
            for f in g.frases:
                yield self.x(f["a"], g.k), self.x(f["b"], g.k)

    def libre(self, f, k, margen=0.1) -> bool:
        a, b = self.x(f["a"], k), self.x(f["b"], k)
        if a < self.c_ini or b > self.c_fin - 0.25:
            return False
        return all(b + margen <= o0 or a >= o1 + margen for o0, o1 in self.ocupado())

    def usadas(self) -> set[int]:
        return {f["id"] for g in self.grupos for f in g.frases}

    def ultima_seccion(self) -> int:
        return max((self.de_frase.get(f["id"], -1) for g in self.grupos if g.papel == "bloque" for f in g.frases), default=-1)

    def parte_de(self, c: float) -> dict | None:
        for p in self.partes:
            if p["ini"] <= c < p["fin"]:
                return p
        return None

    # ---- pasos

    def hacer(self):
        self._drops()
        self._pre()
        self._rellenar()
        self._final()
        self._entrada()
        return self._clips()

    def _bloques_estribillo(self, despues_de: int) -> list[list[dict]]:
        """Estribillos de la canción desde ``despues_de``: la sección con el título y las
        que la siguen y también son estribillo (las dos mitades van juntas)."""
        out = []
        ids = sorted(self.sec)
        for n, i in enumerate(ids):
            s = self.sec[i]
            if i <= despues_de or s.get("tipo") != "estribillo":
                continue
            empieza = s.get("con_titulo") or n == 0 or self.sec[ids[n - 1]].get("tipo") != "estribillo"
            if not empieza:
                continue
            bloque = [s]
            for j in ids[n + 1:]:
                t = self.sec[j]
                if t.get("tipo") != "estribillo" or t.get("con_titulo"):
                    break
                bloque.append(t)
            out.append(bloque)
        return out

    def _frases_que_caben(self, secs: list[dict], k: int, limite: float, enteras=False) -> list[dict]:
        """Frases de ``secs`` (en orden) que caben con ``k`` antes de ``limite``. Se para en la
        primera que no cabe; con ``enteras`` solo se añaden secciones completas."""
        out = []
        for s in secs:
            trozo = []
            for fid in s["frases"]:
                f = self.frases[fid]
                if fid in self.usadas() or self.x(f["b"], k) > limite or not self.libre(f, k):
                    break
                trozo.append(f)
            completa = len(trozo) == len(s["frases"])
            if enteras and not completa:
                break
            out += trozo
            if not completa:
                break
        return out

    def _seguir(self, g: _Grupo, limite: float) -> list[dict]:
        """Lo que sigue en la canción a ``g`` con su mismo ``k``, hasta ``limite``."""
        ult = self.de_frase.get(g.frases[-1]["id"], -1)
        resto = [f for f in self.sec[ult]["frases"] if f > g.frases[-1]["id"]] if ult in self.sec else []
        secs = ([{"frases": resto}] if resto else []) + [self.sec[i] for i in sorted(self.sec) if i > ult]
        return self._frases_que_caben(secs, g.k, limite)

    def _drops(self):
        drops = [p for p in self.partes if p["tipo"] == "drop"]
        for n, p in enumerate(drops):
            ini = max(p["ini"], math.ceil(self.c_ini))
            if min(p["fin"], self.c_fin) - ini < 4:
                continue
            sig = next((q["ini"] for q in drops[n + 1:] if q["ini"] > ini), None)
            limite = min(sig - 0.25 if sig is not None else self.c_fin, self.limite_final)
            opciones = []
            # a) seguir el bloque anterior con su mismo k, si su continuación cae aquí
            prev = next((g for g in reversed(self.grupos) if g.papel == "bloque"), None)
            if prev is not None:
                frs = self._seguir(prev, limite)
                if frs and self.x(frs[0]["a"], prev.k) <= ini + 2:
                    nt = self.nota(frs, prev.k)
                    if nt is not None:
                        opciones.append((nt + 0.25, nt, prev.k, frs, prev))
            # b) el siguiente estribillo de la canción, con su golpe en el primer tiempo del drop
            for bloque in self._bloques_estribillo(self.ultima_seccion())[:2]:
                k = int(round(ini - self.mapa.f * bloque[0]["golpe"]))
                frs = self._frases_que_caben(bloque, k, limite)
                if not frs or frs[0]["id"] != bloque[0]["frases"][0]:
                    continue                    # el estribillo empieza por su principio o no va
                nt = self.nota(frs, k)
                if nt is not None:
                    # el mismo estribillo otra vez suma menos: si lo que sigue en la canción
                    # (el puente) encaja mejor con los acordes, va eso
                    ya = {self.de_frase.get(f["id"]) for g in self.grupos for f in g.frases}
                    repe = any(difflib.SequenceMatcher(None, bloque[0]["texto"], self.sec[i]["texto"]).ratio() > 0.7
                               for i in ya if i in self.sec)
                    opciones.append((nt + (0.3 if repe else 0.6), nt, k, frs, None))
                break                           # solo el siguiente: el orden de la canción manda
            if not opciones:
                continue
            _, nt, k, frs, prev_g = max(opciones, key=lambda o: o[0])
            if nt < NOTA_MINIMA:
                continue
            if prev_g is not None:
                prev_g.frases += frs
            else:
                self.n_bloques += 1
                self.grupos.append(_Grupo(k, self.n_bloques, frs, nota=nt))

    def _pre(self):
        """Antes de cada estribillo, lo que lo precede en la canción con el mismo ``k``,
        para que llegue sin corte al golpe (el pre-estribillo)."""
        for g in list(self.grupos):
            if g.papel != "bloque":
                continue
            primera = g.frases[0]["id"]
            sec0 = self.de_frase.get(primera)
            if sec0 is None:
                continue
            # piezas hacia atrás: lo que falte de la sección del estribillo, o si no la
            # sección de justo antes (las dos se pueden recortar por delante); las de más
            # atrás, solo enteras (nada de un «baby» suelto)
            resto = [f for f in self.sec[sec0]["frases"] if f < primera]
            anteriores = sorted((i for i in self.sec if i < sec0), reverse=True)
            piezas = ([resto] if resto else []) + [self.sec[i]["frases"] for i in anteriores]
            nuevas = []
            for n, ids in enumerate(piezas):
                trozo = []
                for fid in reversed(ids):
                    f = self.frases[fid]
                    if fid in self.usadas() or not self.libre(f, g.k, 0.25):
                        break
                    trozo.insert(0, f)
                completa = len(trozo) == len(ids)
                if n > 0 and not completa:
                    break
                nuevas = trozo + nuevas
                if not completa:
                    break
            if sum(len(f["texto"].split()) for f in nuevas) < 3:
                continue
            nt = self.nota(nuevas, g.k)
            if nt is not None and nt >= NOTA_MINIMA:
                g.frases = nuevas + g.frases

    def _rellenar(self):
        """Partes largas que se han quedado sin voz: lo que sigue en la canción, en orden,
        con el golpe de la sección al empezar la parte. (En un drop solo pasa si la canción
        no tiene un estribillo claro.)"""
        for p in self.partes:
            if p is self.parte_final:
                continue
            ini, fin = max(p["ini"], math.ceil(self.c_ini)), min(p["fin"], self.limite_final)
            if fin - ini < 6:
                continue
            con_voz = sum(max(0.0, min(b, fin) - max(a, ini)) for a, b in self.ocupado())
            if con_voz > 0.3 * (fin - ini):
                continue
            ult = self.ultima_seccion()
            for i in sorted(self.sec):
                s = self.sec[i]
                if i <= ult or (s.get("tipo") == "estribillo" and p["tipo"] != "drop"):
                    continue
                k = int(round(ini - self.mapa.f * s["golpe"]))
                frs = self._frases_que_caben([self.sec[j] for j in sorted(self.sec) if j >= i], k, fin, enteras=True)
                if sum(len(f["texto"].split()) for f in frs) < 3:
                    continue
                nt = self.nota(frs, k)
                if nt is not None and nt >= 0.2:
                    self.n_bloques += 1
                    self.grupos.append(_Grupo(k, self.n_bloques, frs, nota=nt))
                break

    def _candidatas_sueltas(self, max_compases: float, min_compases: float):
        """Frases sueltas (o dos seguidas de la misma sección) que no se han usado."""
        usados = [" ".join(f["texto"] for f in g.frases) for g in self.grupos]
        for s in self.secciones:
            fr = s["frases"]
            for n in range(len(fr)):
                for m in (1, 2):
                    ids = fr[n:n + m]
                    if len(ids) < m or any(i in self.usadas() for i in ids):
                        continue
                    frs = [self.frases[i] for i in ids]
                    texto = " ".join(f["texto"] for f in frs)
                    largo = self.mapa.f * (self.mapa.voz.compas_de(frs[-1]["b"]) - self.mapa.voz.compas_de(frs[0]["a"]))
                    if len(texto.split()) < 3 or not min_compases <= largo <= max_compases:
                        continue
                    if any(difflib.SequenceMatcher(None, texto, u).ratio() > 0.6 or texto in u for u in usados):
                        continue            # la misma letra otra vez no
                    yield s, frs, texto

    def _final(self):
        """La última parte: una frase de cierre que termina en una palabra larga y deja
        sitio para que el eco se apague antes del final del tramo."""
        p = self.parte_final
        if p is None:
            return
        ini = p["ini"]
        hasta = self.c_fin - 1.5
        mejor = None
        for s, frs, texto in self._candidatas_sueltas(4.0, 1.5):
            k = ini - math.floor(self.x(frs[0]["a"], 0) + 0.25)    # entra al empezar la parte
            if self.x(frs[-1]["b"], k) > hasta or not all(self.libre(f, k, 0.5) for f in frs):
                continue
            nt = self.nota(frs, k)
            if nt is None:
                continue
            # un cierre acaba en una palabra larga («baby~») donde el eco luce
            pt = nt + 0.35 * min(1.0, _ultima_palabra(frs[-1]))
            if mejor is None or pt > mejor[0]:
                mejor = (pt, nt, k, frs)
        if mejor and mejor[1] >= NOTA_MINIMA:
            self.n_bloques += 1
            self.grupos.append(_Grupo(mejor[2], self.n_bloques, mejor[3], "final", mejor[1]))

    def _entrada(self):
        """Si el tramo empieza callado más de 2 compases, una frase corta de antes en la
        canción; la primera frase de la canción es la entrada más natural."""
        inicios = [a for a, _ in self.ocupado()]
        if not inicios:
            return
        primero = min(inicios)
        hueco = primero - self.c_ini
        if hueco < 2:
            return
        sec_primera = min(self.de_frase.get(f["id"], 99) for g in self.grupos for f in g.frases)
        mejor = None
        for s, frs, texto in self._candidatas_sueltas(hueco - 0.75, 0.3):
            if s["id"] >= sec_primera:
                continue
            k = math.ceil(self.c_ini + 0.15 - self.x(frs[0]["a"], 0))
            if self.x(frs[-1]["b"], k) > primero - 0.5 or not all(self.libre(f, k, 0.5) for f in frs):
                continue
            nt = self.nota(frs, k)
            if nt is None:
                continue
            pt = nt + (0.3 if frs[0]["id"] == min(self.frases) else 0.0)
            if mejor is None or pt > mejor[0]:
                mejor = (pt, nt, k, frs)
        if mejor and mejor[1] >= NOTA_MINIMA:
            self.n_bloques += 1
            self.grupos.append(_Grupo(mejor[2], self.n_bloques, mejor[3], "entrada", mejor[1]))

    # ---- clips

    def _zona(self, p: dict | None) -> str:
        if p is None:
            return "m"
        if p["tipo"] == "drop" and (p.get("melodia_db") or -99) < self.mel_drop - 10:
            return "m"          # drop sin melodía principal: la voz no tiene que apartarla
        return ZONA.get(p["tipo"], "m")

    def _clips(self):
        clips, suma, peso, media_s, media_w = [], 0.0, 0.0, 0.0, 0.0
        for g in sorted(self.grupos, key=lambda g: self.x(g.frases[0]["a"], g.k)):
            g.frases.sort(key=lambda f: f["a"])
            # un clip por parte del nivel: cada frase va a la parte donde cae su golpe
            trozos: list[tuple[dict | None, list[dict]]] = []
            for f in g.frases:
                p = self.parte_de(self.x(f["a"], g.k) + 0.9)
                if trozos and trozos[-1][0] is p:
                    trozos[-1][1].append(f)
                else:
                    trozos.append((p, [f]))
            for n, (p, frs) in enumerate(trozos):
                zona = self._zona(p)
                db, eco = 0.0, 0.0
                if g.papel == "entrada":
                    zona, eco = "m", ECO_BLOQUE
                elif g.papel == "final":
                    zona, db, eco = "d", DB_FINAL, ECO_FINAL
                elif n == len(trozos) - 1:
                    eco = ECO_BLOQUE
                nt = self.nota(frs, g.k)
                c = {"a": frs[0]["a"], "b": frs[-1]["b"], "k": g.k, "zona": zona, "db": db, "eco": eco,
                     "texto": " ".join(f["texto"] for f in frs), "seccion": self.de_frase.get(frs[0]["id"], -1),
                     "parte": p["tipo"] if p else "media", "puntos": round(nt if nt is not None else 0.0, 2),
                     "bloque": g.bloque, "papel": g.papel}
                clips.append(c)
                dur = self.x(frs[-1]["b"], g.k) - self.x(frs[0]["a"], g.k)
                if nt is not None:
                    suma += nt * dur
                    media_s += (armonia.puntuar_tramo(self.mel, c["a"], c["b"], lambda t, k=g.k: self.x(t, k),
                                                      self.acordes, self.s) or 0.0) * dur
                    media_w += dur
                peso += dur
        self._margenes(clips)
        for i, c in enumerate(clips):
            c["id"] = i
        self.media = media_s / media_w if media_w else 0.0
        return clips, suma / max(1.0, self.c_fin - self.c_ini)

    def _margenes(self, clips):
        """Un poco de aire antes y después de cada clip (la respiración y la cola de la
        voz) sin coger la frase de al lado; los clips seguidos del mismo bloque se tocan."""
        todas = sorted(self.frases_l, key=lambda f: f["a"])
        inicios = [f["a"] for f in todas]

        def vecinas(a, b):
            antes = max((f["b"] for f in todas if f["b"] <= a + 1e-3), default=a - 1.0)
            despues = min((x for x in inicios if x >= b - 1e-3), default=b + 1.0)
            return antes, despues

        t, rms = np.asarray(self.mel["t"]), np.asarray(self.mel["rms"])

        def arranque(a, antes):
            """Donde empieza de verdad a sonar la voz (la palabra alineada empieza tarde
            muchas veces): se retrocede mientras hay voz, hasta 0,6 s."""
            j = int(np.searchsorted(t, a))
            pico = float(rms[j:int(np.searchsorted(t, a + 0.3))].max(initial=0.0))
            umbral = max(0.01, 0.25 * pico)     # por encima del ruido que deja la separación
            while j > 0 and rms[j - 1] > umbral and a - t[j - 1] < 0.6 and t[j - 1] > antes + 0.05:
                j -= 1
            ini = (t[j] if j < len(t) else a) - 0.04
            return min(ini, a - min(0.25, max(0.0, a - antes) / 2))

        orig = [(c["a"], c["b"]) for c in clips]
        for c, (a, b) in zip(clips, orig):
            antes, despues = vecinas(a, b)
            c["a"] = round(max(antes + 0.02, arranque(a, antes)), 3)
            c["b"] = round(b + min(0.45, max(0.0, despues - b) / 2), 3)
        for n in range(len(clips) - 1):
            c, sig = clips[n], clips[n + 1]
            (a0, b0), (a1, _) = orig[n], orig[n + 1]
            if sig["bloque"] == c["bloque"] and abs(vecinas(a0, b0)[1] - a1) < 1e-3:
                c["b"] = sig["a"] = round((b0 + a1) / 2, 3)     # la voz sigue sin corte


def _ultima_palabra(f: dict) -> float:
    """Duración de la última palabra de la frase (si la frase trae sus palabras)."""
    pal = f.get("palabras")
    if pal:
        return max(0.0, float(pal[-1][1]) - float(pal[-1][0]))
    return 0.0
