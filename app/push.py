import json
import logging
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import webpush, WebPushException

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

def get_vapid_keys():
    priv_path = DATA_DIR / "vapid_private.pem"
    pub_path = DATA_DIR / "vapid_public.pem"
    if not priv_path.exists():
        vapid = Vapid()
        vapid.generate_keys()
        priv_pem = vapid.private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        pub_pem = vapid.public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        with open(priv_path, "wb") as f:
            f.write(priv_pem)
        with open(pub_path, "wb") as f:
            f.write(pub_pem)
        return priv_pem.decode(), pub_pem.decode()
    with open(priv_path, "rb") as f:
        private_key = f.read().decode()
    with open(pub_path, "rb") as f:
        public_key = f.read().decode()
    return private_key, public_key

def get_vapid_public_key():
    _, public_key = get_vapid_keys()
    return public_key

def send_push(subscription_info, title, body, url=None):
    try:
        private_key, _ = get_vapid_keys()
        data = {
            "title": title,
            "body": body,
            "url": url or "/",
        }
        webpush(
            subscription_info=subscription_info,
            data=json.dumps(data, ensure_ascii=False),
            vapid_private_key=private_key,
            vapid_claims={"sub": "mailto:push@maisonpakken.ci"},
        )
        return True
    except WebPushException as e:
        if e.response and e.response.status_code in (410, 404):
            return "expired"
        return False
    except Exception:
        return False

def send_to_user(conn, user_id, title, body, url=None):
    from app.db import get_db
    if conn is None:
        conn = get_db()
    subs = conn.execute(
        "SELECT endpoint, p256dh_key, auth_key FROM push_subscriptions WHERE user_id = ?",
        (user_id,),
    ).fetchall()
    expired = []
    for s in subs:
        info = {
            "endpoint": s["endpoint"],
            "keys": {"p256dh": s["p256dh_key"], "auth": s["auth_key"]},
        }
        result = send_push(info, title, body, url)
        if result == "expired":
            expired.append(s["endpoint"])
    for ep in expired:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (ep,))
    if expired:
        conn.commit()
    return len(subs)

def send_to_school(conn, school_id, title, body, url=None, exclude_user_id=None):
    from app.db import get_db
    if conn is None:
        conn = get_db()
    subs = conn.execute(
        "SELECT ps.* FROM push_subscriptions ps WHERE ps.school_id = ?",
        (school_id,),
    ).fetchall()
    expired = []
    for s in subs:
        if exclude_user_id and s["user_id"] == exclude_user_id:
            continue
        info = {
            "endpoint": s["endpoint"],
            "keys": {"p256dh": s["p256dh_key"], "auth": s["auth_key"]},
        }
        result = send_push(info, title, body, url)
        if result == "expired":
            expired.append(s["endpoint"])
    for ep in expired:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (ep,))
    if expired:
        conn.commit()
