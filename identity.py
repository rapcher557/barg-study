import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

def telegram_user(raw, token, now=None):
    now = time.time() if now is None else now
    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True, max_num_fields=32)
    data = dict(pairs)
    if len(data) != len(pairs) or not token:
        raise ValueError("invalid authentication")
    received = data.pop("hash", "")
    signed = "\n".join(f"{k}={v}" for k,v in sorted(data.items()))
    secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
    expected = hmac.new(secret, signed.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received, expected) or not -60 <= now-int(data["auth_date"]) <= 3600:
        raise ValueError("invalid authentication")
    uid = json.loads(data["user"])["id"]
    if type(uid) is not int or uid <= 0:
        raise ValueError("invalid identity")
    return str(uid)

def session(uid, key):
    msg = f"{uid}.{int(time.time())+86400}"
    return msg + "." + hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()

def read_session(value, key):
    uid, expiry, digest = value.split(".")
    msg = f"{uid}.{expiry}"
    if not hmac.compare_digest(digest, hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()) or int(expiry)<time.time():
        raise ValueError("expired")
    return uid
