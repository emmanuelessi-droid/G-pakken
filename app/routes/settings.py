import os
import secrets
import string
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_file
from auth import hash_password
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.helpers import validate_password
from helpers import notify_deletion

settings_bp = Blueprint('settings', __name__)

@settings_bp.route('/settings', methods=['GET', 'POST'])
@login_required
@permission_required('settings.manage')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        action = request.form.get('action', '')

        if action == 'create_admin':
            username = request.form.get('username', '').strip()
            full_name = request.form.get('full_name', '').strip()
            password = request.form.get('password', '')
            if not username or not full_name or not password:
                flash('Tous les champs sont requis.', 'error')
                return redirect(url_for('settings.index'))
            pw_errors = validate_password(password)
            if pw_errors:
                flash('Mot de passe trop faible : ' + ', '.join(pw_errors), 'error')
                return redirect(url_for('settings.index'))
            existing = conn.execute(
                "SELECT id FROM users WHERE username = ? AND school_id = ?",
                (username, school_id),
            ).fetchone()
            if existing:
                flash('Ce nom d\'utilisateur est deja pris.', 'error')
                return redirect(url_for('settings.index'))
            conn.execute(
                "INSERT INTO users(school_id, username, full_name, password_hash, role) VALUES (?, ?, ?, ?, 'admin')",
                (school_id, username, full_name, hash_password(password)),
            )
            conn.commit()
            flash(f'Compte administrateur cree pour {full_name}.', 'success')
            return redirect(url_for('settings.index'))

        if action == 'reset_admin_password':
            user_id = request.form.get('user_id')
            admin_user = conn.execute(
                "SELECT id, username, full_name FROM users WHERE id = ? AND school_id = ? AND role IN ('admin','superadmin')",
                (user_id, school_id),
            ).fetchone()
            if not admin_user:
                flash('Utilisateur introuvable.', 'error')
                return redirect(url_for('settings.index'))
            new_password = ''.join(secrets.choice(string.ascii_letters + string.digits + "!@#$%^&*") for _ in range(12))
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (hash_password(new_password), user_id),
            )
            conn.commit()
            session['last_reset'] = {'name': admin_user['full_name'], 'username': admin_user['username'], 'password': new_password}
            flash(f'Nouveau mot de passe pour {admin_user["full_name"]}: {new_password}', 'success')
            return redirect(url_for('settings.index'))

        if action == 'delete_parent_account':
            parent_id = request.form.get('parent_id')
            conn.execute("DELETE FROM users WHERE linked_parent_id = ? AND school_id = ?", (parent_id, school_id))
            notify_deletion(conn, session['user'], "un compte parent", url_for('settings.index'), school_id)
            conn.commit()
            flash('Compte parent supprime.', 'success')
            return redirect(url_for('settings.index'))

        if action == 'delete_staff_account':
            staff_id = request.form.get('staff_id')
            conn.execute("DELETE FROM users WHERE linked_staff_id = ? AND school_id = ?", (staff_id, school_id))
            notify_deletion(conn, session['user'], "un compte personnel", url_for('settings.index'), school_id)
            conn.commit()
            flash('Compte personnel supprime.', 'success')
            return redirect(url_for('settings.index'))

        if action == 'reset_password':
            parent_id = request.form.get('parent_id')
            parent = conn.execute(
                "SELECT id, full_name FROM parents WHERE id = ? AND school_id = ?",
                (parent_id, school_id),
            ).fetchone()
            if not parent:
                flash('Parent introuvable.', 'error')
                return redirect(url_for('settings.index'))
            new_password = ''.join(secrets.choice(string.ascii_letters + string.digits + "!@#$%^&*") for _ in range(12))
            exists = conn.execute(
                "SELECT id, username FROM users WHERE linked_parent_id = ? AND school_id = ?",
                (parent_id, school_id),
            ).fetchone()
            username = exists['username'] if exists else parent['full_name'].lower().replace(' ', '.')[:20]
            if exists:
                conn.execute(
                    "UPDATE users SET password_hash = ? WHERE linked_parent_id = ? AND school_id = ?",
                    (hash_password(new_password), parent_id, school_id),
                )
            else:
                conn.execute(
                    "INSERT INTO users(school_id, username, full_name, password_hash, role, linked_parent_id) VALUES (?, ?, ?, ?, 'parent', ?)",
                    (school_id, username, parent['full_name'], hash_password(new_password), parent_id),
                )
            conn.commit()
            session['last_reset'] = {'name': parent['full_name'], 'username': username, 'password': new_password}
            flash(f'Nouveau mot de passe pour {parent["full_name"]}: {new_password}', 'success')
            return redirect(url_for('settings.index'))

        if action == 'reset_staff_password':
            staff_id = request.form.get('staff_id')
            staff_member = conn.execute(
                "SELECT id, full_name FROM staff WHERE id = ? AND school_id = ?",
                (staff_id, school_id),
            ).fetchone()
            if not staff_member:
                flash('Membre introuvable.', 'error')
                return redirect(url_for('settings.index'))
            new_password = ''.join(secrets.choice(string.ascii_letters + string.digits + "!@#$%^&*") for _ in range(12))
            exists = conn.execute(
                "SELECT id, username FROM users WHERE linked_staff_id = ? AND school_id = ?",
                (staff_id, school_id),
            ).fetchone()
            username = exists['username'] if exists else staff_member['full_name'].lower().replace(' ', '.')[:20]
            if exists:
                conn.execute(
                    "UPDATE users SET password_hash = ? WHERE linked_staff_id = ? AND school_id = ?",
                    (hash_password(new_password), staff_id, school_id),
                )
            else:
                conn.execute(
                    "INSERT INTO users(school_id, username, full_name, password_hash, role, linked_staff_id) VALUES (?, ?, ?, ?, 'staff', ?)",
                    (school_id, username, staff_member['full_name'], hash_password(new_password), staff_id),
                )
            conn.commit()
            session['last_reset'] = {'name': staff_member['full_name'], 'username': username, 'password': new_password}
            flash(f'Nouveau mot de passe pour {staff_member["full_name"]}: {new_password}', 'success')
            return redirect(url_for('settings.index'))

        if action == 'save_sms':
            for key in ['sms_api_key', 'sms_sender_id']:
                val = request.form.get(key, '').strip()
                conn.execute(
                    "INSERT OR REPLACE INTO settings(school_id, key, value) VALUES (?, ?, ?)",
                    (school_id, key, val),
                )
            conn.commit()
            flash('Parametres SMS enregistres.', 'success')
            return redirect(url_for('settings.index'))

        if action == 'save_presentation':
            for key in ['school_description', 'school_history', 'school_director_message', 'school_vision', 'school_missions', 'school_values']:
                val = request.form.get(key, '').strip()
                if val:
                    conn.execute(
                        "INSERT OR REPLACE INTO settings(school_id, key, value) VALUES (?, ?, ?)",
                        (school_id, key, val),
                    )
            conn.commit()
            flash('Presentation enregistree.', 'success')
            return redirect(url_for('settings.index'))

        if action == 'add_accreditation':
            conn.execute(
                "INSERT INTO school_accreditations(school_id, title, doc_type, issuing_authority, reference_number, issue_date, expiry_date, file_url, description, sort_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (school_id,
                 request.form.get('title', '').strip(),
                 request.form.get('doc_type', 'agrement'),
                 request.form.get('issuing_authority', '').strip() or None,
                 request.form.get('reference_number', '').strip() or None,
                 request.form.get('issue_date', '').strip() or None,
                 request.form.get('expiry_date', '').strip() or None,
                 request.form.get('file_url', '').strip() or None,
                 request.form.get('description', '').strip() or None,
                 int(request.form.get('sort_order', 0))),
            )
            conn.commit()
            flash('Document ajoute.', 'success')
            return redirect(url_for('settings.index'))

        if action == 'delete_accreditation':
            doc_id = request.form.get('doc_id')
            conn.execute("DELETE FROM school_accreditations WHERE id = ? AND school_id = ?", (doc_id, school_id))
            notify_deletion(conn, session['user'], "un agrement ou certificat", url_for('settings.index'), school_id)
            conn.commit()
            flash('Document supprime.', 'success')
            return redirect(url_for('settings.index'))

        for key in ['school_name', 'school_slogan', 'school_email', 'school_phone', 'school_address', 'school_year']:
            val = request.form.get(key, '').strip()
            if val:
                conn.execute(
                    "INSERT OR REPLACE INTO settings(school_id, key, value) VALUES (?, ?, ?)",
                    (school_id, key, val),
                )
        conn.commit()
        flash('Parametres enregistres.', 'success')
        return redirect(url_for('settings.index'))

    accreditations = [dict(r) for r in conn.execute(
        "SELECT * FROM school_accreditations WHERE school_id = ? ORDER BY sort_order, title", (school_id,)
    ).fetchall()]

    last_reset = session.pop('last_reset', None)

    today_str = date.today().strftime('%Y-%m-%d')
    return render_template('settings/index.html',
        page_title='Parametres',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        last_reset=last_reset,
        accreditations=accreditations,
        today=today_str,
    )

@settings_bp.route('/settings/import_accreditations/template')
@login_required
@permission_required('settings.view')
def import_accreditations_template():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Agrements"
    headers = ['titre', 'type', 'autorite', 'reference', 'date_delivrance', 'date_expiration', 'description', 'url_document']
    ws.append(headers)
    ws.append(['Agrément ministériel', 'agrement_ministeriel', 'Ministère de l\'Éducation', 'N° 2025/EDU-001', '2025-01-15', '2028-01-15', 'Enseignement primaire', ''])
    ws.append(['Certificat sécurité', 'certificat_securite', 'Commission de sécurité', 'N° SEC-2025-042', '2025-03-01', '2026-03-01', '', ''])
    ws.append(['Agrément municipal', 'agrement_municipal', 'Mairie de Cocody', 'N° 2025/M-089', '2025-02-10', '', '', ''])
    from io import BytesIO
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name='modele_import_agrements.xlsx', mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@settings_bp.route('/settings/import_accreditations', methods=['POST'])
@login_required
@permission_required('settings.manage')
def import_accreditations():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    file = request.files.get('file')
    if not file or not file.filename:
        flash('Veuillez sélectionner un fichier Excel.', 'error')
        return redirect(url_for('settings.index'))
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        flash('Format invalide. Utilisez un fichier .xlsx ou .xls.', 'error')
        return redirect(url_for('settings.index'))
    try:
        import openpyxl
        wb = openpyxl.load_workbook(file, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            flash('Le fichier est vide.', 'error')
            return redirect(url_for('settings.index'))
        header = [str(c).strip().lower() if c else '' for c in rows[0]]
        if 'titre' not in header:
            flash('Colonne "titre" requise dans le fichier.', 'error')
            return redirect(url_for('settings.index'))
        def col_idx(name):
            try: return header.index(name)
            except ValueError: return None
        valid_types = ['agrement', 'certificat', 'agrement_municipal', 'agrement_ministeriel', 'certificat_medical', 'certificat_securite', 'autre']
        imported = 0
        errors = []
        for i, row in enumerate(rows[1:], start=2):
            if not row or all(c is None or str(c).strip() == '' for c in row):
                continue
            try:
                title = str(row[col_idx('titre')]).strip() if col_idx('titre') is not None and row[col_idx('titre')] is not None else ''
                if not title:
                    errors.append(f'Ligne {i}: titre manquant')
                    continue
                doc_type = str(row[col_idx('type')]).strip().lower() if col_idx('type') is not None and row[col_idx('type')] is not None else 'agrement'
                if doc_type not in valid_types:
                    doc_type = 'autre'
                issuing = str(row[col_idx('autorite')]).strip() if col_idx('autorite') is not None and row[col_idx('autorite')] is not None else ''
                ref = str(row[col_idx('reference')]).strip() if col_idx('reference') is not None and row[col_idx('reference')] is not None else ''
                issue_date = str(row[col_idx('date_delivrance')]).strip() if col_idx('date_delivrance') is not None and row[col_idx('date_delivrance')] is not None else ''
                if issue_date and isinstance(row[col_idx('date_delivrance')], (int, float)):
                    from datetime import datetime as dt2, timedelta
                    issue_date = (dt2(1899, 12, 30) + timedelta(days=int(issue_date))).strftime('%Y-%m-%d')
                expiry = str(row[col_idx('date_expiration')]).strip() if col_idx('date_expiration') is not None and row[col_idx('date_expiration')] is not None else ''
                if expiry and isinstance(row[col_idx('date_expiration')], (int, float)):
                    from datetime import datetime as dt3, timedelta
                    expiry = (dt3(1899, 12, 30) + timedelta(days=int(expiry))).strftime('%Y-%m-%d')
                desc = str(row[col_idx('description')]).strip() if col_idx('description') is not None and row[col_idx('description')] is not None else ''
                url = str(row[col_idx('url_document')]).strip() if col_idx('url_document') is not None and row[col_idx('url_document')] is not None else ''
                conn.execute(
                    "INSERT INTO school_accreditations(school_id, title, doc_type, issuing_authority, reference_number, issue_date, expiry_date, file_url, description) VALUES (?,?,?,?,?,?,?,?,?)",
                    (school_id, title, doc_type, issuing or None, ref or None, issue_date or None, expiry or None, url or None, desc or None),
                )
                imported += 1
            except Exception as e:
                errors.append(f'Ligne {i}: {str(e)}')
        conn.commit()
        msg = f'{imported} document(s) importé(s) avec succès.'
        if errors:
            msg += f' {len(errors)} erreur(s): ' + '; '.join(errors[:5])
        flash(msg, 'success' if imported else 'error')
    except Exception as e:
        flash(f'Erreur de lecture : {str(e)}', 'error')
    return redirect(url_for('settings.index'))
