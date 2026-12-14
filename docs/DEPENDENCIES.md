# Dependencies and install plan (13 Dec 2026)

Machine (inspected): MacBook, Apple M4, 16 GB RAM, macOS 15.5, 22 GB free disk. Port 8000 is already used by another Python process, so the API uses 8010.

| Component | Pin | Source / note | Disk |
| --- | --- | --- | --- |
| Python | 3.11.8 (existing pyenv) | isolated `.venv`, nothing global changed | about 0.7 GB with deps |
| Python packages | `requirements.txt`, `requirements-dev.txt` | exact versions; install verified on Python 3.11 | included above |
| Ollama | latest Homebrew formula; record `ollama --version` after install | CLI only, no app, no login | about 0.1 GB |
| LLM | `qwen3:8b` (Apache-2.0 per Hugging Face model card) | 5.2 GB download; fits 16 GB RAM | 5.2 GB |
| n8n | Docker image `docker.n8n.io/n8nio/n8n:2.45.4` (latest stable seen; tag existence unverified, fallback `:latest` after you approve) | Docker 28.5.1 already installed; image about 280 MB; data in `./n8n_data` | 0.3 GB |

Total about 6.4 GB of 22 GB. Nothing else is installed. No accounts, keys or paid services.
