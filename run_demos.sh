#!/usr/bin/env bash
# Regenerate both demo runs. Real-model run:  export GROQ_API_KEY=...;  ./run_demos.sh --llm groq --judge-llm groq:llama-3.3-70b-versatile
set -e
python3 forge.py demos "$@"
python3 -m unittest tests.test_core
