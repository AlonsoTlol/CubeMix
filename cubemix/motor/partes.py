"""Partes de la canción de GD: intro, drops, partes suaves y partes medias.

Se mide por compás el volumen de cada pista separada (batería, bajo, otros) y se
buscan los cambios fuertes (novedad), que en las canciones de GD caen casi
siempre cada 4, 8 o 16 compases. Cada parte se clasifica por su energía:

* **drop**: batería y bajo fuertes, lo más alto de la canción.
* **suave**: casi sin batería o muy baja (descansos, intros).
* **media**: el resto.
"""

from __future__ import annotations

import numpy as np

SR = 22050

TIPOS = ("intro", "suave", "media", "drop", "final")
SALTO_MELODIA = 10.0     # dB entre los 2 compases de antes y los 2 de después
MESETA = 0.9             # novedad del compás siguiente, relativa, para mover el corte a él


def db_por_compas(x: np.ndarray, rejilla, c0: int, c1: int, sr: int = SR) -> np.ndarray:
    out = []
    for c in range(c0, c1):
        a, b = int(rejilla.tiempo(c) * sr), int(rejilla.tiempo(c + 1) * sr)
        seg = x[max(0, a):max(0, b)]
        out.append(20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-6) if len(seg) else -120.0)
    return np.array(out)


def detectar(bateria, bajo, otros, rejilla, c0: int, c1: int, sr: int = SR, melodia=None) -> list[dict]:
    """Divide los compases ``c0``..``c1`` en partes. Devuelve ``[{ini, fin, tipo, energia}]``
    (``fin`` excluido, en compases de la rejilla).

    ``melodia``: la pista "vocals" que saca Demucs de la canción de GD. Casi nunca
    es voz: es la melodía principal (lead). Sirve para ver dónde entra y sale.
    """
    pistas = [bateria, bajo, otros] + ([melodia] if melodia is not None else [])
    X = np.stack([db_por_compas(x, rejilla, c0, c1, sr) for x in pistas], 1)
    n = len(X)
    if n == 0:
        return []
    D = X[:, 0]
    total = 10 * np.log10(np.sum(10 ** (X / 10), axis=1))
    F = (X - X.mean(0)) / (X.std(0) + 1e-6)

    # novedad: diferencia entre los 2-4 compases de después y los de antes
    nov = np.zeros(n)
    for i in range(1, n):
        a, b = F[max(0, i - 4):i].mean(0), F[i:min(n, i + 4)].mean(0)
        a2, b2 = F[max(0, i - 2):i].mean(0), F[i:min(n, i + 2)].mean(0)
        nov[i] = 0.5 * np.abs(a - b).sum() + 0.5 * np.abs(a2 - b2).sum()
    umbral = max(1.0, float(np.percentile(nov[1:], 80))) if n > 2 else 1.0
    picos = [i for i in range(1, n) if nov[i] >= umbral and nov[i] == nov[max(1, i - 2):i + 3].max()]
    # La melodía principal que entra o sale de golpe (10 dB o más) siempre es un cambio de
    # parte, aunque su novedad quede justo por debajo del umbral (con las cuatro pistas
    # normalizadas pesa poco): sin esto, el mismo corte salía o no según el redondeo.
    if X.shape[1] > 3:
        m = X[:, 3]
        salto = np.array([abs(m[max(0, i - 2):i].mean() - m[i:i + 2].mean()) if i else 0.0 for i in range(n)])
        picos += [i for i in range(1, n) if salto[i] >= SALTO_MELODIA and salto[i] == salto[max(1, i - 2):i + 3].max()
                  and i not in picos]
    cortes = [0]
    for i in sorted(picos, key=lambda i: -nov[i]):
        if all(abs(i - c) >= 4 for c in cortes) and n - i >= 2:
            cortes.append(i)
    # Si el compás de después cambia casi lo mismo, el cambio dura dos compases: el corte va
    # al segundo, donde ya ha acabado (157-158 en Maths daba 156 o 160 según el redondeo).
    cortes = [c + 1 if 0 < c < n - 2 and nov[c + 1] >= MESETA * nov[c] else c for c in cortes]
    cortes = sorted(set(cortes)) + [n]

    d_mediana = float(np.median(D))
    partes = []
    for a, b in zip(cortes[:-1], cortes[1:]):
        partes.append({"ini": c0 + a, "fin": c0 + b, "energia": round(float(total[a:b].mean()), 1),
                       "bateria_db": round(float(D[a:b].mean()), 1),
                       "melodia_db": round(float(X[a:b, 3].mean()), 1) if X.shape[1] > 3 else None})
    fuertes = [p for p in partes if p["bateria_db"] >= d_mediana - 4]
    maximo = max((p["energia"] for p in fuertes), default=0)
    mel_max = max((p["melodia_db"] or -99 for p in fuertes), default=-99)
    for p in partes:
        if p not in fuertes:
            p["tipo"] = "suave"
        elif p["energia"] >= maximo - 1.5 or (p["melodia_db"] is not None and p["melodia_db"] >= mel_max - 6):
            p["tipo"] = "drop"
        else:
            p["tipo"] = "media"
    if partes and partes[0]["tipo"] != "drop" and partes[0]["ini"] == c0 and partes[0]["fin"] - partes[0]["ini"] <= 8:
        partes[0]["tipo"] = "intro"
    return ajustar_a_frases(partes)


def ajustar_a_frases(partes: list[dict]) -> list[dict]:
    """Lleva cada corte entre partes al múltiplo de 4 compases más cercano, contado
    desde el primer drop (las canciones van por frases de 4 y 8 compases).

    La novedad suele notarse un compás antes o después del cambio de verdad (158
    en vez de 160): sin este ajuste el estribillo caería fuera de la frase. En
    empate se va hacia delante. Se puede llamar varias veces: no cambia nada si
    ya está ajustado.
    """
    if len(partes) < 2:
        return [dict(p) for p in partes]
    ps = [dict(p) for p in partes]
    ancla = next((p["ini"] for p in ps if p.get("tipo") == "drop"), ps[0]["ini"])
    for i in range(len(ps) - 1):
        c = ps[i]["fin"]
        if c == ancla:
            continue
        nuevo = ancla + 4 * int(np.floor((c - ancla) / 4 + 0.5))
        nuevo = min(max(nuevo, ps[i]["ini"] + 1), ps[i + 1]["fin"] - 1)
        ps[i]["fin"] = ps[i + 1]["ini"] = int(nuevo)
    # las partes que se han quedado en menos de 2 compases se juntan con la de al lado
    out = []
    for p in ps:
        if out and p["fin"] - p["ini"] < 2:
            out[-1]["fin"] = p["fin"]
        elif out and out[-1]["fin"] - out[-1]["ini"] < 2:
            p["ini"] = out[-1]["ini"]
            out[-1] = p
        else:
            out.append(p)
    return out
