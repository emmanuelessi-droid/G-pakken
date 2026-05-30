import json
import logging
import requests

logger = logging.getLogger(__name__)

def send_sms(api_key, username, sender_id, to, message):
    if not api_key or not to:
        return False, "Configuration SMS incomplete"
    try:
        resp = requests.post(
            "https://api.brevo.com/v3/transactionalSMS/send",
            json={
                "sender": (sender_id or "MAISON")[:11],
                "recipient": to,
                "content": message,
                "type": "transactional",
            },
            headers={
                "api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=15,
        )
        if resp.status_code in (200, 201):
            return True, None
        try:
            err = resp.json().get("message", "Erreur inconnue")
        except Exception:
            err = f"Erreur HTTP {resp.status_code}"
        return False, err
    except requests.RequestException as e:
        return False, str(e)
    except Exception as e:
        return False, str(e)

def get_sms_settings(conn, school_id):
    rows = conn.execute(
        "SELECT key, value FROM settings WHERE school_id = ? AND key IN ('sms_api_key','sms_sender_id')",
        (school_id,),
    ).fetchall()
    settings = {r["key"]: r["value"] for r in rows}
    return {
        "api_key": settings.get("sms_api_key", ""),
        "sender_id": settings.get("sms_sender_id", ""),
    }
