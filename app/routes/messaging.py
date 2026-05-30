from flask import Blueprint, render_template, session, redirect, url_for, flash, request
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from app.push import send_to_user

messaging_bp = Blueprint('messaging', __name__)

@messaging_bp.route('/messaging')
@login_required
def inbox():
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    conn = get_db()

    conversations = conn.execute("""
        SELECT m.id, m.parent_id, m.subject, m.body, m.sender_role, m.is_read, m.created_at,
               m.student_name, p.full_name as parent_name,
               (SELECT COUNT(*) FROM messages WHERE parent_id = m.parent_id AND school_id = ? AND sender_role = 'parent' AND is_read = 0) as unread
        FROM messages m
        JOIN parents p ON m.parent_id = p.id
        WHERE m.id IN (
            SELECT MAX(id) FROM messages WHERE school_id = ? GROUP BY parent_id, subject
        )
        ORDER BY m.created_at DESC
    """, (school_id, school_id)).fetchall()

    return render_template('messaging/inbox.html',
        page_title='Messagerie interne',
        user=user,
        settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        conversations=[dict(c) for c in conversations],
    )

@messaging_bp.route('/messaging/<int:parent_id>')
@login_required
def conversation(parent_id):
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    conn = get_db()

    parent = conn.execute("SELECT id, full_name, phone, email FROM parents WHERE id = ? AND school_id = ?", (parent_id, school_id)).fetchone()
    if not parent:
        flash('Parent introuvable.', 'error')
        return redirect(url_for('messaging.inbox'))

    conn.execute("UPDATE messages SET is_read = 1 WHERE parent_id = ? AND school_id = ? AND sender_role = 'parent'", (parent_id, school_id))
    conn.commit()

    messages = conn.execute("""
        SELECT * FROM messages WHERE parent_id = ? AND school_id = ? ORDER BY created_at ASC
    """, (parent_id, school_id)).fetchall()

    return render_template('messaging/conversation.html',
        page_title=f'Messages - {parent["full_name"]}',
        user=user,
        settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        parent=dict(parent),
        messages=[dict(m) for m in messages],
    )

@messaging_bp.route('/messaging/<int:parent_id>/reply', methods=['POST'])
@login_required
def reply(parent_id):
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    body = request.form.get('body', '').strip()
    subject = request.form.get('subject', '').strip()

    if not body or not subject:
        flash('Le message ne peut pas etre vide.', 'error')
        return redirect(url_for('messaging.conversation', parent_id=parent_id))

    conn = get_db()
    conn.execute("""
        INSERT INTO messages (school_id, parent_id, subject, body, sender_role)
        VALUES (?, ?, ?, ?, 'admin')
    """, (school_id, parent_id, subject, body))
    parent = conn.execute("SELECT full_name FROM parents WHERE id = ?", (parent_id,)).fetchone()
    parent_name = parent['full_name'] if parent else 'Un parent'
    msg = f"Nouvelle reponse de l'ecole a {parent_name}: {subject}"
    conn.execute(
        "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
        ('message', msg, '/parents-space/messages', school_id),
    )
    parent_users = conn.execute(
        "SELECT id FROM users WHERE linked_parent_id = ? AND school_id = ?",
        (parent_id, school_id),
    ).fetchall()
    for pu in parent_users:
        send_to_user(conn, pu['id'], "Nouveau message de l'ecole", subject, '/parents-space/messages')
    conn.commit()

    flash('Reponse envoyee.', 'success')
    return redirect(url_for('messaging.conversation', parent_id=parent_id))

@messaging_bp.route('/messaging/staff')
@login_required
def staff_inbox():
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    conn = get_db()

    conversations = conn.execute("""
        SELECT sm.id, sm.staff_id, sm.subject, sm.body, sm.sender_role, sm.is_read, sm.created_at,
               st.full_name as staff_name,
               (SELECT COUNT(*) FROM staff_messages WHERE staff_id = sm.staff_id AND school_id = ? AND sender_role = 'staff' AND is_read = 0) as unread
        FROM staff_messages sm
        JOIN staff st ON sm.staff_id = st.id
        WHERE sm.id IN (
            SELECT MAX(id) FROM staff_messages WHERE school_id = ? GROUP BY staff_id, subject
        )
        ORDER BY sm.created_at DESC
    """, (school_id, school_id)).fetchall()

    return render_template('messaging/staff_inbox.html',
        page_title='Messagerie personnel',
        user=user,
        settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        conversations=[dict(c) for c in conversations],
    )

@messaging_bp.route('/messaging/staff/<int:staff_id>')
@login_required
def staff_conversation(staff_id):
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    conn = get_db()

    member = conn.execute("SELECT id, full_name, phone, email FROM staff WHERE id = ? AND school_id = ?", (staff_id, school_id)).fetchone()
    if not member:
        flash('Membre du personnel introuvable.', 'error')
        return redirect(url_for('messaging.staff_inbox'))

    conn.execute("UPDATE staff_messages SET is_read = 1 WHERE staff_id = ? AND school_id = ? AND sender_role = 'staff'", (staff_id, school_id))
    conn.commit()

    messages = conn.execute("""
        SELECT * FROM staff_messages WHERE staff_id = ? AND school_id = ? ORDER BY created_at ASC
    """, (staff_id, school_id)).fetchall()

    return render_template('messaging/staff_conversation.html',
        page_title=f'Messages - {member["full_name"]}',
        user=user,
        settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        member=dict(member),
        messages=[dict(m) for m in messages],
    )

@messaging_bp.route('/messaging/staff/<int:staff_id>/reply', methods=['POST'])
@login_required
def staff_reply(staff_id):
    user = session['user']
    if user['role'] in ('parent', 'staff'):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))

    school_id = user['school_id']
    body = request.form.get('body', '').strip()
    subject = request.form.get('subject', '').strip()

    if not body or not subject:
        flash('Le message ne peut pas etre vide.', 'error')
        return redirect(url_for('messaging.staff_conversation', staff_id=staff_id))

    conn = get_db()
    conn.execute("""
        INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role)
        VALUES (?, ?, ?, ?, 'admin')
    """, (school_id, staff_id, subject, body))
    member = conn.execute("SELECT full_name FROM staff WHERE id = ?", (staff_id,)).fetchone()
    member_name = member['full_name'] if member else 'Un membre'
    msg = f"Nouvelle reponse de l'ecole a {member_name}: {subject}"
    conn.execute(
        "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
        ('message', msg, '/staff-space/messages', school_id),
    )
    staff_users = conn.execute(
        "SELECT id FROM users WHERE linked_staff_id = ? AND school_id = ?",
        (staff_id, school_id),
    ).fetchall()
    for su in staff_users:
        send_to_user(conn, su['id'], "Nouveau message de l'ecole", subject, '/staff-space/messages')
    conn.commit()

    flash('Reponse envoyee.', 'success')
    return redirect(url_for('messaging.staff_conversation', staff_id=staff_id))
