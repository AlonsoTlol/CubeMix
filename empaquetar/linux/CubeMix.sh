#!/bin/sh
# Abre CubeMix en Linux: doble clic ("Ejecutar") o, en una terminal, ./CubeMix.sh
#   ./CubeMix.sh --menu    añade CubeMix al menú de aplicaciones
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR" || exit 1
if [ "$1" = "--menu" ]; then
    mkdir -p "$HOME/.local/share/applications"
    cat > "$HOME/.local/share/applications/cubemix.desktop" <<FIN
[Desktop Entry]
Type=Application
Name=CubeMix
Comment=Mashups con IA en tu PC
Exec="$DIR/CubeMix.sh"
Icon=$DIR/cubemix/web/icono.png
Terminal=false
Categories=AudioVideo;Audio;
FIN
    echo "Listo: CubeMix ya está en el menú de aplicaciones."
    exit 0
fi
export PYTHONNOUSERSITE=1
exec ./python/bin/python3 -m cubemix "$@"
