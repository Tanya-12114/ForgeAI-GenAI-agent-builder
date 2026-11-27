#!/usr/bin/env bash
# Regenerate both demo runs. Pass e.g. --llm ollama:qwen2.5:3b --judge-llm ollama:llama3.2:3b for a real-model run.
set -e
python3 forge.py demos "$@"
python3 -m unittest tests.test_core
