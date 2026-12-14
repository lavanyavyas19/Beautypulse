"""Runtime settings. Override with environment variables; defaults are local and free."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("BP_DB_PATH", ROOT / "data" / "beautypulse.db"))
OLLAMA_URL = os.getenv("BP_OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("BP_MODEL", "qwen3:8b")
CONFIDENCE_THRESHOLD = float(os.getenv("BP_CONF_THRESHOLD", "0.6"))
API_PORT = int(os.getenv("BP_API_PORT", "8010"))  # 8000 is occupied on the dev Mac
CONFIG_DIR = ROOT / "config"
PROMPT_DIR = ROOT / "prompts"
