#!/bin/sh
# macOS / Linux başlatıcı:  ./baslat.sh [ana_sistem.py seçenekleri]
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo "İlk kurulum yapılıyor..."
    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
fi
[ $# -eq 0 ] && set -- --web-panel --panel-bekle
exec .venv/bin/python ana_sistem.py "$@"
