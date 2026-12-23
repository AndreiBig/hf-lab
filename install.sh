#!/usr/bin/env bash
# Instalare HF Lab: creează .venv și instalează PyTorch (CUDA sau CPU, detectat automat).
set -e
cd "$(dirname "$0")"
python3 -m venv .venv || { echo "Instalează: sudo apt install python3-venv"; exit 1; }
PIP=".venv/bin/python -m pip"
$PIP install --upgrade pip

if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  echo ">> GPU NVIDIA detectat:"; nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader
  CC=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1 | cut -d. -f1)
  # GPU-uri vechi (Maxwell/Pascal, compute < 7, ex. Quadro M/P din T7910) nu mai sunt suportate de CUDA 12.8+
  if [ "${CC:-0}" -lt 7 ]; then TORCH_IDX=https://download.pytorch.org/whl/cu126; else TORCH_IDX=https://download.pytorch.org/whl/cu128; fi
else
  echo ">> Fără GPU NVIDIA — instalez PyTorch pentru CPU"
  TORCH_IDX=https://download.pytorch.org/whl/cpu
fi
$PIP install torch --index-url "$TORCH_IDX"
$PIP install -r requirements.txt

# GGUF (llama.cpp) — roată precompilată pentru CPU; ideală pentru Xeon-uri cu mult RAM
$PIP install llama-cpp-python --prefer-binary \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu || \
  echo "!! llama-cpp-python nu s-a instalat — GGUF va fi indisponibil (restul merge)."
echo ">> Verific ce merge pe acest calculator…"
.venv/bin/python -m hflab.check || true
echo ">> Gata. Pornește cu: ./start.sh"
