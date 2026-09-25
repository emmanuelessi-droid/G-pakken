import os
import sys
import secrets
from pathlib import Path

if getattr(sys, 'frozen', False):
    EXE_DIR = Path(sys.executable).resolve().parent
    DATA_DIR = EXE_DIR / "data"
    UPLOADS_DIR = EXE_DIR / "static" / "uploads"
    _static_internal = EXE_DIR / "_internal" / "static"
    _static_exe = EXE_DIR / "static"
    if _static_internal.is_dir():
        STATIC_DIR = _static_internal
    else:
        STATIC_DIR = _static_exe
else:
    BASE_DIR = Path(__file__).resolve().parent
    STATIC_DIR = BASE_DIR / "static"
    DATA_DIR = BASE_DIR / "data"
    # UPLOADS_DIR peut etre surcharge (ex: /app/data/uploads sur Render) pour
    # regrouper la base et les fichiers envoyes sur un seul disque persistant.
    UPLOADS_DIR = Path(os.getenv("UPLOADS_DIR") or (STATIC_DIR / "uploads"))

DB_PATH = DATA_DIR / "maison_pakken.db"
HOST = os.getenv("APP_HOST", "0.0.0.0")
# Render/PaaS injectent la variable PORT ; APP_PORT reste prioritaire en local.
PORT = int(os.getenv("APP_PORT") or os.getenv("PORT") or 8080)
_secret = os.getenv("APP_SECRET", "maison-pakken-secret-dev")
if _secret == "maison-pakken-secret-dev" and os.getenv("APP_ENV", "development") != "development":
    _secret = secrets.token_hex(64)
    print("WARNING: Using a randomly generated secret key. Set APP_SECRET in .env for persistence across restarts.")
SECRET_KEY = _secret.encode("utf-8")
# Secret shared with the payment gateway to authenticate webhooks (HMAC-SHA256).
# Must be configured in production; webhooks are rejected when unset.
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
# Public base URL used to build links in emails (avoids Host-header injection).
# Example: "https://app.maisonpakken.ci"
BASE_URL = os.getenv("BASE_URL", "").rstrip('/')
SESSION_TTL = 60 * 60 * 10
MAX_LOGIN_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 300
MAX_UPLOAD_SIZE = 100 * 1024 * 1024
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
ALLOWED_DOC_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx"}
ALLOWED_EXERCICE_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".avi", ".mov", ".mkv", ".webm", ".txt", ".csv", ".zip"}
# Files that must NEVER be uploaded (server-side validation)
BLOCKED_EXTENSIONS = {".exe", ".dll", ".bat", ".cmd", ".sh", ".bash", ".ps1", ".vbs", ".js", ".jsp", ".php", ".asp", ".aspx", ".cgi", ".py", ".rb", ".pl", ".wasm", ".hta", ".msi", ".scr", ".pif", ".com", ".reg", ".inf", ".html", ".htm", ".svg", ".xml", ".json", ".htaccess", ".config", ".ini"}

# AI / LLM configuration
AI_PROVIDER = os.getenv("AI_PROVIDER", "")  # "openai", "ollama", or empty for local-only
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")
AI_ENDPOINT = os.getenv("AI_ENDPOINT", "http://localhost:11434/v1")

# SMTP configuration
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_FROM = os.getenv("SMTP_FROM", "noreply@maisonpakken.ci")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "1") == "1"
