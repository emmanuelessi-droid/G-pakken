from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.sms import send_sms, get_sms_settings
from helpers import notify_deletion

comms_bp = Blueprint('communications', __name__)

@comms_bp.route('/communications')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    comms = conn.execute("SELECT * FROM communications WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    parents = conn.execute("SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    sms_cfg = get_sms_settings(conn, school_id)
    sms_configured = bool(sms_cfg["api_key"])
    return render_template('communications/list.html',
        page_title='Communications',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        communications=[dict(c) for c in comms],
        parents=[dict(p) for p in parents],
        sms_configured=sms_configured,
    )

@comms_bp.route('/communications/add', methods=['POST'])
@login_required
def add():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    title = request.form.get('title', '').strip()
    content = request.form.get('content', '').strip()
    target = request.form.get('target', 'all').strip()
    parent_id = request.form.get('parent_id', '').strip()
    send_sms_flag = request.form.get('send_sms') == 'on'

    if target == 'specific' and parent_id:
        parent_id = int(parent_id)
    else:
        parent_id = None

    cursor = conn.execute(
        "INSERT INTO communications(school_id, title, content, author, target, parent_id) VALUES (?, ?, ?, ?, ?, ?)",
        (school_id, title, content, user['full_name'], target, parent_id),
    )
    comm_id = cursor.lastrowid

    if send_sms_flag:
        sms_cfg = get_sms_settings(conn, school_id)
        sent_ok = 0
        sent_total = 0
        if target == 'specific' and parent_id:
            p = conn.execute("SELECT id, full_name, phone FROM parents WHERE id = ?", (parent_id,)).fetchone()
            if p and p["phone"]:
                sent_total += 1
                ok, err = send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], p["phone"], f"{title}: {content}")
                if ok:
                    sent_ok += 1
        elif target == 'all':
            parents = conn.execute("SELECT id, phone FROM parents WHERE school_id = ?", (school_id,)).fetchall()
            for p in parents:
                if p["phone"]:
                    sent_total += 1
                    ok, err = send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], p["phone"], f"{title}: {content}")
                    if ok:
                        sent_ok += 1
        if sent_total > 0:
            conn.execute("UPDATE communications SET sent_sms = ? WHERE id = ?", (sent_ok, comm_id))
            flash(f'SMS envoye a {sent_ok}/{sent_total} parent(s).', 'success')
        else:
            flash('Aucun SMS envoye (parents sans numero).', 'warning')

    conn.commit()
    flash('Communication publiee.', 'success')
    return redirect(url_for('communications.index'))

@comms_bp.route('/communications/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM communications WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "une communication", url_for('communications.index'), session['user']['school_id'])
    conn.commit()
    flash('Communication supprimee.', 'success')
    return redirect(url_for('communications.index'))
