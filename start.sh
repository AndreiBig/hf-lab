#!/usr/bin/env bash
# Pornește HF Lab. Pentru acces din rețea: HFLAB_HOST=0.0.0.0 ./start.sh
cd "$(dirname "$0")"
echo "Deschide în browser: http://${HFLAB_HOST:-127.0.0.1}:${HFLAB_PORT:-7860}"
exec .venv/bin/python app.py
