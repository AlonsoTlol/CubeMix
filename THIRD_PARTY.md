# Third-party software and models / Software y modelos de terceros

CubeMix itself is GPL-3.0 (see `LICENSE`). It uses the following projects. Their licenses apply to them.
CubeMix es GPL-3.0 (ver `LICENSE`). Usa estos proyectos, cada uno con su licencia.

## Included in the zip / Dentro del zip

| Project | License |
|---|---|
| [Python](https://www.python.org) 3.12 (runtime and standard library) | PSF License (`python/LICENSE.txt` on Windows, `python/lib/python3.12/LICENSE.txt` on Linux and Mac) |
| [python-build-standalone](https://github.com/astral-sh/python-build-standalone) (the Python of the Linux and Mac zips), with OpenSSL, SQLite, libffi, zlib, bzip2, xz, mpdecimal, ncurses and libedit | MPL-2.0 (build scripts); each library under its own license (Apache-2.0, public domain, MIT, BSD, zlib) |
| [pywebview](https://github.com/r0x0r/pywebview) | BSD-3-Clause |
| [pythonnet](https://github.com/pythonnet/pythonnet), clr_loader (Windows) | MIT |
| [PyObjC](https://github.com/ronaldoussoren/pyobjc) (Mac) | MIT |
| [bottle](https://bottlepy.org), proxy_tools, cffi, pycparser, typing_extensions | MIT / BSD / PSF |
| [pip](https://pip.pypa.io) | MIT |
| [Lilita One](https://fonts.google.com/specimen/Lilita+One) font by Juan Montoreano | SIL Open Font License 1.1 (`cubemix/web/fuentes/OFL-LilitaOne.txt`) |

The window uses Microsoft Edge WebView2, which comes with Windows, and WebKit on a Mac (not distributed by
CubeMix). On Linux CubeMix opens in your own browser.

## Downloaded on first run / Se descargan la primera vez ("Preparar")

These are downloaded from their official sources (PyPI, download.pytorch.org, Hugging Face, GitHub)
into the `datos` folder. CubeMix does not redistribute them.

| Project | License |
|---|---|
| [PyTorch](https://pytorch.org), torchaudio, torchvision | BSD-3-Clause / BSD-2-Clause |
| NVIDIA CUDA libraries (with the CUDA build of PyTorch) | NVIDIA license (redistributable components) |
| [NumPy](https://numpy.org), [SciPy](https://scipy.org) | BSD-3-Clause |
| [librosa](https://librosa.org) | ISC |
| [soundfile](https://github.com/bastibe/python-soundfile) (libsndfile) | BSD-3-Clause (LGPL-2.1) |
| [python-soxr](https://github.com/dofuuz/python-soxr) | LGPL-2.1-or-later |
| [pedalboard](https://github.com/spotify/pedalboard) | GPL-3.0 |
| [pyloudnorm](https://github.com/csteinmetz1/pyloudnorm) | MIT |
| [audio-separator](https://github.com/nomadkaraoke/python-audio-separator) | MIT |
| [Demucs](https://github.com/facebookresearch/demucs) | MIT |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2) | MIT |
| [Transformers](https://github.com/huggingface/transformers), [huggingface_hub](https://github.com/huggingface/huggingface_hub) | Apache-2.0 |
| [audioread](https://github.com/beetbox/audioread) | MIT |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | BSD-2-Clause |
| [FFmpeg](https://ffmpeg.org) (gyan.dev essentials build, shipped inside imageio-ffmpeg) | GPL-3.0 |
| Other dependencies of the above (see `requisitos/motor-fijado.txt`) | Their own licenses |

### AI models / Modelos de IA

| Model | Used for | License |
|---|---|---|
| [Whisper large-v3 / medium](https://github.com/openai/whisper) by OpenAI, [CTranslate2 conversion by Systran](https://huggingface.co/Systran/faster-whisper-large-v3) | Lyrics transcription | MIT |
| [BS-Roformer `model_bs_roformer_ep_317_sdr_12.9755`](https://github.com/TRvlvr/model_repo) by viperx | Vocal separation | No license file published. CubeMix does not include it: it is downloaded from its original source by audio-separator. |
| [HTDemucs / HTDemucs-ft](https://github.com/facebookresearch/demucs) by Meta | Drums, bass and other stems; vocal separation fallback | MIT |
| [wav2vec2-large-xlsr-53 fine-tuned models](https://huggingface.co/jonatasgrosman) by Jonatas Grosman (en, es, pt, fr, de, it) | Word alignment | Apache-2.0 |

## Online services / Servicios en línea

- Geometry Dash song servers and [Newgrounds](https://www.newgrounds.com): only when you use the Geometry Dash tab, to download the level's song
  by its ID, like the game does.
- [Song File Hub](https://songfilehub.com) API: only in the Geometry Dash tab, to check whether a mashup already exists (cached for a day).

CubeMix is not affiliated with RobTop Games, Newgrounds or Song File Hub. *Geometry Dash* is a trademark of RobTop Games.
CubeMix no tiene relación con RobTop Games, Newgrounds ni Song File Hub.
