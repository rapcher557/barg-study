import os
from pathlib import Path

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
IDS = {x.strip() for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip().isdecimal()}
PUBLIC = os.getenv("PUBLIC_URL", "").strip().rstrip("/")
TELEGRAM = os.getenv("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/")
LOCAL_ROOT = os.getenv("TELEGRAM_LOCAL_FILES", "")
MAX_MB = 20 if TELEGRAM == "https://api.telegram.org" else 150
DATA = Path(os.getenv("DATA_DIR", os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "./data"))).resolve()
DEMO = os.getenv("DEMO_MODE") == "1" and not TOKEN and not os.getenv("RAILWAY_ENVIRONMENT") and not PUBLIC
NVIDIA = os.getenv("NVIDIA_API_KEY", "").strip()
MODEL = os.getenv("NVIDIA_MODEL", "qwen/qwen3.5-122b-a10b")
VISION = os.getenv("NVIDIA_VISION_MODEL", "qwen/qwen3.5-122b-a10b")
