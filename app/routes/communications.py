from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.sms import send_sms, get_sms_settings
from helpers import notify_deletion

comms_bp = Blueprint('communications', __name__)

@comms_bp.route('/communications')
@login_required
@permission_required('communications.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    filter_type = request.args.get('filter', 'parent')
    if filter_type == 'all':
        comms = conn.execute("SELECT * FROM communications WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    elif filter_type == 'staff':
        comms = conn.execute("SELECT * FROM communications WHERE school_id = ? AND target_type = 'staff' ORDER BY created_at DESC", (school_id,)).fetchall()
    else:
        comms = conn.execute("SELECT * FROM communications WHERE school_id = ? AND (target_type = 'parent' OR target_type IS NULL) ORDER BY created_at DESC", (school_id,)).fetchall()
    parents = conn.execute("SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    staff_members = conn.execute("SELECT id, full_name, phone FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    sms_cfg = get_sms_settings(conn, school_id)
    sms_configured = bool(sms_cfg["api_key"])
    return render_template('communications/list.html',
        page_title='Communications',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        communications=[dict(c) for c in comms],
        parents=[dict(p) for p in parents],
        staff_members=[dict(s) for s in staff_members],
        sms_configured=sms_configured,
        active_filter=filter_type,
    )

@comms_bp.route('/communications/add', methods=['POST'])
@login_required
@permission_required('communications.manage')
def add():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    title = request.form.get('title', '').strip()
    content = request.form.get('content', '').strip()
    target_type = request.form.get('target_type', 'parent').strip()
    target = request.form.get('target', 'all').strip()
    parent_id = request.form.get('parent_id', '').strip()
    staff_id = request.form.get('staff_id', '').strip()
    send_sms_flag = request.form.get('send_sms') == 'on'

    final_parent_id = None
    final_staff_id = None
    if target_type == 'parent':
        if target == 'specific' and parent_id:
            final_parent_id = int(parent_id)
    elif target_type == 'staff':
        if target == 'specific' and staff_id:
            final_staff_id = int(staff_id)

    cursor = conn.execute(
        "INSERT INTO communications(school_id, title, content, author, target, parent_id, target_type, staff_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (school_id, title, content, user['full_name'], target, final_parent_id, target_type, final_staff_id),
    )
    comm_id = cursor.lastrowid

    if target_type == 'parent':
        if target == 'specific' and final_parent_id:
            conn.execute(
                "INSERT INTO messages (school_id, parent_id, subject, body, sender_role, is_draft, archived) VALUES (?, ?, ?, ?, 'admin', 0, 0)",
                (school_id, final_parent_id, title, content),
            )
        elif target == 'all':
            all_parents = conn.execute("SELECT id FROM parents WHERE school_id = ?", (school_id,)).fetchall()
            for p in all_parents:
                conn.execute(
                    "INSERT INTO messages (school_id, parent_id, subject, body, sender_role, is_draft, archived) VALUES (?, ?, ?, ?, 'admin', 0, 0)",
                    (school_id, p['id'], title, content),
                )
    elif target_type == 'staff':
        if target == 'specific' and final_staff_id:
            conn.execute(
                "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived) VALUES (?, ?, ?, ?, 'admin', 0, 0)",
                (school_id, final_staff_id, title, content),
            )
        elif target == 'all':
            all_staff = conn.execute("SELECT id FROM staff WHERE school_id = ?", (school_id,)).fetchall()
            for s in all_staff:
                conn.execute(
                    "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived) VALUES (?, ?, ?, ?, 'admin', 0, 0)",
                    (school_id, s['id'], title, content),
                )

    if send_sms_flag:
        sms_cfg = get_sms_settings(conn, school_id)
        sent_ok = 0
        sent_total = 0
        if target_type == 'parent':
            if target == 'specific' and final_parent_id:
                p = conn.execute("SELECT id, full_name, phone FROM parents WHERE id = ?", (final_parent_id,)).fetchone()
                if p and p["phone"]:
                    sent_total += 1
                    ok, _ = send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], p["phone"], f"{title}: {content}")
                    if ok:
                        sent_ok += 1
            elif target == 'all':
                parents = conn.execute("SELECT id, phone FROM parents WHERE school_id = ?", (school_id,)).fetchall()
                for p in parents:
                    if p["phone"]:
                        sent_total += 1
                        ok, _ = send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], p["phone"], f"{title}: {content}")
                        if ok:
                            sent_ok += 1
        elif target_type == 'staff':
            if target == 'specific' and final_staff_id:
                s = conn.execute("SELECT id, full_name, phone FROM staff WHERE id = ?", (final_staff_id,)).fetchone()
                if s and s["phone"]:
                    sent_total += 1
                    ok, _ = send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], s["phone"], f"{title}: {content}")
                    if ok:
                        sent_ok += 1
            elif target == 'all':
                staff_all = conn.execute("SELECT id, phone FROM staff WHERE school_id = ?", (school_id,)).fetchall()
                for s in staff_all:
                    if s["phone"]:
                        sent_total += 1
                        ok, _ = send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], s["phone"], f"{title}: {content}")
                        if ok:
                            sent_ok += 1
        if sent_total > 0:
            conn.execute("UPDATE communications SET sent_sms = ? WHERE id = ?", (sent_ok, comm_id))
            flash(f'SMS envoye a {sent_ok}/{sent_total} personne(s).', 'success')
        else:
            flash('Aucun SMS envoye (destinataires sans numero).', 'warning')

    conn.commit()
    flash('Communication publiee.', 'success')
    return redirect(url_for('communications.index'))

@comms_bp.route('/communications/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('communications.manage')
def delete(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM communications WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "une communication", url_for('communications.index'), session['user']['school_id'])
    conn.commit()
    flash('Communication supprimee.', 'success')
    return redirect(url_for('communications.index'))
