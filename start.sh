#!/usr/bin/env bash
# Pornește HF Lab. Pentru acces din rețea: HFLAB_HOST=0.0.0.0 ./start.sh
cd "$(dirname "$0")"
# după o actualizare: dacă prima pornire nu a reușit, a doua revine la versiunea dinainte
B=.git/hflab-revenire
if [ -f "$B" ]; then
  if [ -f "$B-incercat" ]; then
    echo "Versiunea nouă nu a pornit; revin la cea dinainte."
    git reset -q --keep "$(cat "$B")"
    rm -f "$B" "$B-incercat"
  else
    touch "$B-incercat"
  fi
fi
echo "Deschide în browser: http://${HFLAB_HOST:-127.0.0.1}:${HFLAB_PORT:-7860}"
exec .venv/bin/python app.py
