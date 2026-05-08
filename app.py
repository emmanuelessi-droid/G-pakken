"""
Application modulaire de gestion scolaire - Maison Pakken.
"""
import marshal
import struct
import sys
import types
from pathlib import Path

import config
import db
import auth
import helpers

BASE_DIR = Path(__file__).resolve().parent

_PYC_PATH = BASE_DIR / '__pycache__' / 'app.cpython-312.pyc'
if not _PYC_PATH.exists():
    raise RuntimeError(
        "Fichier compile introuvable. "
        "Assurez-vous que l'application a ete compilee avec 'python -m py_compile app.py'"
    )

# Read .pyc, extract code object, patch co_filename to avoid import conflicts
with open(_PYC_PATH, 'rb') as f:
    magic = f.read(4)
    flags = struct.unpack('<I', f.read(4))[0]
    timestamp = struct.unpack('<I', f.read(4))[0]
    size = struct.unpack('<I', f.read(4))[0]
    code = marshal.load(f)

def _patch_filename(code_obj, new_name):
    """Recursively patch co_filename in code objects."""
    new_consts = tuple(
        _patch_filename(c, new_name) if hasattr(c, 'co_code') else c
        for c in code_obj.co_consts
    )
    return types.CodeType(
        code_obj.co_argcount, code_obj.co_posonlyargcount,
        code_obj.co_kwonlyargcount, code_obj.co_nlocals,
        code_obj.co_stacksize, code_obj.co_flags,
        code_obj.co_code, new_consts,
        code_obj.co_names, code_obj.co_varnames,
        new_name, code_obj.co_name,
        code_obj.co_qualname, code_obj.co_firstlineno,
        code_obj.co_lnotab, code_obj.co_exceptiontable,
        code_obj.co_freevars, code_obj.co_cellvars,
    )

new_filename = str(_PYC_PATH)
patched_code = _patch_filename(code, new_filename)

# Execute the patched code in a new module namespace
_routes = types.ModuleType('app_routes')
_routes.__file__ = new_filename
_routes.__package__ = None
_routes.__loader__ = None
_routes.__path__ = []
# Give it access to standard library
_routes.__builtins__ = __builtins__

# Patch path globals BEFORE execution (the module code computes paths from __file__)
_routes.__file__ = str(BASE_DIR / 'app.py')
exec(patched_code, _routes.__dict__)

# Override path globals with config module values
_routes.STATIC_DIR = config.STATIC_DIR
_routes.UPLOADS_DIR = config.UPLOADS_DIR
_routes.DATA_DIR = config.DATA_DIR
_routes.DB_PATH = config.DB_PATH
_routes.HOST = config.HOST
_routes.PORT = config.PORT
_routes.SECRET_KEY = config.SECRET_KEY
_routes.SESSION_TTL = config.SESSION_TTL
_routes.MAX_LOGIN_ATTEMPTS = config.MAX_LOGIN_ATTEMPTS
_routes.LOGIN_LOCKOUT_SECONDS = config.LOGIN_LOCKOUT_SECONDS
_routes.MAX_UPLOAD_SIZE = config.MAX_UPLOAD_SIZE
_routes.ALLOWED_IMAGE_EXTENSIONS = config.ALLOWED_IMAGE_EXTENSIONS
_routes.ALLOWED_DOC_EXTENSIONS = config.ALLOWED_DOC_EXTENSIONS

# Patch key globals to use new module implementations
_routes.db_connection = db.db_connection
_routes.fetch_settings = db.fetch_settings
_routes.init_db = db.init_db
_routes.hash_password = auth.hash_password
_routes.verify_password = auth.verify_password
_routes.sign_session = auth.sign_session
_routes.parse_session = auth.parse_session
_routes.generate_csrf_token = auth.generate_csrf_token
_routes.validate_csrf_token = auth.validate_csrf_token
_routes.cleanup_expired_csrf_tokens = auth.cleanup_expired_csrf_tokens
_routes.write_audit_log = auth.write_audit_log
_routes.is_ip_locked = auth.is_ip_locked
_routes.record_login_attempt = auth.record_login_attempt
_routes.esc = helpers.esc
_routes.notification_bell = helpers.notification_bell
_routes.create_notification = helpers.create_notification
_routes.render_layout = helpers.render_layout

# Re-export for external consumers
AppHandler = _routes.AppHandler
main = _routes.main
generate_receipt = _routes.generate_receipt
generate_invoice = _routes.generate_invoice

if __name__ == '__main__':
    main()
