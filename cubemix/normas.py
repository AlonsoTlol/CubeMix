"""Avisos según las normas de Song File Hub para enviar mashups (solo Geometry Dash).

Son avisos, nunca bloquean nada: CubeMix no puede saber si una frase es una broma, si
una canción está hecha con IA o si es demasiado desconocida; eso lo decide quien la sube.
Solo biblioteca estándar.
"""
from __future__ import annotations

import re
import unicodedata


def _normal(s: str) -> str:
    """Minúsculas, sin tildes (la ñ se queda: no es lo mismo) y sin signos."""
    s = str(s).lower().replace("ñ", "\0").replace("’", "'")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).replace("\0", "ñ")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ ]+", " ", s.replace("'", ""))).strip()


# --------------------------------------------------------------------------- canciones que no aceptan

# (título, artista, ¿el título solo ya basta?). «Misery» o «Como se dice» son títulos de
# más canciones: solo se da por segura si sale el artista.
PROHIBIDAS = [
    ("It's Me Verity", "Horror Skunx", True),
    ("Muga Million", "Kingsammelot", True),
    ("Jazzy Juice", "Kingsammelot", True),
    ("Misery", "Pupsies", False),
    ("Como Se Dice", "ChainsFR", False),
]

BRAINROT = re.compile(
    r"\b(brainrot|tralalero|tung tung|sahur|bombardiro|bombombini|patapim|ballerina cappuccina|cappuccino assassino"
    r"|lirili larila|chimpanzini|trippi troppi|frigo camelo|la vaca saturno)\b")
HECHA_CON_IA = re.compile(r"\b(suno|udio)( ai)?\b|\bai generated\b|\b(hecha|generada) (con|por) (ia|ai)\b|\bai song\b")
VERSION = re.compile(r"\b(remix|remastered|remaster|remake|extended|edit|mix|vip|version|cover|bootleg|flip|sped up|slowed|"
                     r"nightcore|full|official|audio|video|lyrics?|letra)\b")


def _nucleo(titulo: str) -> str:
    """El título sin lo que va entre paréntesis ni palabras como «remix» o «official video»."""
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(titulo)).split(" - ")[-1]
    return re.sub(r"\s+", " ", VERSION.sub(" ", _normal(t))).strip()


def canciones(titulo_gd: str = "", titulo_letra: str = "") -> list[dict]:
    """Motivos por los que Song File Hub no aceptaría estas canciones: [{id, nombre}]."""
    sale = []
    for titulo in (titulo_gd, titulo_letra):
        n = _normal(titulo)
        if not n:
            continue
        for cancion, artista, basta in PROHIBIDAS:
            if not re.search(r"\b" + re.escape(_normal(cancion)) + r"\b", n):
                continue
            nombre = f"{cancion} ({artista})"
            if basta or _normal(artista) in n:
                sale.append({"id": "prohibida", "nombre": nombre})
            elif " - " not in str(titulo) and _nucleo(titulo) == _normal(cancion):
                sale.append({"id": "quiza", "nombre": nombre})          # sin artista: podría ser esa
        if BRAINROT.search(n):
            sale.append({"id": "brainrot", "nombre": str(titulo)})
        if HECHA_CON_IA.search(n):
            sale.append({"id": "ia", "nombre": str(titulo)})
    a, b = _nucleo(titulo_gd), _nucleo(titulo_letra)
    if len(a) >= 3 and a == b:
        sale.append({"id": "misma", "nombre": str(titulo_letra).split(" - ")[-1]})
    return sale


# --------------------------------------------------------------------------- letra (apta para mayores de 16)

# Las palabrotas sueltas no se marcan: la norma habla de contenido sexual claro, violencia
# extrema y odio. En inglés y en español, sobre el texto ya normalizado.
_A = r"(you|him|her|them|myself|yourself|himself|herself|everyone|everybody|people)"
FUERTE = {
    "sexual": re.compile(
        r"\b(porn\w*|blowjobs?|handjobs?|dicks?|cocks?|puss(y|ies)|cum|cumming|orgasm\w*|horny|deepthroat|tits|titties|"
        r"fuck(ing)? (you|me|her|him) (hard|good|all night|tonight|slow|raw)|(suck|lick) (my|your|his|that|it)|"
        r"foll(ar|arte|arme|arla|arlo|amos|ando)|polla|tetas|mamadas?|mama(r|me)la|verga|bellac\w*|"
        r"ching(ar|arte|arme|amos|ando)|orgasmos?|semen|cachond[oa]s?)\b"),
    "violencia": re.compile(
        rf"\b((kill|murder|stab|stabb|shoot|shot|strangl|strangle|behead)(ed|ing)? {_A}|suicid\w*|massacre|bloodbath|"
        r"rape[ds]?|raping|rapists?|slit (my|your|his|her) (throat|wrists?)|"
        r"(te|lo|la|los|las|os) (mato|matare|apuñalo)|(te|lo|la|los|las|os) (voy|vamos) a matar|mat(arte|arlos?|arlas?|arme|arnos)|asesin(ar|arte|arlo|arla)|masacre|degoll\w*|"
        r"viol(ar|arte|arla|arlo|acion|aciones|ador|adores)|(un|pegarte|meterte) tiro en la cabeza)\b"),
    "odio": re.compile(
        r"\b(nigg(a|as|er|ers|az)|fag|fags|faggots?|kikes?|trann(y|ies)|nazis?|hitler|heil|white power|"
        r"maricon(es)?|sudacas?|(puto|puta|putos|putas) (negr|mor|gitan|jud)\w*|(negr|mor|gitan|jud)\w* de mierda)\b"),
}


def letra(palabras: list) -> list[dict]:
    """Trozos dudosos de la letra: [{a, b, tipo, texto}], con los segundos de la canción de la voz.

    ``palabras``: [[ini, fin, texto], ...] en orden, también a través de varias frases."""
    texto, dueño = "", []
    for i, (_, _, w) in enumerate(palabras):
        for trozo in _normal(w).split():
            if texto:
                texto += " "
                dueño.append(i)
            texto += trozo
            dueño += [i] * len(trozo)
    sale = []
    for tipo, rx in FUERTE.items():
        for m in rx.finditer(texto):
            i, j = dueño[m.start()], dueño[m.end() - 1]
            if palabras[j][1] - palabras[i][0] > 8:                       # palabras de frases que no van juntas
                continue
            sale.append({"a": palabras[i][0], "b": palabras[j][1], "tipo": tipo,
                         "texto": " ".join(str(p[2]) for p in palabras[i:j + 1])})
    return sorted(sale, key=lambda x: x["a"])


def letra_de_analisis(analisis: dict | None) -> list[dict]:
    frases = ((analisis or {}).get("voz") or {}).get("frases") or []
    return letra([p for f in frases for p in f.get("palabras", [])])
