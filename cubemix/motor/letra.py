"""Transcribir la letra y saber cuándo empieza cada palabra.

1. **Transcripción**: faster-whisper ``large-v3`` (licencia MIT) sobre la voz
   separada, sin VAD y sin condicionar con el texto anterior (en canciones se
   inventa menos), ``beam_size=8``. Sin gráfica NVIDIA: ``medium`` en int8.
2. **Alineado forzado** palabra a palabra: modelos wav2vec2 XLSR-53 afinados por
   idioma de jonatasgrosman (Apache-2.0) y un alineador CTC (Viterbi) escrito
   aquí. No usamos MMS_FA de torchaudio porque sus pesos son CC-BY-NC (no libres).
   Si el idioma no tiene modelo, se usan los tiempos por palabra de Whisper.
"""

from __future__ import annotations

import difflib
import os
import re
import unicodedata
from pathlib import Path

import numpy as np

from .. import rutas

SR16 = 16000

ALINEADORES = {
    "en": "jonatasgrosman/wav2vec2-large-xlsr-53-english",
    "es": "jonatasgrosman/wav2vec2-large-xlsr-53-spanish",
    "pt": "jonatasgrosman/wav2vec2-large-xlsr-53-portuguese",
    "fr": "jonatasgrosman/wav2vec2-large-xlsr-53-french",
    "de": "jonatasgrosman/wav2vec2-large-xlsr-53-german",
    "it": "jonatasgrosman/wav2vec2-large-xlsr-53-italian",
}

# palabras que casi nunca llevan el golpe (para contar "sílabas fuertes")
DEBILES = set("""
a an the and or but of to in on at by for with from as is am are was were be been i you he she it we they me my
your his her its our their this that these those so if then than just not no do does did i'm i've i'll you're it's
don't can't oh yeah uh la el los las un una unos unas y o pero de del al en con por para que se me te le lo nos
mi tu su es son fue ser estar no si ya muy mas más como cuando donde ay eh
""".split())


def _dll_cuda():
    """faster-whisper (CTranslate2) usa las DLL de CUDA que trae torch."""
    try:
        import torch

        lib = os.path.join(os.path.dirname(torch.__file__), "lib")
        if os.name == "nt" and os.path.isdir(lib):
            os.add_dll_directory(lib)
            os.environ["PATH"] = lib + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


def transcribir(voz16k: np.ndarray, idioma: str | None = None, progreso=None) -> dict:
    """Devuelve ``{"idioma": "en", "segmentos": [{a, b, texto, palabras: [(a, b, palabra, prob)]}]}``."""
    import torch

    _dll_cuda()
    from faster_whisper import WhisperModel

    cuda = torch.cuda.is_available()
    modelo = WhisperModel("large-v3" if cuda else "medium", device="cuda" if cuda else "cpu",
                          compute_type="float16" if cuda else "int8",
                          download_root=None)
    segs, info = modelo.transcribe(voz16k, language=idioma, word_timestamps=True, vad_filter=False,
                                   condition_on_previous_text=False, beam_size=8)
    out = []
    dur = len(voz16k) / SR16
    for s in segs:
        texto = s.text.strip()
        if not texto:
            continue
        out.append({"a": float(s.start), "b": float(s.end), "texto": texto,
                    "palabras": [(float(w.start), float(w.end), w.word.strip(), round(float(w.probability), 2)) for w in (s.words or [])]})
        if progreso:
            progreso(min(0.99, s.end / dur))
    del modelo
    return {"idioma": info.language, "segmentos": out}


# --------------------------------------------------------------------------- alineado

def _quitar_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def _tokens_palabra(palabra: str, vocab: dict[str, int]) -> list[int]:
    out = []
    for ch in palabra.lower():
        if ch in vocab:
            out.append(vocab[ch])
        else:
            b = _quitar_tildes(ch)
            if b and b in vocab:
                out.append(vocab[b])
    return out


def viterbi_ctc(logp: np.ndarray, tokens: list[int], blanco: int) -> list[tuple[int, int]] | None:
    """Alineado forzado CTC: el camino más probable que dice exactamente ``tokens``.

    ``logp``: (tramas, clases) en log-probabilidad. Devuelve (trama_inicio, trama_fin)
    de cada token, o None si no cabe.
    """
    T = logp.shape[0]
    L = len(tokens)
    if L == 0 or T < L:
        return None
    ext = np.full(2 * L + 1, blanco, dtype=np.int64)
    ext[1::2] = tokens
    S = len(ext)
    salto_ok = np.zeros(S, bool)
    salto_ok[2:] = (ext[2:] != blanco) & (ext[2:] != ext[:-2])
    NEG = -1e30
    dp = np.full(S, NEG)
    dp[0] = logp[0, blanco]
    dp[1] = logp[0, ext[1]]
    atras = np.zeros((T, S), np.int8)
    for t in range(1, T):
        a = dp
        b = np.concatenate([[NEG], dp[:-1]])
        c = np.where(salto_ok, np.concatenate([[NEG, NEG], dp[:-2]]), NEG)
        m = np.stack([a, b, c])
        k = m.argmax(0)
        dp = m[k, np.arange(S)] + logp[t, ext]
        atras[t] = k
    s = S - 1 if dp[S - 1] >= dp[S - 2] else S - 2
    estados = np.empty(T, np.int64)
    for t in range(T - 1, -1, -1):
        estados[t] = s
        s -= int(atras[t, s])
    out = []
    for j in range(L):
        fr = np.where(estados == 2 * j + 1)[0]
        if len(fr) == 0:
            return None
        out.append((int(fr[0]), int(fr[-1])))
    return out


class Alineador:
    def __init__(self, idioma: str):
        import torch
        from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor

        repo = ALINEADORES[idioma]
        self.proc = Wav2Vec2Processor.from_pretrained(repo)
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.modelo = Wav2Vec2ForCTC.from_pretrained(repo).to(self.dev).eval()
        self.vocab = self.proc.tokenizer.get_vocab()
        self.blanco = self.proc.tokenizer.pad_token_id

    def emisiones(self, x16: np.ndarray) -> np.ndarray:
        import torch

        ent = self.proc(x16, sampling_rate=SR16, return_tensors="pt").input_values.to(self.dev)
        with torch.inference_mode():
            lg = self.modelo(ent).logits[0].float()
        return torch.log_softmax(lg, -1).cpu().numpy()

    def alinear(self, x16: np.ndarray, a: float, b: float, palabras: list[str]) -> list[tuple[float, float, str, float]] | None:
        """Alinea ``palabras`` dentro de ``x16[a:b]`` (segundos). Devuelve (ini, fin, palabra, confianza)."""
        trozo = x16[int(max(0, a) * SR16):int(b * SR16)]
        if len(trozo) < SR16 * 0.2:
            return None
        lp = self.emisiones(trozo)
        paso = len(trozo) / SR16 / lp.shape[0]
        toks, de_quien = [], []
        for i, w in enumerate(palabras):
            t = _tokens_palabra(w, self.vocab)
            toks += t
            de_quien += [i] * len(t)
        r = viterbi_ctc(lp, toks, self.blanco)
        if r is None:
            return None
        out = []
        for i, w in enumerate(palabras):
            js = [j for j, q in enumerate(de_quien) if q == i]
            if not js:
                continue
            f0, f1 = r[js[0]][0], r[js[-1]][1]
            conf = float(np.mean([lp[r[j][0]:r[j][1] + 1, toks[j]].max() for j in js]))
            out.append((a + f0 * paso, a + (f1 + 1) * paso, w, round(float(np.exp(conf)), 3)))
        return out


def palabras_de(texto: str) -> list[str]:
    return [w for w in (re.sub(r"[^\w']", "", x, flags=re.UNICODE).lower() for x in texto.split()) if w]


def alinear(voz16k: np.ndarray, trans: dict, progreso=None) -> list[dict]:
    """Tiempo de cada palabra. Devuelve ``[{a, b, w, conf, seg}]``."""
    idioma = trans["idioma"]
    al = None
    if idioma in ALINEADORES:
        try:
            al = Alineador(idioma)
        except Exception:
            al = None
    out = []
    segs = trans["segmentos"]
    for k, s in enumerate(segs):
        ws = palabras_de(s["texto"])
        r = al.alinear(voz16k, s["a"] - 0.4, s["b"] + 0.3, ws) if (al and ws) else None
        if r is None:   # sin alineador: tiempos de Whisper
            r = [(p[0], p[1], palabras_de(p[2])[0] if palabras_de(p[2]) else p[2], p[3]) for p in s["palabras"]]
        out += [{"a": round(x[0], 3), "b": round(x[1], 3), "w": x[2], "conf": x[3], "seg": k} for x in r]
        if progreso:
            progreso((k + 1) / len(segs))
    if al is not None:
        del al
    return out


def fuertes(palabras: list[dict], voz16k: np.ndarray | None = None) -> list[float]:
    """Inicio de las sílabas fuertes: palabras con contenido que suenan más fuerte
    que sus vecinas (6 a cada lado). Da lo mismo que elegirlas a mano."""
    cont = [i for i, p in enumerate(palabras) if p["w"] not in DEBILES and len(p["w"]) >= 2]
    if voz16k is None:
        return [palabras[i]["a"] for i in cont]
    import librosa

    rms = librosa.feature.rms(y=voz16k, hop_length=160)[0]

    def fuerza(p):
        a, b = int(p["a"] * 100), int(min(p["b"], p["a"] + 0.25) * 100)
        return float(rms[a:b + 1].max()) if b >= a and a < len(rms) else 0.0

    E = np.array([fuerza(p) for p in palabras])
    return [palabras[i]["a"] for i in cont if E[i] >= np.percentile(E[max(0, i - 6):i + 7], 60)]


# --------------------------------------------------------------------------- frases y secciones

def frases(palabras: list[dict], pausa: float = 0.6, max_dur: float = 9.0) -> list[dict]:
    """Agrupa palabras en frases: corta en pausas largas o cuando la frase se alarga."""
    out, act = [], []
    for p in palabras:
        if act and (p["a"] - act[-1]["b"] > pausa or p["b"] - act[0]["a"] > max_dur):
            out.append(act)
            act = []
        act.append(p)
    if act:
        out.append(act)
    return [{"id": i, "a": f[0]["a"], "b": f[-1]["b"], "texto": " ".join(p["w"] for p in f),
             "palabras": [(p["a"], p["b"], p["w"]) for p in f]} for i, f in enumerate(out)]


def secciones(fr: list[dict], rejilla, energia_inst=None, volumen_voz=None, fuertes=None, titulo: str = "") -> list[dict]:
    """Une frases seguidas en secciones (estrofa, pre-estribillo, estribillo) y busca su golpe.

    * Corte de sección: un hueco de más de un compás entre frases o cuando la
      sección pasa de 8 compases. Un trozo muy corto («I said») que va justo
      antes de otro es su anacrusa y se une a él.
    * **Golpe**: el compás donde empieza la sección en la canción original. Una
      frase puede empezar antes con una anacrusa («I said ooh»: el «ooh» cae en el
      golpe), así que se elige entre los dos inicios de compás que rodean la
      primera palabra el que tenga más cambio en la instrumental y una sílaba
      fuerte cerca.
    * **Estribillo**: letra que se repite y lleva el título de la canción (o, si el
      título no sale, la que se canta más fuerte), más lo que se repite justo
      detrás (su continuación). Lo demás que se repite es el **pre**-estribillo.
    """
    if not fr:
        return []
    grupos, act = [], [fr[0]]
    for f in fr[1:]:
        hueco = f["a"] - act[-1]["b"]
        largo = rejilla.compas_de(f["b"]) - rejilla.compas_de(act[0]["a"])
        if hueco > rejilla.compas or largo > 8.6:
            grupos.append(act)
            act = [f]
        else:
            act.append(f)
    grupos.append(act)
    # anacrusas sueltas: se pegan a lo que viene detrás
    unidos = []
    for i, g in enumerate(grupos):
        corto = (rejilla.compas_de(g[-1]["b"]) - rejilla.compas_de(g[0]["a"]) < 0.9
                 or sum(len(f["texto"].split()) for f in g) <= 2)
        if corto and i + 1 < len(grupos) and rejilla.compas_de(grupos[i + 1][0]["a"]) - rejilla.compas_de(g[-1]["b"]) < 2.5:
            grupos[i + 1] = g + grupos[i + 1]
        else:
            unidos.append(g)
    grupos = unidos

    fuertes_c = np.array([rejilla.compas_de(t) for t in (fuertes or [])])

    def golpe(t):
        pos = float(rejilla.compas_de(t))
        fl = int(np.floor(pos))
        if pos - fl < 0.1:
            return fl
        mejor, punt = fl, -1e9
        for c in (fl, fl + 1):
            p = 0.0
            if energia_inst is not None:
                p += abs(energia_inst(c) - energia_inst(c - 1)) / 3.0
            if len(fuertes_c) and np.any((fuertes_c > c - 0.15) & (fuertes_c < c + 0.3)):
                p += 1.0
            if c == fl:
                p += 0.05
            if p > punt:
                mejor, punt = c, p
        return mejor

    textos = [" ".join(f["texto"] for f in g) for g in grupos]
    out = []
    for i, g in enumerate(grupos):
        rep = 0.0
        for j, t in enumerate(textos):
            if j != i:
                rep = max(rep, difflib.SequenceMatcher(None, textos[i], t).ratio())
        c0 = golpe(g[0]["a"])
        c1 = int(np.ceil(rejilla.compas_de(g[-1]["b"])))
        e = float(np.mean([energia_inst(c) for c in range(c0, max(c0 + 1, c1))])) if energia_inst is not None else 0.0
        out.append({"id": i, "a": g[0]["a"], "b": g[-1]["b"], "golpe": c0, "compases": max(1, c1 - c0),
                    "frases": [f["id"] for f in g], "texto": textos[i], "repeticion": round(rep, 2),
                    "energia": round(e, 1),
                    "intensidad": round(float(volumen_voz(g[0]["a"], g[-1]["b"])), 2) if volumen_voz else 0.5})
    raices = {w[:5] for w in palabras_de(titulo.split(" - ")[-1]) if len(w) >= 4}
    repetidas = [s for s in out if s["repeticion"] >= 0.6]
    con_titulo = {s["id"] for s in repetidas if raices and any(w[:5] in raices for w in palabras_de(s["texto"]))}
    if not con_titulo and repetidas:
        corte = np.median([s["intensidad"] for s in repetidas])
        con_titulo = {s["id"] for s in repetidas if s["intensidad"] > corte}
    for i, s in enumerate(out):
        s["con_titulo"] = s["id"] in con_titulo    # aquí empieza un bloque de estribillo
        if s["repeticion"] < 0.6:
            s["tipo"] = "estrofa"
        elif s["id"] in con_titulo:
            s["tipo"] = "estribillo"
        elif i > 0 and out[i - 1].get("tipo") == "estribillo" and rejilla.compas_de(s["a"]) - rejilla.compas_de(out[i - 1]["b"]) < 2.5:
            s["tipo"] = "estribillo"     # continuación del estribillo (Whisper a veces deja un hueco)
        else:
            s["tipo"] = "pre"
    # La segunda mitad de un estribillo se parece a la de otro estribillo: también lo es,
    # aunque el hueco con la primera mitad sea grande ("I said ooh I'm drowning...").
    estribillos = [s["texto"] for s in out if s["tipo"] == "estribillo"]
    for s in out:
        if s["tipo"] == "pre" and any(difflib.SequenceMatcher(None, s["texto"], e).ratio() >= 0.6 for e in estribillos):
            s["tipo"] = "estribillo"
    return out
