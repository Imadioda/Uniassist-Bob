#!/bin/bash
cd "$(dirname "$0")" || exit 1
export PATH="$PWD/.venv/bin:$HOME/miniconda3/envs/uniassist-8/bin:$PATH"
exec python3 lancer.py --menu --port 0 --diagnostic
