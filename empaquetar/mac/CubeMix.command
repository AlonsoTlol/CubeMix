#!/bin/sh
# Abre CubeMix en Mac. La primera vez: clic derecho en este archivo > Abrir > Abrir.
cd "$(dirname "$0")" || exit 1
# Lo descargado de internet lleva una marca ("cuarentena") que no deja abrir el Python de dentro.
xattr -dr com.apple.quarantine . 2>/dev/null
export PYTHONNOUSERSITE=1
exec ./python/bin/python3 -m cubemix "$@"
