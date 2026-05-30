from datetime import datetime
import html
import re

def esc(value):
    return html.escape(str(value or ""))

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

def generate_matricule(conn, school_id, class_name):
    class_lower = class_name.lower()
    if 'creche' in class_lower or 'crèche' in class_lower or 'nursery' in class_lower:
        prefix = 'D'
    elif 'garderie' in class_lower or 'daycare' in class_lower:
        return None
    elif 'moyen' in class_lower or class_lower.startswith('ms'):
        prefix = 'J'
    elif 'grande' in class_lower or class_lower.startswith('gs'):
        prefix = 'S'
    else:
        prefix = class_name.upper()
    year = datetime.now().strftime('%y')
    pattern = f"MPK-{prefix}-{year}-%"
    count = conn.execute(
        "SELECT COUNT(*) FROM students WHERE school_id = ? AND matricule LIKE ?",
        (school_id, pattern),
    ).fetchone()[0]
    seq = count + 1
    return f"MPK-{prefix}-{year}-{seq:04d}"
