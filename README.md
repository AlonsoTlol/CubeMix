<p align="center"><img src="docs/logo.png" alt="CubeMix" width="180"></p>

<p align="center"><b>English</b> · <a href="#español">Español</a></p>

# CubeMix

**Put the vocals of one song on the music of another. Free, open source, with AI that runs on your PC.**

You pick a base song (the music) and a song with vocals. CubeMix takes the vocals out with AI,
measures both songs (tempo, beat, bar, key, chords, parts), finds where each lyric phrase fits,
lets you move the phrases on a timeline and hear it instantly, and exports an MP3 that
lines up with the base song to the millisecond.

Party mashups, music for edits and videos, covers and remixes… and **Geometry Dash NONGs**:
type the level's Newgrounds ID and the MP3 is ready to replace the level's song.

<p align="center"><img src="docs/inicio.png" alt="CubeMix" width="800"></p>
<p align="center"><img src="docs/editor.png" alt="CubeMix timeline" width="800"></p>

- **Base song**: your own audio file, or a Geometry Dash level's song by its Newgrounds ID (downloaded the same way the game does)
- **Vocal song**: your own audio file (CubeMix does not download from YouTube)
- **Optional section**: put vocals only on part of the base; outside it the song stays identical
- **Vocals with AI**: BS-Roformer (or Demucs htdemucs_ft)
- **Lyrics**: Whisper large-v3 transcription and word alignment with a freely licensed aligner
- **Automatic placement**: verses on the soft parts, the chorus on the drop, scored with chords and beat
- **Things to keep in mind**: only the chorus, vocals in the drops (normal, a little, none), start with the chorus,
  vocal volume, remove lines that say certain words, keep the base song's key; plus notes for yourself
- **Timeline**: drag phrases bar by bar, change the key, listen right away
- **Checks at the end**: sync against the base song every 10 s, strong syllables on the beat,
  lyrics still understandable (Whisper on the final mix), loudness per part and the structure
  (chorus on the hit, lyrics in order and not cut, no clashes with the chords, a proper ending)
- **Song File Hub** (Geometry Dash): tells you if someone already uploaded the same mashup, and warns you about
  songs they don't accept and lyrics that may not be PG-16 (it only warns, it never blocks anything)
- **Background music**: the home screen plays your finished mashups (you can pause it or skip)
- English and Spanish

<p align="center"><img src="docs/resultado.png" alt="CubeMix report" width="800"></p>

### The rules it follows

They come from making mashups by hand and from the [Song File Hub](https://songfilehub.com) guidelines:

- The **voice never changes pitch**. If the keys don't match, the base song changes key,
  and then the **whole** song from start to end, never just one part.
- The **base song's tempo rules**: the voice is time-stretched to fit it (ffmpeg atempo, the most natural for small changes).
- Changing the song's key shifts it a little in time (up to 76 ms): CubeMix measures that every 2 s and
  corrects it, and applies a soft limiter to the whole song.
- The chorus comes in like in the original song, relative to the hit of the part
  (Blinding Lights: the "ooh" lands on the drop).
- Drops are not filled with vocals, and the music is not pushed down too much.
- Long blocks with one shift: what comes before and after the chorus in the song keeps the same
  shift, so the pre-chorus runs straight into the hit. Lyrics always go forward in the song.
- It starts with a short line if the section begins in silence, and ends with a closing line
  with a long echo that fades out before the end.

## Download

Download the zip for your system from [Releases](https://github.com/AlonsoTlol/CubeMix/releases) and extract it anywhere:

| System | Zip | Open |
|---|---|---|
| Windows 10 or 11 (64-bit) | `CubeMix-x.y.z-windows.zip` | **CubeMix.exe** (if Windows says "Windows protected your PC": More info > Run anyway, because it isn't signed) |
| Linux (64-bit, Ubuntu 22.04 or newer, or similar) | `CubeMix-x.y.z-linux.zip` | **CubeMix.sh** (it opens in your browser; `./CubeMix.sh --menu` adds it to your apps menu) |
| Mac with Apple silicon (M1 or newer), macOS 14 or newer — **beta** | `CubeMix-x.y.z-mac.zip` | **CubeMix.command** (the first time: right-click > Open > Open, because it isn't signed by Apple; on macOS 15: System Settings > Privacy & Security > Open Anyway) |

The first time, press **Prepare**: it downloads the AI engine and models into the `datos` folder
(about 10 GB with an NVIDIA graphics card, about 6 GB without). Only once.

**Needs:** about 15 GB of free space and an internet connection the first time.
An NVIDIA graphics card (6 GB or more, on Windows or Linux) is recommended: a mashup takes about 2 minutes.
Without one (and on a Mac) it works on the processor, but much slower.

**Updates:** when a new version comes out, CubeMix shows a green **Version x.y.z!** button at the top.
It downloads the new zip, swaps the program files and reopens by itself; your mashups, the engine and the
models (everything in `datos`) are never touched. To know about it, CubeMix only asks GitHub which version is
the latest (no data about you is sent). Set the environment variable `CUBEMIX_SIN_ACTUALIZACIONES=1` to turn it off.

## How to use it

1. **New mashup**: choose the base song (or, for Geometry Dash, type the level's Newgrounds ID),
   then the song with vocals and its title. If you only want vocals on part of the base, set that section.
2. **Analyze**: the first time for each song it takes a few minutes.
3. **Timeline**: CubeMix proposes a placement. Green phrases fit the chords, red ones clash.
   Drag them, change their zone, volume or echo, try another key, press play.
4. **Build MP3**: you get the MP3 and a report with the checks.
5. Use it wherever you want. For Geometry Dash, set it as the level's NONG (for example with a NONG mod
   for Geode) and, if you want, upload it to Song File Hub following their rules.

## Running from source

```
py -3.12 -m venv venv
venv\Scripts\python -m pip install -r requisitos\interfaz.txt
venv\Scripts\python -m pip install -r requisitos\torch-cuda.txt --extra-index-url https://download.pytorch.org/whl/cu128
venv\Scripts\python -m pip install -r requisitos\motor-fijado.txt imageio-ffmpeg
venv\Scripts\python -m cubemix
```

(Without NVIDIA use `torch-cpu.txt` and `https://download.pytorch.org/whl/cpu`; on a Mac, `torch-mac.txt`
from PyPI. Outside Windows, install `audio-separator` with `--no-deps` and leave out `diffq-fixed`: see
`cubemix/preparar.py`.)
`python -m cubemix --navegador` only starts the local server, to open it in a browser.
`venv\Scripts\python empaquetar\hacer_zip.py` builds the Windows, Linux and Mac zips (all from Windows;
needs `uv` in the venv: `venv\Scripts\python -m pip install uv`).

To publish an update: raise `__version__` in `cubemix/__init__.py`, build the zips and create a GitHub release
with the tag `vX.Y.Z` and the three zips (their names must end in `-windows.zip`, `-linux.zip` and `-mac.zip`).
The release text is shown as "What's new". If `requisitos/` changes, CubeMix asks to press **Prepare** again
after updating (see `cubemix/actualizar.py` and `preparar.motor_al_dia`).

| Folder | What's inside |
|---|---|
| `cubemix/app.py` | The window (pywebview) and the local server that talks to the page |
| `cubemix/trabajador.py` | The engine process: analyze, change key, build the MP3 |
| `cubemix/motor/` | Audio, rhythm, harmony, parts, vocals, lyrics, placement, mixing and checks |
| `cubemix/web/` | The interface (HTML, CSS and JavaScript) |
| `cubemix/preparar.py`, `cubemix/modelos.py` | First-run download of the engine and the models |
| `cubemix/actualizar.py` | The update button: checks GitHub Releases, downloads and installs the new version |
| `empaquetar/` | The launchers and READMEs for each system, and the script that builds the zips |

## License

CubeMix is free software under the **GNU GPL v3** (see [LICENSE](LICENSE)). The libraries and AI models it
uses have their own licenses: see [THIRD_PARTY.md](THIRD_PARTY.md).

CubeMix is not affiliated with RobTop Games, Newgrounds or Song File Hub. *Geometry Dash* is a trademark
of RobTop Games. Only use audio you have the right to use.

---

<a name="español"></a>

# CubeMix (Español)

**Junta la voz de una canción con la música de otra. Gratis, de código abierto y con IA en tu PC.**

Eliges una canción base (la música) y una canción con voz. CubeMix saca la voz con IA, mide las dos
canciones (tempo, pulso, compás, tono, acordes y partes), busca dónde encaja cada frase de la letra,
te deja moverlas en una línea de tiempo y oírlo al momento, y exporta un MP3 que va clavado
con la canción base.

Mashups para fiestas, música para edits y vídeos, versiones y remixes… y **NONGs de Geometry Dash**:
escribes el ID de Newgrounds del nivel y el MP3 sale listo para cambiar la canción del nivel.

- **Canción base**: tu propio archivo de audio, o la canción de un nivel de Geometry Dash por su ID de Newgrounds (se descarga igual que en el juego)
- **Canción con voz**: tu propio archivo de audio (CubeMix no descarga de YouTube)
- **Trozo opcional**: voz solo en una parte de la base; fuera de ella la canción queda idéntica
- **Voz con IA**: BS-Roformer (o Demucs htdemucs_ft)
- **Letra**: transcripción con Whisper large-v3 y alineado palabra a palabra con un alineador de licencia libre
- **Colocación automática**: estrofas en las partes suaves y el estribillo en el drop, puntuado con acordes y pulso
- **Cosas a tener en cuenta**: solo el estribillo, voz en los drops (normal, poca o ninguna), empezar con el estribillo,
  volumen de la voz, quitar frases que digan ciertas palabras, no cambiar el tono de la base; y notas para ti
- **Línea de tiempo**: arrastra las frases compás a compás, cambia el tono, escucha al momento
- **Comprobaciones al final**: sync con la canción base cada 10 s, sílabas fuertes en el pulso,
  que la letra se entienda (Whisper sobre la mezcla), volumen por partes y la estructura
  (estribillo en el golpe, letra en orden y sin cortar, sin choques con los acordes, buen final)
- **Song File Hub** (Geometry Dash): te avisa si alguien ya subió el mismo mashup
- **Música de fondo**: en el inicio suenan tus mashups ya hechos (se puede pausar o pasar al siguiente)
- En español y en inglés

<p align="center"><img src="docs/editor.png" alt="Línea de tiempo de CubeMix" width="800"></p>

### Las normas que sigue

- La **voz nunca cambia de tono**. Si los tonos no cuadran, cambia el de la canción base,
  y entonces la canción **entera**, de principio a fin, nunca solo un tramo.
- **Manda el tempo de la canción base**: la voz se estira en el tiempo para ajustarse (ffmpeg atempo, lo más natural para cambios pequeños).
- Cambiar el tono desplaza un poco la canción (hasta 76 ms): CubeMix lo mide cada 2 s y lo corrige,
  y pone un limitador suave a toda la canción.
- El estribillo entra como en la canción original respecto al golpe de la parte
  (Blinding Lights: el «ooh» cae en el golpe del drop).
- No se llenan los drops de voz ni se baja demasiado la música.
- Bloques largos con un solo salto: lo que va antes y después del estribillo en la canción
  sigue con el mismo salto, para que el pre-estribillo llegue sin corte al golpe. La letra
  siempre va hacia delante.
- Si el trozo empieza en silencio, entra una frase corta; y acaba con una frase de cierre con
  eco largo que se apaga antes del final.

## Descarga

Descarga el zip de tu sistema de [Releases](https://github.com/AlonsoTlol/CubeMix/releases) y descomprímelo donde quieras:

| Sistema | Zip | Abre |
|---|---|---|
| Windows 10 u 11 (64 bits) | `CubeMix-x.y.z-windows.zip` | **CubeMix.exe** (si Windows dice «Windows protegió su PC»: Más información > Ejecutar de todas formas, porque no está firmado) |
| Linux (64 bits, Ubuntu 22.04 o más nuevo, o parecido) | `CubeMix-x.y.z-linux.zip` | **CubeMix.sh** (se abre en tu navegador; `./CubeMix.sh --menu` lo añade al menú de aplicaciones) |
| Mac con chip Apple (M1 o más nuevo), macOS 14 o más nuevo — **beta** | `CubeMix-x.y.z-mac.zip` | **CubeMix.command** (la primera vez: clic derecho > Abrir > Abrir, porque no está firmado por Apple; en macOS 15: Ajustes del Sistema > Privacidad y seguridad > Abrir igualmente) |

La primera vez pulsa **Preparar**: descarga el motor de IA y los modelos en la carpeta `datos`
(unos 10 GB con gráfica NVIDIA, unos 6 GB sin ella). Solo una vez.

**Necesita:** unos 15 GB libres e internet la primera vez.
Se recomienda gráfica NVIDIA (6 GB o más, en Windows o Linux): un mashup tarda unos 2 minutos.
Sin ella (y en Mac) va con el procesador, pero mucho más lento.

**Actualizaciones:** cuando sale una versión nueva, arriba aparece un botón verde **¡Versión x.y.z!**.
Descarga el zip nuevo, cambia los archivos del programa y se vuelve a abrir solo; tus mashups, el motor y los
modelos (todo lo de `datos`) no se tocan. Para saberlo, CubeMix solo pregunta a GitHub cuál es la última versión
(no se envía ningún dato tuyo). Con la variable de entorno `CUBEMIX_SIN_ACTUALIZACIONES=1` se apaga.

## Cómo se usa

1. **Nuevo mashup**: elige la canción base (o, para Geometry Dash, escribe el ID de Newgrounds del nivel),
   y luego la canción con voz y su título. Si quieres voz solo en una parte de la base, pon ese trozo.
2. **Analizar**: la primera vez de cada canción tarda unos minutos.
3. **Línea de tiempo**: CubeMix propone una colocación. Las frases verdes encajan con los acordes y las rojas chocan.
   Arrástralas, cambia su zona, volumen o eco, prueba otro tono y dale al play.
4. **Montar MP3**: sale el MP3 y un informe con las comprobaciones.
5. Úsalo donde quieras. Para Geometry Dash, ponlo como NONG del nivel (por ejemplo con un mod de NONG
   para Geode) y, si quieres, súbelo a Song File Hub siguiendo sus normas.

## Desde el código

Mira los comandos de [Running from source](#running-from-source).

## Licencia

CubeMix es software libre con licencia **GNU GPL v3** (ver [LICENSE](LICENSE)). Las librerías y los modelos de IA
que usa tienen sus propias licencias: ver [THIRD_PARTY.md](THIRD_PARTY.md).

CubeMix no tiene relación con RobTop Games, Newgrounds ni Song File Hub. *Geometry Dash* es una marca
de RobTop Games. Usa solo audio que tengas derecho a usar.
