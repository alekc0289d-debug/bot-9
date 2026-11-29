import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")


@dataclass(frozen=True)
class S:
    # Faqat worker'da (emaktab.py — Selenium login) kerak
    emaktab_login_url: str = os.getenv("EMAKTAB_LOGIN_URL", "")
    emaktab_home_url: str = os.getenv("EMAKTAB_HOME_URL", "")

    # Firebase kaliti (fayl yo'li YOKI JSON matni)
    firebase_credentials: str = os.getenv("FIREBASE_CREDENTIALS", "")
    firebase_credentials_json: str = os.getenv("FIREBASE_CREDENTIALS_JSON", "")

    # Bot HAM, worker HAM ishlatadi — ikkalasida bir xil 64 hex bo'lishi SHART
    encryption_key: str = os.environ["EMAKTAB_ENC_KEY"]

    # Telegram Mini App initData tekshiruvi uchun (Bot va Worker uchun bir xil)
    bot_token: str = os.getenv("BOT_TOKEN", "")

    batch_size: int = int(os.getenv("SYNC_BATCH_SIZE", "40"))
    headless: bool = os.getenv("CHROME_HEADLESS", "true").lower() == "true"
    class_id: str = os.getenv("CLASS_ID", "9-A")
    api_admin_token: str = os.getenv("API_ADMIN_TOKEN", "")
    allowed_origins: str = os.getenv("ALLOWED_ORIGINS", "*")
    debug_html: bool = os.getenv("EMAKTAB_DEBUG_HTML", "false").lower() == "true"

    # Tungi tanaffus (faqat background auto-sync uchun; ro'yxatdan o'tish 24/7 ochiq)
    quiet_start_hour: int = int(os.getenv("QUIET_START_HOUR", "0"))
    quiet_end_hour: int = int(os.getenv("QUIET_END_HOUR", "7"))
    quiet_block_register: bool = os.getenv("QUIET_BLOCK_REGISTER", "false").lower() == "true"


settings = S()
