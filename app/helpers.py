from datetime import datetime
import html
import os
import re
import config

def esc(value):
    return html.escape(str(value or ""))

def validate_upload_file(fichier, allowed_extensions=None):
    """Validate an uploaded Werkzeug FileStorage object.
    Returns (True, None) if valid, or (False, error_message).
    - Rejects empty filenames and filenames without an extension.
    - Blocks BLOCKED_EXTENSIONS regardless of allowlist.
    - If allowed_extensions is provided, the extension must be in it.
    """
    if fichier is None or not getattr(fichier, 'filename', None):
        return False, "Aucun fichier selectionne."
    name = os.path.basename(fichier.filename)
    ext = os.path.splitext(name)[1].lower()
    if not ext:
        return False, "Le fichier doit avoir une extension (ex: .pdf, .jpg)."
    if ext in config.BLOCKED_EXTENSIONS:
        return False, f"Le type de fichier '{ext}' n'est pas autorise."
    if allowed_extensions is not None and ext not in allowed_extensions:
        liste = ', '.join(sorted(allowed_extensions))
        return False, f"Type de fichier '{ext}' non autorise. Types acceptes : {liste}"
    return True, None

def validate_password(password):
    errors = []
    if len(password) < 8:
        errors.append("8 caracteres minimum")
    if not re.search(r'[A-Z]', password):
        errors.append("une majuscule")
    if not re.search(r'[a-z]', password):
        errors.append("une minuscule")
    if not re.search(r'[0-9]', password):
        errors.append("un chiffre")
    if not re.search(r'[!@#$%^&*(),.?":{}|<>_]', password):
        errors.append("un caractere special")
    return errors

def generate_staff_matricule(conn, school_id):
    count = conn.execute(
        "SELECT COUNT(*) FROM staff WHERE school_id = ? AND matricule IS NOT NULL AND matricule != ''",
        (school_id,),
    ).fetchone()[0]
    return f"MP{count + 1}"

def generate_matricule(conn, school_id, class_name=''):
    """GENERE un matricule officiel MP-YYYY-NNNNN (annee de PREMIERE inscription,
    numero sequentiel global a 5 chiffres, reinitialise par annee)."""
    year = datetime.now().strftime('%Y')
    prefix = f"MP-{year}-"
    row = conn.execute(
        "SELECT MAX(CAST(SUBSTR(matricule, 9) AS INTEGER)) AS m FROM students WHERE matricule LIKE ?",
        (prefix + '%',),
    ).fetchone()
    seq = (row[0] or 0) + 1
    return f"{prefix}{seq:05d}"
