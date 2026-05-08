import os
import sys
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
    UPLOADS_DIR = STATIC_DIR / "uploads"

DB_PATH = DATA_DIR / "maison_pakken.db"
HOST = os.getenv("APP_HOST", "127.0.0.1")
PORT = int(os.getenv("APP_PORT", "8080"))
SECRET_KEY = os.getenv("APP_SECRET", "maison-pakken-secret-dev").encode("utf-8")
SESSION_TTL = 60 * 60 * 10
MAX_LOGIN_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 300
MAX_UPLOAD_SIZE = 10 * 1024 * 1024
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_DOC_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx"}
