import functools
import json
import os
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

from flask import Blueprint, request, jsonify, send_file, send_from_directory, g

import config
from app.db import get_db
from app.helpers import esc, validate_upload_file
import app.billing as billing
from auth import (
    hash_password,
    verify_password,
    sign_session,
    parse_session,
    is_ip_locked,
    record_login_attempt,
)

api_mobile_bp = Blueprint('api_mobile', __name__)

ADMISSION_DOCS_FOLDER = str(config.UPLOADS_DIR / 'admissions' / 'documents')
MESSAGES_FOLDER = str(config.UPLOADS_DIR / 'messages')
PROFILES_FOLDER = str(config.UPLOADS_DIR / 'profiles')


# ─────────────────────────── helpers ───────────────────────────

def _json():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _today():
    return datetime.now().strftime('%Y-%m-%d')


def _current_user():
    auth = request.headers.get('Authorization', '')
    token = ''
    if auth.startswith('Bearer '):
        token = auth[7:].strip()
    elif not token:
        token = request.args.get('token', '')
    parsed = parse_session(token) if token else None
    if not parsed:
        return None
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (parsed['id'],)).fetchone()
    return dict(row) if row else None


def _is_valid_token():
    auth = request.headers.get('Authorization', '')
    token = ''
    if auth.startswith('Bearer '):
        token = auth[7:].strip()
    elif not token:
        token = request.args.get('token', '')
    return bool(token and parse_session(token))


def mobile_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = _current_user()
        if not user:
            return jsonify({'error': 'Non autorisé. Veuillez vous connecter.'}), 401
        g.current_user = user
        g.school_id = user.get('school_id') or 1
        return view(*args, **kwargs)
    return wrapped


# Roles autorises a consulter l'ensemble des conversations de l'etablissement.
ADMIN_ROLES = ('admin', 'superadmin')


def _is_admin(user):
    return (user or {}).get('role') in ADMIN_ROLES


def _can_access_parent_thread(user, parent_id):
    """Droit d'acceder a un fil de discussion parent <-> ecole.

    Un parent n'accede qu'a son propre fil. Un employe n'accede a aucun fil
    de parent : sa propre messagerie est celle des employes
    (staff_messages). Seule l'administration voit l'ensemble des fils.
    """
    if _is_admin(user):
        return True
    if (user or {}).get('role') == 'parent':
        linked = user.get('linked_parent_id')
        return parent_id is not None and linked is not None and parent_id == linked
    return False


def _can_access_staff_thread(user, staff_id):
    """Droit d'acceder a un fil de discussion employe <-> ecole.

    Un employe n'accede qu'a son propre fil, identifie par
    users.linked_staff_id. L'administration voit tous les fils. Un parent
    n'accede a aucun fil employe.
    """
    if _is_admin(user):
        return True
    if (user or {}).get('role') == 'staff':
        linked = user.get('linked_staff_id')
        return staff_id is not None and linked is not None and staff_id == linked
    return False


def _user_payload(user):
    return {
        'id': user.get('id'),
        'username': user.get('username'),
        'full_name': user.get('full_name'),
        'name': user.get('full_name'),
        'role': user.get('role'),
        'role_id': user.get('role_id'),
        'school_id': user.get('school_id'),
        'linked_parent_id': user.get('linked_parent_id'),
        'linked_staff_id': user.get('linked_staff_id'),
        'photo_url': user.get('photo_url'),
        'email': user.get('email'),
    }


def _resolve_upload_path(path):
    if not path:
        return None
    p = str(path)
    if p.startswith('/static/uploads/'):
        p = p[len('/static/uploads/'):]
    full = config.UPLOADS_DIR / p
    if not full.is_file():
        return None
    return full


def _admission_columns():
    conn = get_db()
    cols = conn.execute("PRAGMA table_info(admissions)").fetchall()
    return {r['name'] for r in cols}


def _save_upload(fichier, folder, prefix):
    ok, err = validate_upload_file(fichier)
    if not ok:
        return None, err
    os.makedirs(folder, exist_ok=True)
    orig = os.path.basename(fichier.filename)
    ext = os.path.splitext(orig)[1].lower()
    stored = f"{prefix}_{int(time.time() * 1000)}_{secrets.token_hex(4)}{ext}"
    fichier.save(os.path.join(folder, stored))
    return stored, orig


# ─────────────────────────── auth ───────────────────────────

@api_mobile_bp.route('/api/mobile/login', methods=['POST'])
def login():
    data = _json()
    username = str(data.get('username', '')).strip()
    password = str(data.get('password', ''))
    try:
        school_id = int(data.get('school_id') or 1)
    except (TypeError, ValueError):
        school_id = 1
    if not username or not password:
        return jsonify({'error': 'Nom d\'utilisateur et mot de passe requis.'}), 400
    if is_ip_locked(request.remote_addr or 'unknown'):
        return jsonify({'error': 'Trop de tentatives. Réessayez plus tard.'}), 429
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE username = ? AND school_id = ?",
        (username, school_id),
    ).fetchone()
    if not user or not user['password_hash'] or not verify_password(password, user['password_hash']):
        record_login_attempt(request.remote_addr or 'unknown', False)
        return jsonify({'error': 'Nom d\'utilisateur ou mot de passe incorrect.'}), 401
    record_login_attempt(request.remote_addr or 'unknown', True)
    user = dict(user)
    token = sign_session(user['id'], user['role'], user.get('school_id') or 1)
    return jsonify({'token': token, 'user': _user_payload(user)})


@api_mobile_bp.route('/api/mobile/verify-password', methods=['POST'])
@mobile_required
def verify_password_route():
    data = _json()
    password = str(data.get('password', ''))
    user = g.current_user
    conn = get_db()
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user['id'],)).fetchone()
    if row and row['password_hash'] and verify_password(password, row['password_hash']):
        return jsonify({'ok': True})
    return jsonify({'ok': False})


@api_mobile_bp.route('/api/mobile/change-password', methods=['POST'])
@mobile_required
def change_password_route():
    data = _json()
    current = str(data.get('current_password', ''))
    new_password = str(data.get('new_password', ''))
    user = g.current_user
    conn = get_db()
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user['id'],)).fetchone()
    if not row or not row['password_hash'] or not verify_password(current, row['password_hash']):
        return jsonify({'error': 'Le mot de passe actuel est incorrect.'}), 400
    if len(new_password) < 4:
        return jsonify({'error': 'Le nouveau mot de passe est trop court (4 caractères minimum).'}), 400
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), user['id']))
    conn.commit()
    return jsonify({'ok': True, 'message': 'Mot de passe modifié avec succès.'})


@api_mobile_bp.route('/api/mobile/me')
@mobile_required
def me():
    conn = get_db()
    user = g.current_user
    parent = {}
    if user.get('linked_parent_id'):
        p = conn.execute(
            "SELECT full_name, phone, email, address FROM parents WHERE id = ?",
            (user['linked_parent_id'],),
        ).fetchone()
        if p:
            parent = {k: p[k] for k in p.keys()}
    school = conn.execute("SELECT name FROM schools WHERE id = ?", (g.school_id,)).fetchone()
    return jsonify({
        'user': _user_payload(user),
        'parent': parent,
        'school': {'name': school['name'] if school else 'Maison Pakken'},
    })


@api_mobile_bp.route('/api/mobile/me/photo', methods=['POST'])
@mobile_required
def upload_profile_photo():
    fichier = request.files.get('photo')
    if not fichier or not fichier.filename:
        return jsonify({'error': 'Aucune photo sélectionnée.'}), 400
    ok, err = validate_upload_file(fichier, allowed_extensions=config.ALLOWED_IMAGE_EXTENSIONS)
    if not ok:
        return jsonify({'error': err}), 400
    stored, _orig = _save_upload(fichier, PROFILES_FOLDER, f"user_{g.current_user['id']}")
    if not stored:
        return jsonify({'error': 'Impossible d\'enregistrer la photo.'}), 400
    photo_url = '/static/uploads/profiles/' + stored
    conn = get_db()
    conn.execute("UPDATE users SET photo_url = ? WHERE id = ?", (photo_url, g.current_user['id']))
    conn.commit()
    return jsonify({'ok': True, 'photo_url': photo_url})


@api_mobile_bp.route('/api/mobile/forgot-password', methods=['POST'])
def forgot_password():
    data = _json()
    username = str(data.get('username', '')).strip()
    if not username:
        return jsonify({'error': 'Nom d\'utilisateur requis.'}), 400
    conn = get_db()
    user = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if not user:
        return jsonify({'error': 'Nom d\'utilisateur introuvable.'}), 404
    code = str(secrets.randbelow(1000000)).zfill(6)
    expiry = datetime.now() + timedelta(minutes=15)
    conn.execute(
        "UPDATE users SET reset_token = ?, reset_expiry = ? WHERE id = ?",
        (code, expiry.strftime('%Y-%m-%d %H:%M:%S'), user['id']),
    )
    conn.commit()
    return jsonify({'ok': True, 'message': 'Code de réinitialisation généré.'})


@api_mobile_bp.route('/api/mobile/reset-password', methods=['POST'])
def reset_password():
    data = _json()
    username = str(data.get('username', '')).strip()
    token = str(data.get('token', '')).strip()
    new_password = str(data.get('new_password', ''))
    if not username or not token or not new_password:
        return jsonify({'error': 'Tous les champs sont requis.'}), 400
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    if not user or not user['reset_token'] or user['reset_token'] != token:
        return jsonify({'error': 'Code invalide.'}), 400
    if not user['reset_expiry']:
        return jsonify({'error': 'Code expiré. Demandez un nouveau code.'}), 400
    try:
        expiry = datetime.strptime(user['reset_expiry'], '%Y-%m-%d %H:%M:%S')
    except (TypeError, ValueError):
        expiry = datetime.min
    if expiry < datetime.now():
        return jsonify({'error': 'Code expiré. Demandez un nouveau code.'}), 400
    if len(new_password) < 4:
        return jsonify({'error': 'Le mot de passe est trop court (4 caractères minimum).'}), 400
    conn.execute(
        "UPDATE users SET password_hash = ?, reset_token = NULL, reset_expiry = NULL WHERE id = ?",
        (hash_password(new_password), user['id']),
    )
    conn.commit()
    return jsonify({'ok': True, 'message': 'Mot de passe réinitialisé avec succès.'})


# ─────────────────────────── enfants ───────────────────────────

def _child_children(user, conn):
    pid = user.get('linked_parent_id')
    if not pid:
        return []
    rows = conn.execute(
        "SELECT * FROM students WHERE parent_id = ? AND school_id = ? ORDER BY full_name",
        (pid, user.get('school_id') or 1),
    ).fetchall()
    return [dict(r) for r in rows]


def _can_access_child(user, child_id):
    if user.get('role') in ('superadmin', 'admin'):
        return True
    kids = _child_children(user, get_db())
    return any(int(k['id']) == int(child_id) for k in kids)


@api_mobile_bp.route('/api/mobile/eleves')
@mobile_required
def eleves_list():
    user = g.current_user
    conn = get_db()
    kids = _child_children(user, conn)
    eleves = []
    for k in kids:
        k['status'] = k.get('status') or 'active'
        eleves.append(k)
    return jsonify({'eleves': eleves})


@api_mobile_bp.route('/api/mobile/eleves/<int:child_id>')
@mobile_required
def eleves_detail(child_id):
    if not _can_access_child(g.current_user, child_id):
        return jsonify({'error': 'Accès refusé.'}), 403
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM students WHERE id = ? AND school_id = ?",
        (child_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Élève introuvable.'}), 404
    eleve = dict(row)
    eleve['status'] = eleve.get('status') or 'active'
    return jsonify({'eleve': eleve})


@api_mobile_bp.route('/api/mobile/eleves/<int:child_id>', methods=['PUT'])
@mobile_required
def eleves_update(child_id):
    if not _can_access_child(g.current_user, child_id):
        return jsonify({'error': 'Accès refusé.'}), 403
    data = _json()
    allowed = {'full_name', 'class_name'}
    updates = {k: v for k, v in data.items() if k in allowed and isinstance(v, str) and v.strip()}
    if not updates:
        return jsonify({'error': 'Aucune donnée à mettre à jour.'}), 400
    conn = get_db()
    for key, value in updates.items():
        conn.execute(
            f"UPDATE students SET {key} = ? WHERE id = ? AND school_id = ?",
            (value.strip(), child_id, g.school_id),
        )
    conn.commit()
    return jsonify({'ok': True})


@api_mobile_bp.route('/api/mobile/eleves/<int:child_id>/notes')
@mobile_required
def child_notes(child_id):
    if not _can_access_child(g.current_user, child_id):
        return jsonify({'error': 'Accès refusé.'}), 403
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM student_notes WHERE student_id = ? AND school_id = ? ORDER BY created_at DESC",
        (child_id, g.school_id),
    ).fetchall()
    notes = []
    for r in rows:
        n = dict(r)
        n['matiere'] = n.get('subject')
        notes.append(n)
    return jsonify({'notes': notes})


@api_mobile_bp.route('/api/mobile/eleves/<int:child_id>/presences')
@mobile_required
def child_presences(child_id):
    if not _can_access_child(g.current_user, child_id):
        return jsonify({'error': 'Accès refusé.'}), 403
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM daily_reports WHERE student_id = ? AND school_id = ? AND report_type = 'daily' "
        "ORDER BY report_date DESC",
        (child_id, g.school_id),
    ).fetchall()
    return jsonify({'presences': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/eleves/<int:child_id>/medical')
@mobile_required
def child_medical(child_id):
    if not _can_access_child(g.current_user, child_id):
        return jsonify({'error': 'Accès refusé.'}), 403
    conn = get_db()
    dossier = conn.execute(
        "SELECT * FROM student_medical_dossiers WHERE student_id = ? AND school_id = ?",
        (child_id, g.school_id),
    ).fetchone()
    documents = []
    if dossier:
        docs = conn.execute(
            "SELECT * FROM medical_documents WHERE dossier_id = ? ORDER BY uploaded_at DESC",
            (dossier['id'],),
        ).fetchall()
        documents = [dict(d) for d in docs]
    return jsonify({
        'dossier': dict(dossier) if dossier else None,
        'documents': documents,
    })


@api_mobile_bp.route('/api/mobile/eleves/<int:child_id>/bilans')
@mobile_required
def child_bilans(child_id):
    if not _can_access_child(g.current_user, child_id):
        return jsonify({'error': 'Accès refusé.'}), 403
    conn = get_db()
    student = conn.execute("SELECT full_name FROM students WHERE id = ?", (child_id,)).fetchone()
    name = student['full_name'] if student else ''
    rows = conn.execute(
        "SELECT * FROM bilans_competences WHERE school_id = ? AND (student_id = ? OR (student_id IS NULL AND student_name = ?)) "
        "ORDER BY created_at DESC",
        (g.school_id, child_id, name),
    ).fetchall()
    return jsonify({'bilans': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/eleves/<int:child_id>/cahier')
@mobile_required
def child_cahier(child_id):
    if not _can_access_child(g.current_user, child_id):
        return jsonify({'error': 'Accès refusé.'}), 403
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM daily_reports WHERE student_id = ? AND school_id = ? ORDER BY report_date DESC LIMIT 30",
        (child_id, g.school_id),
    ).fetchall()
    return jsonify({'cahier': [dict(r) for r in rows]})


# ─────────────────────────── messages ───────────────────────────

def _message_payload(row):
    m = dict(row)
    is_mine = m.get('sender_role') == 'parent'
    return {
        'id': m.get('id'),
        'subject': m.get('subject'),
        'body': m.get('body'),
        'content': m.get('body'),
        'text': m.get('body'),
        'student_name': m.get('student_name'),
        'sender_role': m.get('sender_role'),
        'sender_name': m.get('sender_name') or ('Moi' if is_mine else 'École'),
        'parent_id': m.get('parent_id'),
        'parent_name': m.get('parent_name'),
        'author': 'parent' if is_mine else 'École',
        'is_mine': is_mine,
        'is_read': m.get('is_read'),
        'unread': int(m.get('is_read') or 0) == 0,
        'attachment_count': m.get('attachment_count') or 0,
        'created_at': m.get('created_at'),
    }


@api_mobile_bp.route('/api/mobile/messages')
@mobile_required
def messages_list():
    conn = get_db()
    user = g.current_user
    school_id = g.school_id
    base = """
        SELECT m.*, p.full_name AS parent_name,
          (SELECT COUNT(*) FROM message_attachments ma WHERE ma.message_id = m.id) AS attachment_count
        FROM messages m
        LEFT JOIN parents p ON p.id = m.parent_id
        WHERE m.school_id = ?
    """
    args = [school_id]
    role = user.get('role')
    if role == 'parent':
        pid = user.get('linked_parent_id')
        if not pid:
            return jsonify({'messages': []})
        base += " AND m.parent_id = ?"
        args.append(pid)
    elif not _is_admin(user):
        # Un employe n'a pas accès aux fils des parents : sa messagerie est
        # celle des employes (staff_messages).
        return jsonify({'messages': []})
    base += " ORDER BY m.created_at DESC"
    rows = conn.execute(base, args).fetchall()
    return jsonify({'messages': [_message_payload(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/messages', methods=['POST'])
@mobile_required
def messages_create():
    data = _json()
    conn = get_db()
    user = g.current_user
    subject = str(data.get('subject', '')).strip() or 'Sans objet'
    body = str(data.get('body', '')).strip()
    student_name = data.get('student_name') or None
    if user.get('role') == 'parent':
        pid = user.get('linked_parent_id')
        if not pid:
            return jsonify({'error': 'Compte parent invalide.'}), 400
        sender_role = 'parent'
    elif _is_admin(user):
        pid = data.get('parent_id') or data.get('thread_id')
        if not pid:
            return jsonify({'error': 'Destinataire (parent) manquant.'}), 400
        sender_role = 'admin'
    else:
        # Ni parent ni administration : interdiction d'ecrire dans le fil
        # d'un autre parent.
        return jsonify({'error': 'Accès refusé.'}), 403
    if not body and not subject:
        return jsonify({'error': 'Le message est vide.'}), 400
    cur = conn.execute(
        "INSERT INTO messages (school_id, parent_id, student_name, subject, body, sender_role, is_read, is_draft, archived, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, strftime('%Y-%m-%d %H:%M:%S', 'now'))",
        (g.school_id, pid, student_name, subject, body, sender_role),
    )
    conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid})


@api_mobile_bp.route('/api/mobile/messages/<int:message_id>')
@mobile_required
def messages_detail(message_id):
    conn = get_db()
    user = g.current_user
    row = conn.execute(
        """
        SELECT m.*, p.full_name AS parent_name
        FROM messages m LEFT JOIN parents p ON p.id = m.parent_id
        WHERE m.id = ? AND m.school_id = ?
        """,
        (message_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Message introuvable.'}), 404
    if not _can_access_parent_thread(user, row['parent_id']):
        return jsonify({'error': 'Accès refusé.'}), 403
    attachments = conn.execute(
        "SELECT * FROM message_attachments WHERE message_id = ? ORDER BY id",
        (message_id,),
    ).fetchall()
    payload = _message_payload(row)
    payload['attachments'] = [dict(a) for a in attachments]
    return jsonify(payload)


@api_mobile_bp.route('/api/mobile/messages/<int:message_id>', methods=['PATCH'])
@mobile_required
def messages_mark_read(message_id):
    conn = get_db()
    user = g.current_user
    row = conn.execute(
        "SELECT * FROM messages WHERE id = ? AND school_id = ?",
        (message_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Message introuvable.'}), 404
    if not _can_access_parent_thread(user, row['parent_id']):
        return jsonify({'error': 'Accès refusé.'}), 403
    conn.execute("UPDATE messages SET is_read = 1 WHERE id = ?", (message_id,))
    conn.commit()
    return jsonify({'ok': True})


@api_mobile_bp.route('/api/mobile/messages/<int:message_id>', methods=['DELETE'])
@mobile_required
def messages_delete(message_id):
    conn = get_db()
    user = g.current_user
    row = conn.execute(
        "SELECT * FROM messages WHERE id = ? AND school_id = ?",
        (message_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Message introuvable.'}), 404
    if not _can_access_parent_thread(user, row['parent_id']):
        return jsonify({'error': 'Accès refusé.'}), 403
    for att in conn.execute(
        "SELECT filename FROM message_attachments WHERE message_id = ?", (message_id,)
    ).fetchall():
        fp = Path(MESSAGES_FOLDER) / att['filename']
        if fp.is_file():
            try:
                fp.unlink()
            except OSError:
                pass
    conn.execute("DELETE FROM message_attachments WHERE message_id = ?", (message_id,))
    conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
    conn.commit()
    return jsonify({'ok': True})


@api_mobile_bp.route('/api/mobile/messages/<int:message_id>/attachments', methods=['POST'])
@mobile_required
def message_attachments(message_id):
    conn = get_db()
    user = g.current_user
    row = conn.execute(
        "SELECT * FROM messages WHERE id = ? AND school_id = ?",
        (message_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Message introuvable.'}), 404
    if not _can_access_parent_thread(user, row['parent_id']):
        return jsonify({'error': 'Accès refusé.'}), 403
    fichier = request.files.get('fichier')
    ok, err = validate_upload_file(fichier)
    if not ok:
        return jsonify({'error': err}), 400
    stored, orig = _save_upload(fichier, MESSAGES_FOLDER, 'att')
    if not stored:
        return jsonify({'error': 'Impossible d\'enregistrer le fichier.'}), 400
    ext = os.path.splitext(orig)[1].lower()
    size = os.path.getsize(os.path.join(MESSAGES_FOLDER, stored))
    cur = conn.execute(
        "INSERT INTO message_attachments (message_id, school_id, filename, original_name, file_size, file_type, uploaded_by, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%S', 'now'))",
        (message_id, g.school_id, stored, orig, size, ext, user['id']),
    )
    conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid})


@api_mobile_bp.route('/api/mobile/attachments/<int:att_id>/download')
@mobile_required
def attachment_download(att_id):
    conn = get_db()
    user = g.current_user
    row = conn.execute(
        "SELECT * FROM message_attachments WHERE id = ? AND school_id = ?",
        (att_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Fichier introuvable.'}), 404

    # La piece jointe herite du confidentialite du fil auquel elle est
    # rattachee : un parent ne telecharge que ses propres pieces, un employe
    # n'en telecharge aucune du cote parents.
    if row['message_id']:
        thread = conn.execute(
            "SELECT parent_id FROM messages WHERE id = ?", (row['message_id'],)
        ).fetchone()
        if not thread or not _can_access_parent_thread(user, thread['parent_id']):
            return jsonify({'error': 'Accès refusé.'}), 403
    elif row['staff_message_id']:
        thread = conn.execute(
            "SELECT staff_id FROM staff_messages WHERE id = ?", (row['staff_message_id'],)
        ).fetchone()
        if not thread or not _can_access_staff_thread(user, thread['staff_id']):
            return jsonify({'error': 'Accès refusé.'}), 403
    else:
        return jsonify({'error': 'Accès refusé.'}), 403

    path = os.path.join(MESSAGES_FOLDER, row['filename'])
    if not os.path.isfile(path):
        return jsonify({'error': 'Fichier introuvable.'}), 404
    return send_file(
        path,
        as_attachment=False,
        download_name=row['original_name'] or row['filename'],
        conditional=True,
    )


# ─────────────────────────── documents inscription ───────────────────────────

@api_mobile_bp.route('/api/mobile/documents-inscription')
@mobile_required
def documents_inscription():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM admission_dossiers WHERE school_id = ? ORDER BY order_index, document_name",
        (g.school_id,),
    ).fetchall()
    docs = []
    for r in rows:
        docs.append({
            'id': r['id'],
            'child_id': None,
            'title': r['document_name'],
            'type': r['category'] or 'General',
            'description': r['description'],
            'is_required': r['is_required'],
            'created_at': r['created_at'],
        })
    return jsonify({'documents': docs})


# ─────────────────────────── paiements ───────────────────────────

def _payment_status_fr(status):
    return {'pending': 'En attente', 'approved': 'Confirmée', 'rejected': 'Refusée'}.get(status or '', status)


@api_mobile_bp.route('/api/mobile/paiements')
@mobile_required
def paiements_list():
    conn = get_db()
    user = g.current_user
    school_id = g.school_id
    paiements = []
    requetes = []
    if user.get('role') == 'parent':
        pid = user.get('linked_parent_id')
        if pid:
            parent = conn.execute("SELECT full_name FROM parents WHERE id = ?", (pid,)).fetchone()
            kids = conn.execute(
                "SELECT full_name FROM students WHERE parent_id = ? AND school_id = ?",
                (pid, school_id),
            ).fetchall()
            names = set()
            if parent and parent['full_name']:
                names.add(parent['full_name'])
            for k in kids:
                if k['full_name']:
                    names.add(k['full_name'])
            seen = set()
            for name in names:
                for r in conn.execute(
                    "SELECT * FROM payments WHERE school_id = ? AND parent_name = ? ORDER BY payment_date DESC",
                    (school_id, name),
                ).fetchall():
                    if r['id'] not in seen:
                        seen.add(r['id'])
                        paiements.append(dict(r))
            paiements.sort(key=lambda p: p.get('payment_date') or '', reverse=True)
            requetes = [dict(r) for r in conn.execute(
                "SELECT * FROM payment_requests WHERE parent_id = ? AND school_id = ? ORDER BY created_at DESC",
                (pid, school_id),
            ).fetchall()]
    return jsonify({'paiements': paiements, 'requetes': requetes})


@api_mobile_bp.route('/api/mobile/paiements/effectuer', methods=['POST'])
@mobile_required
def paiement_effectuer():
    data = _json()
    user = g.current_user
    if user.get('role') != 'parent':
        return jsonify({'error': 'Réservé aux parents.'}), 403
    conn = get_db()
    pid = user.get('linked_parent_id')
    if not pid:
        return jsonify({'error': 'Compte parent invalide.'}), 400
    parent = conn.execute("SELECT full_name FROM parents WHERE id = ?", (pid,)).fetchone()
    parent_name = parent['full_name'] if parent else user['full_name']
    student_name = str(data.get('student_name', '')).strip()
    payment_type = str(data.get('payment_type', '')).strip()
    amount = data.get('amount')
    try:
        amount = int(float(amount))
    except (TypeError, ValueError):
        return jsonify({'error': 'Montant invalide.'}), 400
    payment_method = str(data.get('payment_method', 'wave')).strip() or 'wave'
    reference = f"PAY-{int(time.time())}-{secrets.token_hex(3).upper()}"
    cur = conn.execute(
        "INSERT INTO payment_requests (school_id, parent_id, parent_name, student_name, payment_type, payment_method, amount, reference, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', strftime('%Y-%m-%d %H:%M:%S', 'now'))",
        (g.school_id, pid, parent_name, student_name, payment_type, payment_method, amount, reference),
    )
    conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid, 'reference': reference})


@api_mobile_bp.route('/api/mobile/paiements/<int:pay_id>/recu')
@mobile_required
def paiement_recu(pay_id):
    conn = get_db()
    user = g.current_user
    row = conn.execute("SELECT * FROM payment_requests WHERE id = ? AND school_id = ?", (pay_id, g.school_id)).fetchone()
    kind = 'request'
    if not row:
        row = conn.execute("SELECT * FROM payments WHERE id = ? AND school_id = ?", (pay_id, g.school_id)).fetchone()
        kind = 'payment'
    if not row:
        return jsonify({'error': 'Paiement introuvable.'}), 404
    row = dict(row)
    if not _is_admin(user):
        if user.get('role') != 'parent':
            return jsonify({'error': 'Accès refusé.'}), 403
        parent_ok = False
        if kind == 'request' and row['parent_id'] == user.get('linked_parent_id'):
            parent_ok = True
        if kind == 'payment' and row.get('parent_name') == user.get('full_name'):
            parent_ok = True
        if not parent_ok:
            return jsonify({'error': 'Accès refusé.'}), 403
    payment = {
        'id': row['id'],
        'student_name': row.get('student_name'),
        'payment_type': row.get('payment_type') or row.get('type'),
        'amount': row.get('amount'),
        'payment_method': row.get('payment_method'),
        'payment_date': row.get('payment_date') or row.get('created_at'),
        'description': row.get('description'),
        'reference': row.get('reference'),
    }
    if kind == 'request':
        payment['status'] = _payment_status_fr(row['status'])
    return jsonify({'payment': payment})


# ─────────────────────────── échéanciers ───────────────────────────

_CATEGORY_LABELS = {
    'scolarite': 'Scolarité',
    'cantine': 'Cantine',
    'transport': 'Transport',
    'tenue': 'Tenues',
    'autres': 'Autres',
}


def _echeancier_for_student(conn, student):
    school_id = student.get('school_id') or 1
    enr = conn.execute(
        "SELECT * FROM student_enrollments WHERE student_id = ? AND school_id = ? "
        "ORDER BY annee_scolaire DESC, id DESC LIMIT 1",
        (student['id'], school_id),
    ).fetchone()
    data = {
        'student_id': student['id'],
        'student_name': student.get('full_name'),
        'class_name': student.get('class_name'),
        'annee_scolaire': None,
        'total': 0.0,
        'paid_total': 0.0,
        'reste': 0.0,
        'tarifs': [],
        'installments': [],
        'next_installment': None,
        'days_to_next': None,
        'has_enrollment': False,
    }
    if not enr:
        return data
    data['annee_scolaire'] = enr['annee_scolaire']
    data['class_name'] = enr['class_name'] or data['class_name']
    data['has_enrollment'] = True
    try:
        followup = billing.enrollment_followup(conn, enr['id'])
    except (TypeError, ValueError):
        followup = None
    if not followup:
        return data
    data['total'] = round(float(followup.get('total') or 0), 2)
    data['paid_total'] = round(float(followup.get('paid_total') or 0), 2)
    data['reste'] = round(float(followup.get('reste') or 0), 2)
    data['installments'] = followup.get('installments') or []
    data['next_installment'] = followup.get('next_installment')
    data['days_to_next'] = followup.get('days_to_next')
    data['tarifs'] = [
        {'category': key, 'label': _CATEGORY_LABELS.get(key, key), 'amount': round(float(value or 0), 2)}
        for key, value in (followup.get('tarifs') or {}).items()
        if float(value or 0) > 0
    ]
    return data


@api_mobile_bp.route('/api/mobile/echeanciers')
@mobile_required
def echeanciers_list():
    conn = get_db()
    user = g.current_user
    child_id = request.args.get('child_id', type=int)
    if child_id:
        if not _can_access_child(user, child_id):
            return jsonify({'error': 'Accès refusé.'}), 403
        students = [dict(r) for r in conn.execute(
            "SELECT * FROM students WHERE id = ? AND school_id = ?",
            (child_id, g.school_id),
        ).fetchall()]
    else:
        students = _child_children(user, conn)
    return jsonify({'echeanciers': [_echeancier_for_student(conn, s) for s in students]})


# ─────────────────────────── admissions ───────────────────────────

def _admission_schema_normal():
    return {
        'label': 'Inscription',
        'type': 'normal',
        'steps': [
            {
                'id': 1,
                'label': 'Enfant',
                'sections': [
                    {
                        'title': 'Informations sur l\'enfant',
                        'fields': [
                            {'name': 'student_name', 'label': 'Nom et prénom de l\'enfant', 'type': 'text', 'required': True},
                            {'name': 'class_name', 'label': 'Classe', 'type': 'choice', 'required': True, 'options': [
                                'Creche', 'Garderie', 'Petite Section', 'Moyenne Section', 'Grande Section',
                                'CP1', 'CP2', 'CE1', 'CE2', 'CM1', 'CM2', 'College', 'Education specialisee',
                            ]},
                            {'name': 'gender', 'label': 'Sexe', 'type': 'radio', 'options': ['Garçon', 'Fille']},
                            {'name': 'birth_date', 'label': 'Date de naissance', 'type': 'text', 'placeholder': 'AAAA-MM-JJ'},
                            {'name': 'languages', 'label': 'Langues parlées', 'type': 'text', 'placeholder': 'Ex: Français, Dioula'},
                            {'name': 'previous_school', 'label': 'École précédente', 'type': 'text'},
                            {'name': 'lives_with', 'label': 'L\'enfant vit avec', 'type': 'text'},
                            {'name': 'admission_date', 'label': 'Date d\'admission souhaitée', 'type': 'text', 'placeholder': 'AAAA-MM-JJ'},
                            {'name': 'attendance_days', 'label': 'Jours de présence', 'type': 'days', 'multiple': True},
                        ],
                    },
                ],
            },
            {
                'id': 2,
                'label': 'Père',
                'sections': [
                    {
                        'title': 'Informations sur le père',
                        'fields': [
                            {'name': 'father_name', 'label': 'Nom et prénoms du père', 'type': 'text'},
                            {'name': 'father_phone', 'label': 'Téléphone fixe', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'father_mobile', 'label': 'Téléphone mobile', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'father_email', 'label': 'Email', 'type': 'text', 'keyboard': 'email-address'},
                            {'name': 'father_address', 'label': 'Adresse', 'type': 'textarea'},
                            {'name': 'father_job', 'label': 'Profession', 'type': 'text'},
                            {'name': 'father_employer', 'label': 'Employeur', 'type': 'text'},
                            {'name': 'father_employer_phone', 'label': 'Téléphone employeur', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'father_spouse_name', 'label': 'Nom de l\'épouse', 'type': 'text'},
                        ],
                    },
                ],
            },
            {
                'id': 3,
                'label': 'Mère',
                'sections': [
                    {
                        'title': 'Informations sur la mère',
                        'fields': [
                            {'name': 'mother_married_name', 'label': 'Nom de famille (épouse)', 'type': 'text'},
                            {'name': 'mother_firstname', 'label': 'Prénoms', 'type': 'text'},
                            {'name': 'mother_maiden_name', 'label': 'Nom de jeune fille', 'type': 'text'},
                            {'name': 'mother_phone', 'label': 'Téléphone fixe', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'mother_mobile', 'label': 'Téléphone mobile', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'mother_email', 'label': 'Email', 'type': 'text', 'keyboard': 'email-address'},
                            {'name': 'mother_address', 'label': 'Adresse', 'type': 'textarea'},
                            {'name': 'mother_job', 'label': 'Profession', 'type': 'text'},
                            {'name': 'mother_employer', 'label': 'Employeur', 'type': 'text'},
                            {'name': 'mother_employer_phone', 'label': 'Téléphone employeur', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'mother_spouse_name', 'label': 'Nom de l\'époux', 'type': 'text'},
                        ],
                    },
                ],
            },
            {
                'id': 4,
                'label': 'Tuteur',
                'sections': [
                    {
                        'title': 'Tuteur / Personnes à contacter',
                        'fields': [
                            {'name': 'guardian_name', 'label': 'Nom du tuteur', 'type': 'text'},
                            {'name': 'guardian_phone', 'label': 'Téléphone', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'guardian_mobile', 'label': 'Mobile', 'type': 'text', 'keyboard': 'phone-pad'},
                            {'name': 'guardian_address', 'label': 'Adresse', 'type': 'textarea'},
                            {'name': 'guardian_job', 'label': 'Profession', 'type': 'text'},
                            {'name': 'authorized_persons', 'label': 'Personnes autorisées à venir chercher l\'enfant', 'type': 'textarea'},
                            {'name': 'emergency_contacts', 'label': 'Contacts d\'urgence', 'type': 'textarea'},
                            {'name': 'invoice_address', 'label': 'Adresse de facturation', 'type': 'textarea'},
                        ],
                    },
                ],
            },
            {
                'id': 5,
                'label': 'Santé',
                'sections': [
                    {
                        'title': 'Santé de l\'enfant',
                        'fields': [
                            {'name': 'medical_age', 'label': 'Âge', 'type': 'text'},
                            {'name': 'medical_height', 'label': 'Taille (cm)', 'type': 'text'},
                            {'name': 'medical_weight', 'label': 'Poids (kg)', 'type': 'text'},
                            {'name': 'vaccines_obligatory', 'label': 'Vaccins obligatoires à jour', 'type': 'yesno'},
                            {'name': 'vaccines_uptodate', 'label': 'Vaccins supplémentaires à jour', 'type': 'yesno'},
                            {'name': 'has_allergies', 'label': 'L\'enfant a-t-il des allergies ?', 'type': 'yesno',
                             'detail_field': 'allergies_details', 'detail_label': 'Précisez les allergies'},
                            {'name': 'has_health_problems', 'label': 'Problèmes de santé ?', 'type': 'yesno',
                             'detail_field': 'health_problems_details', 'detail_label': 'Précisez'},
                            {'name': 'has_medications', 'label': 'Traitement médical ?', 'type': 'yesno',
                             'detail_field': 'medications_details', 'detail_label': 'Précisez le traitement',
                             'detail_field2': 'medications_side_effects', 'detail_label2': 'Effets secondaires'},
                            {'name': 'has_medical_dispositions', 'label': 'Dispositions médicales particulières ?', 'type': 'yesno',
                             'detail_field': 'medical_dispositions_details', 'detail_label': 'Précisez'},
                            {'name': 'eats_well', 'label': 'Mange bien', 'type': 'yesno'},
                            {'name': 'preferred_foods', 'label': 'Aliments préférés', 'type': 'text'},
                            {'name': 'other_health_issues', 'label': 'Autres informations de santé', 'type': 'textarea'},
                            {'name': 'doctor_name', 'label': 'Médecin traitant', 'type': 'text'},
                            {'name': 'doctor_address', 'label': 'Adresse du médecin', 'type': 'text'},
                            {'name': 'doctor_phone', 'label': 'Téléphone du médecin', 'type': 'text', 'keyboard': 'phone-pad'},
                        ],
                    },
                ],
            },
            {
                'id': 6,
                'label': 'Autorisations',
                'sections': [
                    {
                        'title': 'Autorisations et documents',
                        'fields': [
                            {'name': 'consent_activities', 'label': 'J\'autorise mon enfant à participer aux activités scolaires', 'type': 'yesno', 'required': True},
                            {'name': 'consent_photos', 'label': 'J\'autorise la prise de photos lors des activités', 'type': 'yesno', 'required': True},
                            {'name': 'consent_emergency', 'label': 'J\'autorise les soins d\'urgence', 'type': 'yesno', 'required': True},
                            {'name': 'consent_commitment', 'label': 'Je m\'engage à respecter le règlement intérieur', 'type': 'yesno', 'required': True},
                            {'name': 'signature_date', 'label': 'Date de signature', 'type': 'text', 'placeholder': 'AAAA-MM-JJ', 'required': True},
                            {'name': 'documents', 'label': 'Documents à fournir', 'type': 'file', 'multiple': True,
                             'accept': 'image/*,.pdf,.doc,.docx', 'description': 'Extrait de naissance, carnet de santé, photos, ...'},
                        ],
                    },
                ],
            },
        ],
    }


def _admission_schema_specialise():
    normal = _admission_schema_normal()
    normal['label'] = 'Inscription spécialisée'
    normal['type'] = 'specialise'
    normal['steps'].insert(1, {
        'id': 2,
        'label': 'Handicap',
        'sections': [
            {
                'title': 'Informations sur le handicap / suivi',
                'fields': [
                    {'name': 'disability', 'label': 'Type de handicap', 'type': 'text', 'placeholder': 'Ex: auditif, visuel, moteur, troubles du langage'},
                    {'name': 'disability_details', 'label': 'Précisions', 'type': 'textarea'},
                    {'name': 'disability_professional', 'label': 'Professionnel de santé référent', 'type': 'text'},
                    {'name': 'disability_therapies', 'label': 'Thérapies / rééducations en cours', 'type': 'text'},
                    {'name': 'disability_needs', 'label': 'Besoins particuliers de l\'enfant', 'type': 'textarea'},
                    {'name': 'disability_schooling', 'label': 'Scolarité antérieure en structure spécialisée', 'type': 'yesno'},
                ],
            },
        ],
    })
    return normal


@api_mobile_bp.route('/api/mobile/admissions/schema')
@mobile_required
def admission_schema():
    form_type = str(request.args.get('type', 'normal'))
    if form_type == 'specialise':
        schema = _admission_schema_specialise()
    else:
        schema = _admission_schema_normal()
    return jsonify(schema)


@api_mobile_bp.route('/api/mobile/admissions')
@mobile_required
def admissions_list():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM admissions WHERE school_id = ? ORDER BY created_at DESC",
        (g.school_id,),
    ).fetchall()
    admissions = []
    for r in rows:
        a = dict(r)
        a['status'] = _payment_status_fr(a.get('status') or 'pending')
        admissions.append(a)
    return jsonify({'admissions': admissions})


@api_mobile_bp.route('/api/mobile/admissions', methods=['POST'])
@mobile_required
def admission_create():
    data = _json()
    conn = get_db()
    user = g.current_user
    columns = _admission_columns()
    known = {}
    extra = {}
    for key, value in data.items():
        if key in ('id', 'created_at', 'school_id'):
            continue
        if key in columns:
            if isinstance(value, list):
                value = ','.join(str(v) for v in value)
            known[key] = value
        else:
            extra[key] = value
    if not known.get('student_name'):
        known['student_name'] = user['full_name'] + ' (inscription)'
    if not known.get('class_name'):
        known['class_name'] = 'Non renseignée'
    known['type'] = data.get('type', 'normal')
    known['status'] = 'pending'
    if extra:
        known['specialise_data'] = json.dumps(extra, ensure_ascii=False)
    cols = list(known.keys())
    placeholders = ', '.join(['?'] * len(cols))
    cols_sql = ', '.join(cols)
    cur = conn.execute(
        f"INSERT INTO admissions (school_id, {cols_sql}) VALUES (?, {placeholders})",
        (g.school_id, *[known[c] for c in cols]),
    )
    conn.commit()
    return jsonify({'ok': True, 'admission_id': cur.lastrowid})


@api_mobile_bp.route('/api/mobile/admissions/<int:admission_id>/documents', methods=['POST'])
@mobile_required
def admission_documents_upload(admission_id):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM admissions WHERE id = ? AND school_id = ?",
        (admission_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Inscription introuvable.'}), 404
    fichier = request.files.get('fichier')
    ok, err = validate_upload_file(fichier)
    if not ok:
        return jsonify({'error': err}), 400
    os.makedirs(ADMISSION_DOCS_FOLDER, exist_ok=True)
    orig = os.path.basename(fichier.filename)
    ext = os.path.splitext(orig)[1].lower()
    stored = f"admission_{admission_id}_{int(time.time())}{ext}"
    fichier.save(os.path.join(ADMISSION_DOCS_FOLDER, stored))
    size = os.path.getsize(os.path.join(ADMISSION_DOCS_FOLDER, stored))
    cur = conn.execute(
        "INSERT INTO admission_files (admission_id, school_id, filename, original_name, file_size, file_type, category, uploaded_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'document', strftime('%Y-%m-%d %H:%M:%S', 'now'))",
        (admission_id, g.school_id, stored, orig, size, ext),
    )
    conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid})


# ─────────────────────────── personnel (employé) ───────────────────────────

def _linked_staff_id(user):
    return user.get('linked_staff_id')


@api_mobile_bp.route('/api/mobile/staff-documents')
@mobile_required
def staff_documents_list():
    conn = get_db()
    user = g.current_user
    sid = _linked_staff_id(user)
    if user.get('role') in ('superadmin', 'admin'):
        rows = conn.execute(
            "SELECT * FROM staff_documents WHERE school_id = ? AND is_archived = 0 AND is_current = 1 ORDER BY created_at DESC",
            (g.school_id,),
        ).fetchall()
    elif sid:
        rows = conn.execute(
            "SELECT * FROM staff_documents WHERE staff_id = ? AND school_id = ? AND is_archived = 0 AND is_current = 1 ORDER BY created_at DESC",
            (sid, g.school_id),
        ).fetchall()
    else:
        return jsonify([])
    result = []
    for r in rows:
        result.append({
            'id': r['id'],
            'title': r['original_name'] or r['file_name'],
            'doc_type': r['document_type'],
            'original_name': r['original_name'] or r['file_name'],
            'uploaded_at': r['created_at'],
        })
    return jsonify(result)


@api_mobile_bp.route('/api/mobile/staff-documents/<int:doc_id>/download')
def staff_document_download(doc_id):
    if not _is_valid_token():
        return jsonify({'error': 'Non autorisé. Veuillez vous connecter.'}), 401
    conn = get_db()
    row = conn.execute("SELECT * FROM staff_documents WHERE id = ?", (doc_id,)).fetchone()
    if not row:
        return jsonify({'error': 'Document introuvable.'}), 404
    path = _resolve_upload_path(row['file_path'])
    if not path:
        return jsonify({'error': 'Fichier introuvable.'}), 404
    return send_file(
        str(path),
        as_attachment=True,
        download_name=row['original_name'] or row['file_name'] or os.path.basename(str(path)),
        conditional=True,
    )


@api_mobile_bp.route('/api/mobile/staff-evaluations')
@mobile_required
def staff_evaluations_list():
    conn = get_db()
    user = g.current_user
    sid = _linked_staff_id(user)
    if user.get('role') in ('superadmin', 'admin'):
        rows = conn.execute(
            "SELECT * FROM staff_evaluations WHERE school_id = ? ORDER BY evaluation_date DESC",
            (g.school_id,),
        ).fetchall()
    elif sid:
        rows = conn.execute(
            "SELECT * FROM staff_evaluations WHERE staff_id = ? AND school_id = ? ORDER BY evaluation_date DESC",
            (sid, g.school_id),
        ).fetchall()
    else:
        return jsonify([])
    result = []
    for r in rows:
        e = dict(r)
        e['is_self_evaluation'] = 1
        if e.get('criteria_json') and isinstance(e['criteria_json'], str):
            try:
                e['criteria_json'] = json.loads(e['criteria_json'])
            except (TypeError, ValueError):
                pass
        result.append(e)
    return jsonify(result)


@api_mobile_bp.route('/api/mobile/staff-evaluations/<int:eval_id>')
@mobile_required
def staff_evaluation_detail(eval_id):
    conn = get_db()
    user = g.current_user
    row = conn.execute(
        "SELECT * FROM staff_evaluations WHERE id = ? AND school_id = ?",
        (eval_id, g.school_id),
    ).fetchone()
    if not row:
        return jsonify({'error': 'Évaluation introuvable.'}), 404
    e = dict(row)
    if e.get('criteria_json') and isinstance(e['criteria_json'], str):
        try:
            e['criteria_json'] = json.loads(e['criteria_json'])
        except (TypeError, ValueError):
            pass
    return jsonify(e)


CRITERIA_KEYS = [
    'maitrise_programmes', 'preparation_lecons', 'methodes_pedagogiques', 'differenciation',
    'evaluation_apprentissages', 'organisation_discipline', 'gestion_temps', 'climat_securisant',
    'prevention_conflits', 'respect_regles', 'relation_eleves', 'communication_parents',
    'travail_equipe', 'ethique_professionnelle', 'attitude_professionnelle',
    'connaissance_developpement', 'stimulation_langage', 'organisation_ludique', 'hygiene_securite',
    'enseignement_lecture', 'enseignement_mathematiques', 'suivi_progres', 'preparation_evaluations',
]


@api_mobile_bp.route('/api/mobile/staff-evaluations/self-evaluate', methods=['POST'])
@mobile_required
def staff_evaluation_self():
    data = _json()
    user = g.current_user
    sid = _linked_staff_id(user)
    if not sid:
        return jsonify({'error': 'Aucun dossier personnel associé.'}), 400
    conn = get_db()
    criteria = {}
    observations = {}
    total = 0
    count = 0
    for key in CRITERIA_KEYS:
        val = data.get(key)
        if isinstance(val, (int, float)) and 1 <= int(val) <= 5:
            criteria[key] = int(val)
            total += int(val)
            count += 1
        else:
            criteria[key] = 0
        obs_key = f'obs_{key}'
        if data.get(obs_key):
            observations[obs_key] = data.get(obs_key)
    if not count:
        return jsonify({'error': 'Aucun critère évalué.'}), 400
    avg = round(total / count, 1)
    total_score = f"{total}/{count * 5}"
    average_score = f"{avg}/5"
    if avg >= 4.5:
        appreciation = 'Excellent'
    elif avg >= 3.5:
        appreciation = 'Tres bon'
    elif avg >= 2.5:
        appreciation = 'Bon'
    elif avg >= 1.5:
        appreciation = 'Moyen'
    else:
        appreciation = 'Insuffisant'
    staff = conn.execute("SELECT full_name, department FROM staff WHERE id = ?", (sid,)).fetchone()
    evaluation_date = data.get('evaluation_date') or _today()
    plan = data.get('plan_developpement') or []
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except (TypeError, ValueError):
            plan = []
    recommendations = data.get('recommendations') or []
    if isinstance(recommendations, str):
        try:
            recommendations = json.loads(recommendations)
        except (TypeError, ValueError):
            recommendations = []
    signature = data.get('staff_signature') or (staff['full_name'] if staff else None)
    cur = conn.execute(
        """
        INSERT INTO staff_evaluations (
            school_id, staff_id, evaluation_date, competence_pedagogique, ponctualite,
            relation_parents, travail_equipe, average_score, appreciation, criteria_json,
            observations_json, total_score, cycle, classes, school_year, niveau_global,
            recommandation_autre, plan_developpement, staff_comments, strengths,
            improvement_areas, objectives, evaluator_signature, staff_signature,
            evaluator_date, staff_date, is_self_evaluation, created_at
        ) VALUES (?, ?, ?, 0, 0, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, strftime('%Y-%m-%d %H:%M:%S', 'now'))
        """,
        (
            g.school_id, sid, evaluation_date, average_score, appreciation,
            json.dumps(criteria, ensure_ascii=False), json.dumps(observations, ensure_ascii=False),
            total_score, data.get('cycle'), data.get('classes'), data.get('school_year'),
            data.get('niveau_global'), data.get('recommandation_autre'),
            json.dumps(plan, ensure_ascii=False), data.get('staff_comments'),
            data.get('strengths'), data.get('improvements'),
            json.dumps(recommendations, ensure_ascii=False), signature,
            data.get('staff_signature'), data.get('evaluator_date') or _today(), data.get('staff_date'),
        ),
    )
    conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid, 'total_score': total_score, 'average_score': average_score, 'appreciation': appreciation})


# ─────────────────────────── contenu ───────────────────────────

@api_mobile_bp.route('/api/mobile/notifications')
@mobile_required
def notifications_list():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM notifications WHERE school_id = ? ORDER BY created_at DESC LIMIT 50",
        (g.school_id,),
    ).fetchall()
    notifications = []
    for r in rows:
        msg = r['message'] or ''
        notifications.append({
            'id': r['id'],
            'title': r['type'] or 'info',
            'tag': r['type'] or 'info',
            'content': msg,
            'text': msg,
            'message': msg,
            'link': r['link'],
            'is_read': r['is_read'],
            'created_at': r['created_at'],
        })
    return jsonify({'notifications': notifications})


@api_mobile_bp.route('/api/mobile/activites')
@mobile_required
def activites_list():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM activities WHERE school_id = ? ORDER BY date DESC",
        (g.school_id,),
    ).fetchall()
    return jsonify({'activites': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/emploi-du-temps')
@mobile_required
def emploi_du_temps():
    conn = get_db()
    classe = request.args.get('classe', '').strip()
    if classe:
        rows = conn.execute(
            "SELECT * FROM planning WHERE school_id = ? AND class_name = ? ORDER BY day_of_week, time_start",
            (g.school_id, classe),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM planning WHERE school_id = ? ORDER BY day_of_week, time_start",
            (g.school_id,),
        ).fetchall()
    return jsonify({'planning': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/communications')
@mobile_required
def communications_list():
    conn = get_db()
    user = g.current_user
    rows = conn.execute(
        "SELECT * FROM communications WHERE school_id = ? ORDER BY created_at DESC",
        (g.school_id,),
    ).fetchall()
    communications = []
    for r in rows:
        if user.get('role') == 'parent':
            pid = user.get('linked_parent_id')
            target = r['target'] or 'all'
            if target not in ('all', 'parents') and (not r['parent_id'] or r['parent_id'] != pid):
                continue
        elif not _is_admin(user):
            # Une annonce ciblee sur un parent precis reste privee, meme pour un employe.
            if r['parent_id'] is not None or (r['target'] or 'all') not in ('all', 'parents'):
                continue
        communications.append({
            'id': r['id'],
            'title': r['title'],
            'content': r['content'],
            'created_at': r['created_at'],
            'author': r['author'] or 'École',
        })
    return jsonify({'communications': communications})


@api_mobile_bp.route('/api/mobile/galerie')
@mobile_required
def galerie_list():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM gallery WHERE school_id = ? ORDER BY id DESC",
        (g.school_id,),
    ).fetchall()
    return jsonify({'gallery': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/menus-cantine')
@mobile_required
def cantine_menus():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM cantine_menus WHERE school_id = ? ORDER BY menu_date DESC",
        (g.school_id,),
    ).fetchall()
    type_map = {
        'petit_dejeuner': 'petit-déjeuner',
        'dejeuner': 'déjeuner',
        'dîner': 'dîner',
        'diner': 'dîner',
        'gouter': 'goûter',
    }
    menus = []
    for r in rows:
        m = dict(r)
        m['menu_type'] = type_map.get((m.get('menu_type') or '').strip().lower(), m.get('menu_type'))
        date_val = (m.get('menu_date') or '')[:10]
        m['menu_date'] = date_val
        menus.append(m)
    return jsonify({'menus': menus})


@api_mobile_bp.route('/api/mobile/bibliotheque')
@mobile_required
def bibliotheque_list():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM books WHERE school_id = ? ORDER BY title",
        (g.school_id,),
    ).fetchall()
    return jsonify({'books': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/exercices')
@mobile_required
def exercices_list():
    conn = get_db()
    classe = request.args.get('classe', '').strip()
    if classe:
        rows = conn.execute(
            "SELECT * FROM exercices WHERE school_id = ? AND class_name = ? ORDER BY created_at DESC",
            (g.school_id, classe),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM exercices WHERE school_id = ? ORDER BY created_at DESC",
            (g.school_id,),
        ).fetchall()
    return jsonify({'exercices': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/tarifs')
@mobile_required
def tarifs_list():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM school_tariffs WHERE school_id = ? ORDER BY category, label",
        (g.school_id,),
    ).fetchall()
    return jsonify({'tarifs': [dict(r) for r in rows]})


@api_mobile_bp.route('/api/mobile/suggestions', methods=['POST'])
@mobile_required
def suggestion_create():
    data = _json()
    content = str(data.get('content', '')).strip()
    category = str(data.get('category', 'suggestion')).strip() or 'suggestion'
    if not content:
        return jsonify({'error': 'Le contenu est vide.'}), 400
    user = g.current_user
    parent_name = user['full_name']
    if user.get('linked_parent_id'):
        conn = get_db()
        p = conn.execute("SELECT full_name FROM parents WHERE id = ?", (user['linked_parent_id'],)).fetchone()
        if p and p['full_name']:
            parent_name = p['full_name']
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO suggestions (school_id, parent_name, category, content, status, author_role, created_at) "
        "VALUES (?, ?, ?, ?, 'new', 'parent', strftime('%Y-%m-%d %H:%M:%S', 'now'))",
        (g.school_id, parent_name, category, content),
    )
    conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid})


# ─────────────────────────── rendez-vous ───────────────────────────

@api_mobile_bp.route('/api/mobile/rendez-vous')
@mobile_required
def appointments_list():
    conn = get_db()
    user = g.current_user
    if user.get('role') == 'parent':
        pid = user.get('linked_parent_id')
        if not pid:
            return jsonify({'appointments': []})
        rows = conn.execute(
            "SELECT * FROM appointments WHERE parent_id = ? AND school_id = ? ORDER BY appointment_date DESC, time_slot",
            (pid, g.school_id),
        ).fetchall()
    elif _is_admin(user):
        rows = conn.execute(
            "SELECT * FROM appointments WHERE school_id = ? ORDER BY appointment_date DESC, time_slot",
            (g.school_id,),
        ).fetchall()
    else:
        # Un employe ne voit que les rendez-vous qui lui sont attribues. Ceux d'un
        # parent (motif medical, notes internes) restent prives.
        sid = user.get('linked_staff_id')
        if not sid:
            return jsonify({'appointments': []})
        rows = conn.execute(
            "SELECT * FROM appointments WHERE school_id = ? AND staff_id = ? "
            "ORDER BY appointment_date DESC, time_slot",
            (g.school_id, sid),
        ).fetchall()
    appointments = []
    for r in rows:
        a = dict(r)
        a['status'] = a.get('status') or 'pending'
        appointments.append(a)
    return jsonify({'appointments': appointments})


@api_mobile_bp.route('/api/mobile/rendez-vous', methods=['POST'])
@mobile_required
def appointment_create():
    data = _json()
    user = g.current_user
    if user.get('role') != 'parent':
        return jsonify({'error': 'Réservé aux parents.'}), 403
    pid = user.get('linked_parent_id')
    if not pid:
        return jsonify({'error': 'Compte parent invalide.'}), 400
    appointment_date = str(data.get('appointment_date', '')).strip()
    time_slot = str(data.get('time_slot', '')).strip()
    reason = str(data.get('reason', '')).strip()
    if not appointment_date or not time_slot or not reason:
        return jsonify({'error': 'Tous les champs sont requis.'}), 400
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO appointments (school_id, parent_id, student_name, appointment_date, time_slot, reason, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'pending', strftime('%Y-%m-%d %H:%M:%S', 'now'), strftime('%Y-%m-%d %H:%M:%S', 'now'))",
        (g.school_id, pid, data.get('student_name'), appointment_date, time_slot, reason),
    )
    conn.commit()
    return jsonify({'ok': True, 'id': cur.lastrowid})


# ─────────────────────────── divers ───────────────────────────

@api_mobile_bp.route('/api/mobile/unread-counts')
@mobile_required
def unread_counts():
    conn = get_db()
    user = g.current_user
    school_id = g.school_id
    if user.get('role') == 'parent':
        pid = user.get('linked_parent_id')
        if not pid:
            unread_messages = 0
            unread_appointments = 0
        else:
            unread_messages = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE parent_id = ? AND school_id = ? AND sender_role = 'admin' AND is_read = 0",
                (pid, school_id),
            ).fetchone()[0]
            unread_appointments = conn.execute(
                "SELECT COUNT(*) FROM appointments WHERE parent_id = ? AND school_id = ? AND is_read = 0 AND status IN ('confirmed','completed','cancelled')",
                (pid, school_id),
            ).fetchone()[0]
    elif user.get('role') in ('staff', 'employee'):
        sid = user.get('linked_staff_id')
        if not sid:
            unread_messages = 0
        else:
            unread_messages = conn.execute(
                "SELECT COUNT(*) FROM staff_messages WHERE staff_id = ? AND school_id = ? AND sender_role = 'admin' AND is_read = 0",
                (sid, school_id),
            ).fetchone()[0]
        unread_appointments = 0
    else:
        unread_messages = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND is_read = 0",
            (school_id,),
        ).fetchone()[0]
        unread_appointments = conn.execute(
            "SELECT COUNT(*) FROM appointments WHERE school_id = ? AND status = 'pending'",
            (school_id,),
        ).fetchone()[0]
    return jsonify({'unread_messages': unread_messages, 'unread_appointments': unread_appointments})


def _vapid_application_server_key():
    """Cle VAPID publique au format base64url attendu par PushManager.subscribe.

    La cle est stockee en PEM (SubjectPublicKeyInfo) ; le navigateur attend le
    point non compresse de la courbe P-256, en base64url sans padding.
    """
    import base64
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from app.push import get_vapid_public_key

    public_key = load_pem_public_key(get_vapid_public_key().encode())
    numbers = public_key.public_numbers()
    raw = b'\x04' + numbers.x.to_bytes(32, 'big') + numbers.y.to_bytes(32, 'big')
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


@api_mobile_bp.route('/api/mobile/push/key')
def push_key():
    try:
        return jsonify({'publicKey': _vapid_application_server_key()})
    except Exception:
        return jsonify({'error': 'Cle de notification indisponible.'}), 500


@api_mobile_bp.route('/api/mobile/push/subscribe', methods=['POST'])
@mobile_required
def push_subscribe():
    data = request.get_json(silent=True) or {}
    endpoint = (data.get('endpoint') or '').strip()
    if not endpoint:
        return jsonify({'error': 'endpoint requis'}), 400
    keys = data.get('keys') or {}
    p256dh = (keys.get('p256dh') or '').strip()
    auth = (keys.get('auth') or '').strip()
    if not p256dh or not auth:
        return jsonify({'error': 'cles de subscription manquantes'}), 400

    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO push_subscriptions (school_id, user_id, endpoint, p256dh_key, auth_key) "
        "VALUES (?, ?, ?, ?, ?)",
        (g.school_id or 1, g.current_user['id'], endpoint, p256dh, auth),
    )
    conn.commit()
    return jsonify({'ok': True})


@api_mobile_bp.route('/api/mobile/push/unsubscribe', methods=['POST'])
@mobile_required
def push_unsubscribe():
    data = request.get_json(silent=True) or {}
    endpoint = (data.get('endpoint') or '').strip()
    if not endpoint:
        return jsonify({'error': 'endpoint requis'}), 400

    conn = get_db()
    conn.execute(
        "DELETE FROM push_subscriptions WHERE endpoint = ? AND user_id = ?",
        (endpoint, g.current_user['id']),
    )
    conn.commit()
    return jsonify({'ok': True})
