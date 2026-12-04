import os
from pathlib import Path

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
IDS = {x.strip() for x in os.getenv("ALLOWED_USER_IDS", "").split(",") if x.strip().isdecimal()}
from urllib.parse import urlsplit

def public_url():
    for value in (os.getenv("PUBLIC_URL", ""), os.getenv("RAILWAY_PUBLIC_DOMAIN", "")):
        value = value.strip().rstrip("/")
        if not value:
            continue
        if "://" not in value:
            value = "https://" + value
        try:
            url = urlsplit(value)
            if url.scheme == "https" and url.hostname and "." in url.hostname and not url.username and not any(c.isspace() for c in value) and not url.query and not url.fragment:
                return value
        except ValueError:
            continue
    return ""

PUBLIC = public_url()
TELEGRAM = os.getenv("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/")
LOCAL_ROOT = os.getenv("TELEGRAM_LOCAL_FILES", "")
MAX_MB = 20 if TELEGRAM == "https://api.telegram.org" else 150
DATA = Path(os.getenv("DATA_DIR", os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "./data"))).resolve()
DEMO = os.getenv("DEMO_MODE") == "1" and not TOKEN and not os.getenv("RAILWAY_ENVIRONMENT") and not PUBLIC
NVIDIA = os.getenv("NVIDIA_API_KEY", "").strip()
MODEL = os.getenv("NVIDIA_MODEL", "z-ai/glm-5.3-flash")
VISION = os.getenv("NVIDIA_VISION_MODEL", "z-ai/glm-5.3-flash")

ADMIN_ID = os.getenv("ADMIN_TELEGRAM_ID","").strip()
if ADMIN_ID.isascii() and ADMIN_ID.isdecimal() and int(ADMIN_ID)>0:
    IDS.add(ADMIN_ID)
else:
    ADMIN_ID = ""
