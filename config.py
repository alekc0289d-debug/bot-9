"""Bot konfiguratsiyasi."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_TG_ID = int(os.getenv("ADMIN_TG_ID") or 0)
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# Telegram Mini App manzillari
MINI_APP_URL = os.getenv(
    "MINI_APP_URL",
    "https://school-65-uz.netlify.app/quiz-app",
)
VIKTORINA_APP_URL = os.getenv(
    "VIKTORINA_APP_URL",
    "https://school-65-uz.netlify.app/viktorina-app",
)

# Ixtiyoriy: Worker API manzili va token
WORKER_API_URL = os.getenv("WORKER_API_URL", "").rstrip("/")
API_ADMIN_TOKEN = os.getenv("API_ADMIN_TOKEN", "")

# Tillar
LANGUAGES = {
    "uz": "🇺🇿 O'zbekcha",
    "uz-cyrl": "🇺🇿 Ўзбекча",
    "ru": "🇷🇺 Русский",
}
DEFAULT_LANG = "uz"

# Maktab
SCHOOL_NAME = "Maktab"
CLASS_NAME = os.getenv("CLASS_ID", "9-A")

# AI
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
AI_DAILY_LIMIT = 20

# Bot versiyasi
BOT_VERSION = "1.2.0"
