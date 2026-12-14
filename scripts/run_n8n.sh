#!/usr/bin/env bash
# Starts a local n8n (pinned image) with data kept inside this repo (./n8n_data, gitignored).
# Telemetry and update checks are off. Nothing leaves your machine except what you add yourself.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p n8n_data
docker rm -f beautypulse-n8n >/dev/null 2>&1 || true
docker run -d --name beautypulse-n8n -p 127.0.0.1:5678:5678 \
  -v "$PWD/n8n_data:/home/node/.n8n" -v "$PWD/n8n:/workflows:ro" \
  -e GENERIC_TIMEZONE=Asia/Kolkata -e TZ=Asia/Kolkata \
  -e N8N_DIAGNOSTICS_ENABLED=false -e N8N_VERSION_NOTIFICATIONS_ENABLED=false -e N8N_TEMPLATES_ENABLED=false \
  docker.n8n.io/n8nio/n8n:2.45.4
sleep 8
docker exec beautypulse-n8n n8n import:workflow --input=/workflows/workflow.json
echo "n8n: http://localhost:5678  (create the local owner account on first visit)"
