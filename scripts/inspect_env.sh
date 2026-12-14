#!/usr/bin/env bash
# Read-only environment check for BeautyPulse. Installs and changes nothing.
# Usage: bash scripts/inspect_env.sh
echo "== System =="
sw_vers 2>/dev/null
uname -m
sysctl -n machdep.cpu.brand_string 2>/dev/null
echo "RAM_GB: $(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1073741824 ))"
echo "Free disk (GB, home volume): $(df -g "$HOME" | awk 'NR==2{print $4}')"
echo
echo "== Tool versions (blank or 'not found' = absent) =="
for c in "python3 --version" "pyenv versions" "git --version" "brew --version" \
         "node --version" "npm --version" "docker --version" "ollama --version" \
         "n8n --version"; do
  printf '%s -> ' "$c"; ( $c 2>&1 | head -3 | tr '\n' ' ' ) || true; echo
done
echo
echo "== Ollama models already pulled =="
ollama list 2>&1 | head -10
echo
echo "== Ports in use (11434 ollama, 5678 n8n, 8000 api, 8501 streamlit) =="
for p in 11434 5678 8000 8501; do
  printf 'port %s: ' "$p"; (lsof -nP -iTCP:"$p" -sTCP:LISTEN 2>/dev/null | awk 'NR==2{print $1}' | head -1); echo
done
echo
echo "== Battery/power (affects local LLM speed) =="
pmset -g batt 2>/dev/null | head -2
