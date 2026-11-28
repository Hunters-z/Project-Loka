#!/data/data/com.termux/files/usr/bin/bash
# Loka Gateway Entrypoint
set -e
export LOKA_HOME=${LOKA_HOME:-$HOME/loka-gateway}
python3 agent/server.py