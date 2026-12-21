#!/bin/bash
cd "$(dirname "$0")" || exit 1
export PATH="$PWD/.venv/bin:$HOME/miniconda3/envs/uniassist-8/bin:$PATH"
python3 lancer.py --local --port 8768 --diagnostic
