#!/bin/bash
# Prepara l'ambiente Python e aggiunge «Levante» al menu di KDE.
# Si può rilanciare senza problemi, anche dopo aver spostato la cartella.
set -e
cd "$(dirname "$(readlink -f "$0")")"

if ! python3 -c "import ensurepip" 2>/dev/null; then
  echo "Installo python3-venv (serve la tua password)..."
  sudo apt install -y python3-venv
fi
.venv/bin/python -c "" 2>/dev/null || python3 -m venv --clear .venv
echo "Scarico le librerie, può volerci qualche minuto..."
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

menu="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$menu"
sed -e "s|@CARTELLA@/.venv/bin/python @CARTELLA@/main.py|\"$PWD/.venv/bin/python\" \"$PWD/main.py\"|" \
    -e "s|@CARTELLA@|$PWD|g" gcal-app.desktop > "$menu/gcal-app.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$menu" || true

if [ -f credentials.json ]; then
  chmod 600 credentials.json
  echo "Fatto. Cerca «Levante» nel menu delle applicazioni."
else
  echo "Installato, ma manca credentials.json: copialo in $PWD e poi apri «Levante» dal menu."
fi
