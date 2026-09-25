from flask import Blueprint, render_template, session, redirect, url_for, flash, request, send_from_directory, jsonify
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from app.push import send_to_user, send_to_school
from app.email_utils import send_email
from app.sms import send_sms, get_sms_settings
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta, date
import config
import os
import time
import logging

logger = logging.getLogger(__name__)

MESSAGES_FOLDER = str(config.UPLOADS_DIR / 'messages')

messaging_bp = Blueprint('messaging', __name__)

LIASON_CATEGORIES = {
    'cantine': 'Cantine',
    'sommeil': 'Sommeil',
    'participation': 'Participation',
    'tenue': 'Tenue',
    'sante': 'Sante',
    'general': 'General',
}


# ───────────────────────── helpers ─────────────────────────

def _blocked(user):
    return user['role'] in ('parent', 'staff')


def _audit(conn, school_id, user, action, details):
    try:
        conn.execute(
            "INSERT INTO communication_audit(school_id, user_id, user_name, action, details) VALUES (?, ?, ?, ?, ?)",
            (school_id, user['id'], user['full_name'], action, details),
        )
    except Exception as e:
        logger.warning("audit failed: %s", e)


def _attach_file(request, conn, school_id, user, message_id=None, staff_message_id=None, communication_id=None):
    fichier = request.files.get('fichier')
    if fichier and fichier.filename:
        from app.helpers import validate_upload_file
        ok, err = validate_upload_file(fichier)
        if not ok:
            flash(err, 'error')
            return False
        os.makedirs(MESSAGES_FOLDER, exist_ok=True)
        original_name = secure_filename(fichier.filename) or fichier.filename
        ext = os.path.splitext(original_name)[1].lower()
        filename = secure_filename(f"att_{int(time.time() * 1000)}_{message_id or staff_message_id or communication_id or 0}{ext}")
        fichier.save(os.path.join(MESSAGES_FOLDER, filename))
        try:
            size = os.path.getsize(os.path.join(MESSAGES_FOLDER, filename))
        except Exception:
            size = 0
        conn.execute(
            """INSERT INTO message_attachments(message_id, staff_message_id, communication_id, school_id, filename, original_name, file_size, file_type, uploaded_by)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (message_id, staff_message_id, communication_id, school_id, filename, original_name, size, ext, user['id']),
        )
        return True
    return False


def _send_notif(conn, school_id, type_, message, link):
    conn.execute(
        "INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)",
        (type_, message, link, school_id),
    )


def _notify_parents(conn, school_id, parent_ids, title, body, link, do_email=False, do_sms=False, subject=''):
    parent_ids = [p for p in parent_ids if p]
    if not parent_ids:
        return 0
    placeholders = ','.join('?' * len(parent_ids))
    users = conn.execute(
        "SELECT id FROM users WHERE linked_parent_id IN ({}) AND school_id = ?".format(placeholders),
        (*parent_ids, school_id),
    ).fetchall()
    for u in users:
        send_to_user(conn, u['id'], "Nouveau message de l'ecole", subject or title, link)
    if do_email or do_sms:
        rows = conn.execute(
            "SELECT id, email, phone FROM parents WHERE id IN ({}) AND school_id = ?".format(placeholders),
            (*parent_ids, school_id),
        ).fetchall()
        for p in rows:
            if do_email and p['email']:
                send_email(p['email'], subject or title, f"<p>{body}</p>")
            if do_sms and p['phone']:
                sms_cfg = get_sms_settings(conn, school_id)
                send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], p["phone"], f"{subject or title}: {body}")
    return len(users)


def _notify_staff(conn, school_id, staff_ids, title, body, link, do_email=False, do_sms=False, subject=''):
    staff_ids = [s for s in staff_ids if s]
    if not staff_ids:
        return 0
    placeholders = ','.join('?' * len(staff_ids))
    users = conn.execute(
        "SELECT id FROM users WHERE linked_staff_id IN ({}) AND school_id = ?".format(placeholders),
        (*staff_ids, school_id),
    ).fetchall()
    for u in users:
        send_to_user(conn, u['id'], "Nouveau message de l'ecole", subject or title, link)
    if do_email or do_sms:
        rows = conn.execute(
            "SELECT id, email, phone FROM staff WHERE id IN ({}) AND school_id = ?".format(placeholders),
            (*staff_ids, school_id),
        ).fetchall()
        for s in rows:
            if do_email and s['email']:
                send_email(s['email'], subject or title, f"<p>{body}</p>")
            if do_sms and s['phone']:
                sms_cfg = get_sms_settings(conn, school_id)
                send_sms(sms_cfg["api_key"], "", sms_cfg["sender_id"], s["phone"], f"{subject or title}: {body}")
    return len(users)


def _settings_flags(conn, school_id):
    settings = fetch_settings(school_id)
    return {
        'email': settings.get('comm_email') == '1',
        'sms': settings.get('comm_sms') == '1',
        'translate': settings.get('comm_translate') == '1',
        'receipts': settings.get('comm_read_receipts') == '1',
    }


def _parent_conversations(conn, school_id, archived=0):
    return conn.execute("""
        SELECT p.id as parent_id, p.full_name as parent_name, p.phone, p.email,
               (SELECT m2.subject FROM messages m2 WHERE m2.parent_id = m.parent_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as subject,
               (SELECT m2.body FROM messages m2 WHERE m2.parent_id = m.parent_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as body,
               (SELECT m2.sender_role FROM messages m2 WHERE m2.parent_id = m.parent_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as sender_role,
               (SELECT m2.created_at FROM messages m2 WHERE m2.parent_id = m.parent_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as created_at,
               (SELECT COUNT(*) FROM messages m WHERE m.parent_id = p.id AND m.school_id = ?
                      AND m.is_draft = 0 AND m.archived = ? AND m.student_id IS NULL) as total,
               (SELECT COUNT(*) FROM messages m WHERE m.parent_id = p.id AND m.school_id = ?
                      AND m.sender_role = 'parent' AND m.is_read = 0 AND m.student_id IS NULL AND m.archived = ?) as unread
        FROM messages m
        JOIN parents p ON m.parent_id = p.id
        WHERE m.school_id = ? AND m.is_draft = 0 AND m.archived = ? AND m.student_id IS NULL
        GROUP BY m.parent_id
        ORDER BY created_at DESC
    """, (school_id, archived, school_id, archived, school_id, archived, school_id, archived,
          school_id, archived, school_id, archived, school_id, archived)).fetchall()


def _staff_conversations(conn, school_id, archived=0):
    return conn.execute("""
        SELECT st.id as staff_id, st.full_name as staff_name, st.phone, st.email, st.position,
               (SELECT m2.subject FROM staff_messages m2 WHERE m2.staff_id = sm.staff_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as subject,
               (SELECT m2.body FROM staff_messages m2 WHERE m2.staff_id = sm.staff_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as body,
               (SELECT m2.sender_role FROM staff_messages m2 WHERE m2.staff_id = sm.staff_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as sender_role,
               (SELECT m2.created_at FROM staff_messages m2 WHERE m2.staff_id = sm.staff_id AND m2.school_id = ?
                     AND m2.is_draft = 0 AND m2.archived = ? ORDER BY m2.id DESC LIMIT 1) as created_at,
               (SELECT COUNT(*) FROM staff_messages m WHERE m.staff_id = st.id AND m.school_id = ?
                      AND m.is_draft = 0 AND m.archived = ?) as total,
               (SELECT COUNT(*) FROM staff_messages m WHERE m.staff_id = st.id AND m.school_id = ?
                      AND m.sender_role = 'staff' AND m.is_read = 0 AND m.archived = ?) as unread
        FROM staff_messages sm
        JOIN staff st ON sm.staff_id = st.id
        WHERE sm.school_id = ? AND sm.is_draft = 0 AND sm.archived = ?
        GROUP BY sm.staff_id
        ORDER BY created_at DESC
    """, (school_id, archived, school_id, archived, school_id, archived, school_id, archived,
          school_id, archived, school_id, archived, school_id, archived)).fetchall()


# ───────────────────────── centre: reception / tableaux ─────────────────────────

@messaging_bp.route('/messaging')
@login_required
@permission_required('messaging_parents.view')
def inbox():
    user = session['user']
    if _blocked(user):
        flash('Acces reserve a l\'administration.', 'error')
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    parents = _parent_conversations(conn, school_id, 0)
    team = _staff_conversations(conn, school_id, 0)
    unread_ann = conn.execute(
        "SELECT COUNT(*) FROM communications WHERE school_id = ? AND target_type = 'parent'",
        (school_id,),
    ).fetchone()[0]
    unread_parent = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND is_read = 0",
        (school_id,),
    ).fetchone()[0]
    tab = request.args.get('tab', 'parents' if parents else 'team')
    if tab not in ('parents', 'team'):
        tab = 'parents'
    all_parents = conn.execute("SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    all_staff = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('messaging/inbox.html',
        page_title='Boite de reception',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        parents=[dict(c) for c in parents],
        team=[dict(c) for c in team],
        unread_ann=unread_ann,
        unread_parent=unread_parent,
        all_parents=[dict(p) for p in all_parents],
        all_staff=[dict(s) for s in all_staff],
        active_tab=tab,
        active_page='inbox',
    )


@messaging_bp.route('/messaging/inbox')
@login_required
@permission_required('messaging_parents.view')
def inbox_alias():
    return inbox()


@messaging_bp.route('/messaging/parents')
@login_required
@permission_required('messaging_parents.view')
def parents_list():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    parents = _parent_conversations(conn, user['school_id'], 0)
    team = _staff_conversations(conn, user['school_id'], 0)
    unread_parent = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND is_read = 0",
        (user['school_id'],),
    ).fetchone()[0]
    all_parents = conn.execute("SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name", (user['school_id'],)).fetchall()
    all_staff = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name", (user['school_id'],)).fetchall()
    return render_template('messaging/inbox.html',
        page_title='Conversations parents',
        user=user, settings=fetch_settings(user['school_id']),
        initials=get_user_initials(user['full_name']),
        parents=[dict(c) for c in parents],
        team=[dict(c) for c in team],
        unread_parent=unread_parent,
        all_parents=[dict(p) for p in all_parents],
        all_staff=[dict(s) for s in all_staff],
        active_tab='parents',
        active_page='parents',
    )


@messaging_bp.route('/messaging/team')
@login_required
@permission_required('messaging_staff.view')
def team_list():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    parents = _parent_conversations(conn, user['school_id'], 0)
    team = _staff_conversations(conn, user['school_id'], 0)
    unread_parent = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND is_read = 0",
        (user['school_id'],),
    ).fetchone()[0]
    all_parents = conn.execute("SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name", (user['school_id'],)).fetchall()
    all_staff = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name", (user['school_id'],)).fetchall()
    return render_template('messaging/inbox.html',
        page_title='Conversations personnel',
        user=user, settings=fetch_settings(user['school_id']),
        initials=get_user_initials(user['full_name']),
        parents=[dict(c) for c in parents],
        team=[dict(c) for c in team],
        unread_parent=unread_parent,
        all_parents=[dict(p) for p in all_parents],
        all_staff=[dict(s) for s in all_staff],
        active_tab='team',
        active_page='team',
    )


@messaging_bp.route('/messaging/dashboard')
@login_required
@permission_required('messaging.dashboard')
def dashboard():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    today = date.today().strftime('%Y-%m-%d')

    sent_today = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'admin' AND is_draft = 0 AND created_at LIKE ?",
        (school_id, today + '%'),
    ).fetchone()[0]
    sent_today += conn.execute(
        "SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND sender_role = 'admin' AND is_draft = 0 AND created_at LIKE ?",
        (school_id, today + '%'),
    ).fetchone()[0]

    unread_parent = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND is_read = 0",
        (school_id,),
    ).fetchone()[0]
    unread_staff = conn.execute(
        "SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND sender_role = 'staff' AND is_read = 0",
        (school_id,),
    ).fetchone()[0]

    parent_total = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND is_draft = 0 AND student_id IS NULL",
        (school_id,),
    ).fetchone()[0]
    staff_total = conn.execute(
        "SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND is_draft = 0",
        (school_id,),
    ).fetchone()[0]
    child_total = conn.execute(
        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND is_draft = 0 AND student_id IS NOT NULL",
        (school_id,),
    ).fetchone()[0]

    # Avg response time (minutes) for last 30 days parent messages
    avg_response = None
    rows = conn.execute(
        """SELECT p.id, p.created_at AS pc, MIN(a.created_at) AS ac
           FROM messages p
           LEFT JOIN messages a ON a.parent_id = p.parent_id AND a.school_id = p.school_id
                AND a.sender_role = 'admin' AND a.created_at > p.created_at
           WHERE p.school_id = ? AND p.sender_role = 'parent' AND p.created_at >= ?
           GROUP BY p.id""",
        (school_id, (date.today() - timedelta(days=30)).strftime('%Y-%m-%d')),
    ).fetchall()
    diffs = []
    for r in rows:
        if r['ac']:
            try:
                pc = datetime.strptime(r['pc'], '%Y-%m-%d %H:%M:%S')
                ac = datetime.strptime(r['ac'], '%Y-%m-%d %H:%M:%S')
                diffs.append((ac - pc).total_seconds() / 60)
            except Exception:
                pass
    if diffs:
        avg_response = round(sum(diffs) / len(diffs))

    # Most active parents / staff
    active_parents = conn.execute(
        """SELECT p.full_name, p.id, COUNT(*) as n FROM messages m JOIN parents p ON m.parent_id = p.id
           WHERE m.school_id = ? AND m.student_id IS NULL AND m.is_draft = 0
           GROUP BY m.parent_id ORDER BY n DESC LIMIT 5""",
        (school_id,),
    ).fetchall()
    active_staff = conn.execute(
        """SELECT st.full_name, st.id, COUNT(*) as n FROM staff_messages sm JOIN staff st ON sm.staff_id = st.id
           WHERE sm.school_id = ? AND sm.is_draft = 0
           GROUP BY sm.staff_id ORDER BY n DESC LIMIT 5""",
        (school_id,),
    ).fetchall()

    # 14-day chart
    labels, parent_series, staff_series, admin_series = [], [], [], []
    for i in range(13, -1, -1):
        d = (date.today() - timedelta(days=i)).strftime('%Y-%m-%d')
        labels.append(d)
        parent_series.append(conn.execute(
            "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND created_at LIKE ?",
            (school_id, d + '%'),
        ).fetchone()[0])
        staff_series.append(conn.execute(
            "SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND sender_role = 'staff' AND created_at LIKE ?",
            (school_id, d + '%'),
        ).fetchone()[0])
        admin_series.append(conn.execute(
            "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'admin' AND created_at LIKE ?",
            (school_id, d + '%'),
        ).fetchone()[0] + conn.execute(
            "SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND sender_role = 'admin' AND created_at LIKE ?",
            (school_id, d + '%'),
        ).fetchone()[0])

    # Recent activity (last 10 messages, either side)
    recent = []
    for r in conn.execute(
        "SELECT 'parent' as kind, id, parent_id as rid, subject, body, sender_role, is_read, created_at, student_id FROM messages WHERE school_id = ? AND is_draft = 0 AND student_id IS NULL ORDER BY id DESC LIMIT 5",
        (school_id,),
    ).fetchall():
        row = dict(r)
        p = conn.execute("SELECT full_name FROM parents WHERE id = ?", (row['rid'],)).fetchone()
        row['name'] = p['full_name'] if p else 'Parent'
        recent.append(row)
    for r in conn.execute(
        "SELECT 'staff' as kind, id, staff_id as rid, subject, body, sender_role, is_read, created_at, NULL as student_id FROM staff_messages WHERE school_id = ? AND is_draft = 0 ORDER BY id DESC LIMIT 5",
        (school_id,),
    ).fetchall():
        row = dict(r)
        s = conn.execute("SELECT full_name FROM staff WHERE id = ?", (row['rid'],)).fetchone()
        row['name'] = s['full_name'] if s else 'Employe'
        recent.append(row)
    recent.sort(key=lambda r: r['created_at'], reverse=True)
    recent = recent[:10]

    audit = conn.execute(
        "SELECT * FROM communication_audit WHERE school_id = ? ORDER BY id DESC LIMIT 12",
        (school_id,),
    ).fetchall()

    return render_template('messaging/dashboard.html',
        page_title='Centre de communication',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        sent_today=sent_today,
        unread_parent=unread_parent,
        unread_staff=unread_staff,
        parent_total=parent_total,
        staff_total=staff_total,
        child_total=child_total,
        avg_response=avg_response,
        active_parents=[dict(p) for p in active_parents],
        active_staff=[dict(s) for s in active_staff],
        labels=labels, parent_series=parent_series, staff_series=staff_series, admin_series=admin_series,
        recent=[dict(r) for r in recent],
        audit=[dict(a) for a in audit],
        active_page='dashboard',
    )


@messaging_bp.route('/messaging/sent')
@login_required
@permission_required('messaging_parents.view')
def sent():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    parent_sent = conn.execute(
        """SELECT m.*, p.full_name as recipient FROM messages m JOIN parents p ON m.parent_id = p.id
           WHERE m.school_id = ? AND m.sender_role = 'admin' AND m.is_draft = 0 AND m.student_id IS NULL
           ORDER BY m.id DESC LIMIT 100""",
        (school_id,),
    ).fetchall()
    staff_sent = conn.execute(
        """SELECT m.*, st.full_name as recipient FROM staff_messages m JOIN staff st ON m.staff_id = st.id
           WHERE m.school_id = ? AND m.sender_role = 'admin' AND m.is_draft = 0
           ORDER BY m.id DESC LIMIT 100""",
        (school_id,),
    ).fetchall()
    return render_template('messaging/sent.html',
        page_title='Messages envoyes',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        parent_sent=[dict(m) for m in parent_sent],
        staff_sent=[dict(m) for m in staff_sent],
        active_page='sent',
    )


@messaging_bp.route('/messaging/drafts')
@login_required
@permission_required('messaging_parents.view')
def drafts():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    parent_drafts = conn.execute(
        """SELECT m.*, p.full_name as recipient FROM messages m JOIN parents p ON m.parent_id = p.id
           WHERE m.school_id = ? AND m.is_draft = 1 ORDER BY m.id DESC""",
        (school_id,),
    ).fetchall()
    staff_drafts = conn.execute(
        """SELECT m.*, st.full_name as recipient FROM staff_messages m JOIN staff st ON m.staff_id = st.id
           WHERE m.school_id = ? AND m.is_draft = 1 ORDER BY m.id DESC""",
        (school_id,),
    ).fetchall()
    parents = conn.execute("SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    team = conn.execute("SELECT id, full_name, position FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('messaging/drafts.html',
        page_title='Brouillons',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        parent_drafts=[dict(d) for d in parent_drafts],
        staff_drafts=[dict(d) for d in staff_drafts],
        parents=[dict(p) for p in parents],
        team=[dict(t) for t in team],
        active_page='drafts',
    )


@messaging_bp.route('/messaging/archives')
@login_required
@permission_required('messaging_parents.view')
def archives():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    parents = _parent_conversations(conn, school_id, 1)
    team = _staff_conversations(conn, school_id, 1)
    return render_template('messaging/archives.html',
        page_title='Archives',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        parents=[dict(c) for c in parents],
        team=[dict(c) for c in team],
        active_page='archives',
    )


# ───────────────────────── compose / brouillons ─────────────────────────

@messaging_bp.route('/messaging/compose', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def compose():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    recipient_type = request.form.get('recipient_type', 'parent')
    subject = request.form.get('subject', '').strip()
    body = request.form.get('body', '').strip()
    action = request.form.get('action', 'send')
    flags = _settings_flags(conn, school_id)

    if not subject or not body:
        flash('Sujet et message sont requis.', 'error')
        return redirect(request.referrer or url_for('messaging.inbox'))

    is_draft = 1 if action == 'draft' else 0
    msg_id = None

    if recipient_type == 'staff':
        staff_id = request.form.get('staff_id', '').strip()
        if not staff_id:
            flash('Selectionnez un membre du personnel.', 'error')
            return redirect(request.referrer or url_for('messaging.inbox'))
        cur = conn.execute(
            "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived, sender_user_id, author_name) VALUES (?, ?, ?, ?, 'admin', ?, 0, ?, ?)",
            (school_id, int(staff_id), subject, body, is_draft, user['id'], user['full_name']),
        )
        msg_id = cur.lastrowid
        _attach_file(request, conn, school_id, user, staff_message_id=msg_id)
        if not is_draft:
            member = conn.execute("SELECT full_name FROM staff WHERE id = ?", (int(staff_id),)).fetchone()
            _send_notif(conn, school_id, 'message',
                        f"Nouveau message de l'ecole a {member['full_name'] if member else 'un employe'}: {subject}",
                        '/staff-space/messages')
            _notify_staff(conn, school_id, [int(staff_id)], subject, body, '/staff-space/messages',
                          do_email=flags['email'], do_sms=flags['sms'], subject=subject)
            _audit(conn, school_id, user, 'envoyer_message', f"Message au personnel {staff_id}: {subject}")
    else:
        parent_id = request.form.get('parent_id', '').strip()
        if not parent_id:
            flash('Selectionnez un parent.', 'error')
            return redirect(request.referrer or url_for('messaging.inbox'))
        cur = conn.execute(
            "INSERT INTO messages (school_id, parent_id, subject, body, sender_role, is_draft, archived, sender_user_id, author_name) VALUES (?, ?, ?, ?, 'admin', ?, 0, ?, ?)",
            (school_id, int(parent_id), subject, body, is_draft, user['id'], user['full_name']),
        )
        msg_id = cur.lastrowid
        _attach_file(request, conn, school_id, user, message_id=msg_id)
        if not is_draft:
            parent = conn.execute("SELECT full_name FROM parents WHERE id = ?", (int(parent_id),)).fetchone()
            _send_notif(conn, school_id, 'message',
                        f"Nouveau message de l'ecole a {parent['full_name'] if parent else 'un parent'}: {subject}",
                        '/parents-space/messages')
            _notify_parents(conn, school_id, [int(parent_id)], subject, body, '/parents-space/messages',
                            do_email=flags['email'], do_sms=flags['sms'], subject=subject)
            _audit(conn, school_id, user, 'envoyer_message', f"Message au parent {parent_id}: {subject}")

    conn.commit()
    if is_draft:
        flash('Brouillon sauvegarde.', 'success')
        return redirect(url_for('messaging.drafts'))
    flash('Message envoye.', 'success')
    return redirect(url_for('messaging.sent'))


@messaging_bp.route('/messaging/drafts/<int:draft_id>/send', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def send_draft(draft_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    flags = _settings_flags(conn, school_id)
    kind = request.form.get('kind', 'parent')

    m = conn.execute("SELECT * FROM messages WHERE id = ? AND school_id = ? AND is_draft = 1", (draft_id, school_id)).fetchone()
    if m and kind == 'parent':
        conn.execute("UPDATE messages SET is_draft = 0 WHERE id = ?", (draft_id,))
        parent = conn.execute("SELECT full_name FROM parents WHERE id = ?", (m['parent_id'],)).fetchone()
        _send_notif(conn, school_id, 'message',
                    f"Nouveau message de l'ecole a {parent['full_name'] if parent else 'un parent'}: {m['subject']}",
                    '/parents-space/messages')
        _notify_parents(conn, school_id, [m['parent_id']], m['subject'], m['body'], '/parents-space/messages',
                        do_email=flags['email'], do_sms=flags['sms'], subject=m['subject'])
        _audit(conn, school_id, user, 'envoyer_brouillon', f"Brouillon envoyé au parent {m['parent_id']}: {m['subject']}")
    else:
        sm = conn.execute("SELECT * FROM staff_messages WHERE id = ? AND school_id = ? AND is_draft = 1", (draft_id, school_id)).fetchone()
        if sm:
            conn.execute("UPDATE staff_messages SET is_draft = 0 WHERE id = ?", (draft_id,))
            member = conn.execute("SELECT full_name FROM staff WHERE id = ?", (sm['staff_id'],)).fetchone()
            _send_notif(conn, school_id, 'message',
                        f"Nouveau message de l'ecole a {member['full_name'] if member else 'un employe'}: {sm['subject']}",
                        '/staff-space/messages')
            _notify_staff(conn, school_id, [sm['staff_id']], sm['subject'], sm['body'], '/staff-space/messages',
                          do_email=flags['email'], do_sms=flags['sms'], subject=sm['subject'])
            _audit(conn, school_id, user, 'envoyer_brouillon', f"Brouillon envoyé au personnel {sm['staff_id']}: {sm['subject']}")
        else:
            flash('Brouillon introuvable.', 'error')
            return redirect(url_for('messaging.drafts'))
    conn.commit()
    flash('Brouillon envoye.', 'success')
    return redirect(url_for('messaging.drafts'))


@messaging_bp.route('/messaging/drafts/<int:draft_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def delete_draft(draft_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    kind = request.form.get('kind', 'parent')
    if kind == 'staff':
        conn.execute("DELETE FROM staff_messages WHERE id = ? AND school_id = ? AND is_draft = 1", (draft_id, user['school_id']))
    else:
        conn.execute("DELETE FROM messages WHERE id = ? AND school_id = ? AND is_draft = 1", (draft_id, user['school_id']))
    conn.commit()
    flash('Brouillon supprime.', 'success')
    return redirect(url_for('messaging.drafts'))


# ───────────────────────── conversations parents ─────────────────────────

@messaging_bp.route('/messaging/parents/<int:parent_id>')
@login_required
@permission_required('messaging_parents.view')
def parent_conversation(parent_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()

    parent = conn.execute("SELECT id, full_name, phone, email FROM parents WHERE id = ? AND school_id = ?", (parent_id, school_id)).fetchone()
    if not parent:
        flash('Parent introuvable.', 'error')
        return redirect(url_for('messaging.inbox'))

    conn.execute("UPDATE messages SET is_read = 1, read_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE parent_id = ? AND school_id = ? AND sender_role = 'parent'", (parent_id, school_id))
    conn.commit()

    messages = conn.execute(
        "SELECT * FROM messages WHERE parent_id = ? AND school_id = ? AND is_draft = 0 AND student_id IS NULL ORDER BY created_at ASC, id ASC",
        (parent_id, school_id),
    ).fetchall()

    msg_ids = [m['id'] for m in messages]
    attachments = {}
    if msg_ids:
        for row in conn.execute(
            "SELECT * FROM message_attachments WHERE message_id IN ({})".format(','.join('?' * len(msg_ids))),
            msg_ids,
        ).fetchall():
            attachments.setdefault(row['message_id'], []).append(dict(row))

    last_subject = messages[-1]['subject'] if messages else 'Message'
    students = conn.execute("SELECT id, full_name, class_name FROM students WHERE parent_id = ? ORDER BY full_name", (parent_id,)).fetchall()

    return render_template('messaging/conversation.html',
        page_title=f'Messages - {parent["full_name"]}',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        parent=dict(parent),
        messages=[dict(m) for m in messages],
        attachments=attachments,
        last_subject=last_subject,
        students=[dict(s) for s in students],
        active_page='inbox',
    )


@messaging_bp.route('/messaging/parents/<int:parent_id>/reply', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def parent_reply(parent_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    body = request.form.get('body', '').strip()
    subject = request.form.get('subject', '').strip()
    action = request.form.get('action', 'send')
    flags = _settings_flags(conn, school_id)

    if not body:
        flash('Le message ne peut pas etre vide.', 'error')
        return redirect(url_for('messaging.parent_conversation', parent_id=parent_id))

    last = conn.execute(
        "SELECT subject FROM messages WHERE parent_id = ? AND school_id = ? ORDER BY id DESC LIMIT 1",
        (parent_id, school_id),
    ).fetchone()
    subject = subject or (f"Re: {last['subject']}" if last else 'Message')
    is_draft = 1 if action == 'draft' else 0

    cur = conn.execute(
        "INSERT INTO messages (school_id, parent_id, subject, body, sender_role, is_draft, archived, sender_user_id, author_name) VALUES (?, ?, ?, ?, 'admin', ?, 0, ?, ?)",
        (school_id, parent_id, subject, body, is_draft, user['id'], user['full_name']),
    )
    msg_id = cur.lastrowid
    _attach_file(request, conn, school_id, user, message_id=msg_id)

    if not is_draft:
        parent = conn.execute("SELECT full_name FROM parents WHERE id = ?", (parent_id,)).fetchone()
        parent_name = parent['full_name'] if parent else 'Un parent'
        _send_notif(conn, school_id, 'message',
                    f"Nouvelle reponse de l'ecole a {parent_name}: {subject}", '/parents-space/messages')
        _notify_parents(conn, school_id, [parent_id], subject, body, '/parents-space/messages',
                        do_email=flags['email'], do_sms=flags['sms'], subject=subject)
        _audit(conn, school_id, user, 'repondre_parent', f"Reponse a {parent_name}: {subject}")
    conn.commit()

    if is_draft:
        flash('Brouillon sauvegarde.', 'success')
        return redirect(url_for('messaging.drafts'))
    flash('Reponse envoyee.', 'success')
    return redirect(url_for('messaging.parent_conversation', parent_id=parent_id))


@messaging_bp.route('/messaging/parents/<int:parent_id>/archive', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def archive_conversation(parent_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    conn.execute("UPDATE messages SET archived = 1 WHERE parent_id = ? AND school_id = ? AND is_draft = 0", (parent_id, user['school_id']))
    _audit(conn, user['school_id'], user, 'archiver_conversation', f"Conversation parent {parent_id} archivee")
    conn.commit()
    flash('Conversation archivee.', 'success')
    return redirect(url_for('messaging.inbox'))


@messaging_bp.route('/messaging/parents/<int:parent_id>/restore', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def restore_conversation(parent_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    conn.execute("UPDATE messages SET archived = 0 WHERE parent_id = ? AND school_id = ?", (parent_id, user['school_id']))
    conn.commit()
    flash('Conversation restauree.', 'success')
    return redirect(url_for('messaging.archives'))


@messaging_bp.route('/messaging/parents/<int:parent_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def delete_conversation(parent_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    rows = conn.execute("SELECT id FROM messages WHERE parent_id = ? AND school_id = ?", (parent_id, user['school_id'])).fetchall()
    ids = [r['id'] for r in rows]
    if ids:
        conn.execute("DELETE FROM message_attachments WHERE message_id IN ({})".format(','.join('?' * len(ids))), ids)
    conn.execute("DELETE FROM messages WHERE parent_id = ? AND school_id = ?", (parent_id, user['school_id']))
    _audit(conn, user['school_id'], user, 'supprimer_conversation', f"Conversation parent {parent_id} supprimee")
    conn.commit()
    flash('Conversation supprimee.', 'success')
    return redirect(url_for('messaging.inbox'))


# ───────────────────────── conversations personnel ─────────────────────────

@messaging_bp.route('/messaging/team/<int:staff_id>')
@login_required
@permission_required('messaging_staff.view')
def staff_conversation(staff_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()

    member = conn.execute("SELECT id, full_name, phone, email, position FROM staff WHERE id = ? AND school_id = ?", (staff_id, school_id)).fetchone()
    if not member:
        flash('Membre du personnel introuvable.', 'error')
        return redirect(url_for('messaging.team_list'))

    conn.execute("UPDATE staff_messages SET is_read = 1, read_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE staff_id = ? AND school_id = ? AND sender_role = 'staff'", (staff_id, school_id))
    conn.commit()

    messages = conn.execute(
        "SELECT * FROM staff_messages WHERE staff_id = ? AND school_id = ? AND is_draft = 0 ORDER BY created_at ASC, id ASC",
        (staff_id, school_id),
    ).fetchall()

    msg_ids = [m['id'] for m in messages]
    attachments = {}
    if msg_ids:
        for row in conn.execute(
            "SELECT * FROM message_attachments WHERE staff_message_id IN ({})".format(','.join('?' * len(msg_ids))),
            msg_ids,
        ).fetchall():
            attachments.setdefault(row['staff_message_id'], []).append(dict(row))

    last_subject = messages[-1]['subject'] if messages else 'Message'

    return render_template('messaging/team_conversation.html',
        page_title=f'Messages - {member["full_name"]}',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        member=dict(member),
        messages=[dict(m) for m in messages],
        attachments=attachments,
        last_subject=last_subject,
        active_page='team',
    )


@messaging_bp.route('/messaging/team/<int:staff_id>/reply', methods=['POST'])
@login_required
@permission_required('messaging_staff.manage')
def staff_reply(staff_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    body = request.form.get('body', '').strip()
    subject = request.form.get('subject', '').strip()
    action = request.form.get('action', 'send')
    flags = _settings_flags(conn, school_id)

    if not body:
        flash('Le message ne peut pas etre vide.', 'error')
        return redirect(url_for('messaging.staff_conversation', staff_id=staff_id))

    last = conn.execute(
        "SELECT subject FROM staff_messages WHERE staff_id = ? AND school_id = ? ORDER BY id DESC LIMIT 1",
        (staff_id, school_id),
    ).fetchone()
    subject = subject or (f"Re: {last['subject']}" if last else 'Message')
    is_draft = 1 if action == 'draft' else 0

    cur = conn.execute(
        "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived, sender_user_id, author_name) VALUES (?, ?, ?, ?, 'admin', ?, 0, ?, ?)",
        (school_id, staff_id, subject, body, is_draft, user['id'], user['full_name']),
    )
    msg_id = cur.lastrowid
    _attach_file(request, conn, school_id, user, staff_message_id=msg_id)

    if not is_draft:
        member = conn.execute("SELECT full_name FROM staff WHERE id = ?", (staff_id,)).fetchone()
        member_name = member['full_name'] if member else 'Un membre'
        _send_notif(conn, school_id, 'message',
                    f"Nouvelle reponse de l'ecole a {member_name}: {subject}", '/staff-space/messages')
        _notify_staff(conn, school_id, [staff_id], subject, body, '/staff-space/messages',
                      do_email=flags['email'], do_sms=flags['sms'], subject=subject)
        _audit(conn, school_id, user, 'repondre_personnel', f"Reponse a {member_name}: {subject}")
    conn.commit()

    if is_draft:
        flash('Brouillon sauvegarde.', 'success')
        return redirect(url_for('messaging.drafts'))
    flash('Reponse envoyee.', 'success')
    return redirect(url_for('messaging.staff_conversation', staff_id=staff_id))


@messaging_bp.route('/messaging/team/<int:staff_id>/archive', methods=['POST'])
@login_required
@permission_required('messaging_staff.manage')
def archive_staff_conversation(staff_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    conn.execute("UPDATE staff_messages SET archived = 1 WHERE staff_id = ? AND school_id = ? AND is_draft = 0", (staff_id, user['school_id']))
    _audit(conn, user['school_id'], user, 'archiver_conversation', f"Conversation personnel {staff_id} archivee")
    conn.commit()
    flash('Conversation archivee.', 'success')
    return redirect(url_for('messaging.team_list'))


@messaging_bp.route('/messaging/team/<int:staff_id>/restore', methods=['POST'])
@login_required
@permission_required('messaging_staff.manage')
def restore_staff_conversation(staff_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    conn.execute("UPDATE staff_messages SET archived = 0 WHERE staff_id = ? AND school_id = ?", (staff_id, user['school_id']))
    conn.commit()
    flash('Conversation restauree.', 'success')
    return redirect(url_for('messaging.archives'))


@messaging_bp.route('/messaging/team/<int:staff_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging_staff.manage')
def delete_staff_conversation(staff_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    rows = conn.execute("SELECT id FROM staff_messages WHERE staff_id = ? AND school_id = ?", (staff_id, user['school_id'])).fetchall()
    ids = [r['id'] for r in rows]
    if ids:
        conn.execute("DELETE FROM message_attachments WHERE staff_message_id IN ({})".format(','.join('?' * len(ids))), ids)
    conn.execute("DELETE FROM staff_messages WHERE staff_id = ? AND school_id = ?", (staff_id, user['school_id']))
    _audit(conn, user['school_id'], user, 'supprimer_conversation', f"Conversation personnel {staff_id} supprimee")
    conn.commit()
    flash('Conversation supprimee.', 'success')
    return redirect(url_for('messaging.team_list'))


# ───────────────────────── cahier de liaison (par enfant) ─────────────────────────

@messaging_bp.route('/messaging/children')
@login_required
@permission_required('messaging.children')
def children():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    rows = conn.execute(
        """SELECT s.id, s.full_name, s.class_name, s.photo_url, p.full_name as parent_name, p.id as parent_id,
                  (SELECT m2.body FROM messages m2 WHERE m2.student_id = s.id AND m2.school_id = ? AND m2.is_draft = 0 ORDER BY m2.id DESC LIMIT 1) as last_note,
                  (SELECT m2.category FROM messages m2 WHERE m2.student_id = s.id AND m2.school_id = ? AND m2.is_draft = 0 ORDER BY m2.id DESC LIMIT 1) as last_category,
                  (SELECT m2.created_at FROM messages m2 WHERE m2.student_id = s.id AND m2.school_id = ? AND m2.is_draft = 0 ORDER BY m2.id DESC LIMIT 1) as last_at,
                  (SELECT COUNT(*) FROM messages m3 WHERE m3.student_id = s.id AND m3.school_id = ? AND m3.is_draft = 0) as notes_count,
                  (SELECT COUNT(*) FROM messages m4 WHERE m4.student_id = s.id AND m4.school_id = ? AND m4.is_draft = 0 AND m4.sender_role = 'parent' AND m4.is_read = 0) as unread
           FROM students s JOIN parents p ON s.parent_id = p.id
           WHERE s.school_id = ? ORDER BY s.full_name""",
        (school_id, school_id, school_id, school_id, school_id, school_id),
    ).fetchall()
    return render_template('messaging/children.html',
        page_title='Cahier de liaison',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        children=[dict(r) for r in rows],
        categories=LIASON_CATEGORIES,
        active_page='children',
    )


@messaging_bp.route('/messaging/children/<int:student_id>')
@login_required
@permission_required('messaging.children')
def child_thread(student_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()

    student = conn.execute(
        "SELECT s.*, p.full_name as parent_name, p.id as parent_id, p.phone, p.email FROM students s JOIN parents p ON s.parent_id = p.id WHERE s.id = ? AND s.school_id = ?",
        (student_id, school_id),
    ).fetchone()
    if not student:
        flash('Enfant introuvable.', 'error')
        return redirect(url_for('messaging.children'))

    conn.execute("UPDATE messages SET is_read = 1, read_at = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE student_id = ? AND school_id = ? AND sender_role = 'parent'", (student_id, school_id))
    conn.commit()

    messages = conn.execute(
        "SELECT * FROM messages WHERE student_id = ? AND school_id = ? AND is_draft = 0 ORDER BY created_at ASC, id ASC",
        (student_id, school_id),
    ).fetchall()
    msg_ids = [m['id'] for m in messages]
    attachments = {}
    if msg_ids:
        for row in conn.execute(
            "SELECT * FROM message_attachments WHERE message_id IN ({})".format(','.join('?' * len(msg_ids))),
            msg_ids,
        ).fetchall():
            attachments.setdefault(row['message_id'], []).append(dict(row))

    return render_template('messaging/child_thread.html',
        page_title=f'Cahier de liaison - {student["full_name"]}',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        student=dict(student),
        messages=[dict(m) for m in messages],
        attachments=attachments,
        categories=LIASON_CATEGORIES,
        active_page='children',
    )


@messaging_bp.route('/messaging/children/<int:student_id>/note', methods=['POST'])
@login_required
@permission_required('messaging.children')
def child_note(student_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    student = conn.execute(
        "SELECT s.*, p.full_name as parent_name, p.id as parent_id, p.email, p.phone FROM students s JOIN parents p ON s.parent_id = p.id WHERE s.id = ? AND s.school_id = ?",
        (student_id, school_id),
    ).fetchone()
    if not student:
        flash('Enfant introuvable.', 'error')
        return redirect(url_for('messaging.children'))

    body = request.form.get('body', '').strip()
    category = request.form.get('category', 'general')
    if category not in LIASON_CATEGORIES:
        category = 'general'
    if not body:
        flash('La note ne peut pas etre vide.', 'error')
        return redirect(url_for('messaging.child_thread', student_id=student_id))

    subject = f"Cahier de liaison - {student['full_name']} ({LIASON_CATEGORIES[category]})"
    cur = conn.execute(
        """INSERT INTO messages (school_id, parent_id, student_id, student_name, category, subject, body, sender_role, is_draft, archived, sender_user_id, author_name)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'admin', 0, 0, ?, ?)""",
        (school_id, student['parent_id'], student_id, student['full_name'], category, subject, body, user['id'], user['full_name']),
    )
    msg_id = cur.lastrowid
    _attach_file(request, conn, school_id, user, message_id=msg_id)

    _send_notif(conn, school_id, 'message',
                f"Cahier de liaison - {student['full_name']}: {LIASON_CATEGORIES[category]}",
                '/parents-space/messages')
    flags = _settings_flags(conn, school_id)
    _notify_parents(conn, school_id, [student['parent_id']], subject, body, '/parents-space/messages',
                    do_email=flags['email'], do_sms=flags['sms'], subject=subject)
    _audit(conn, school_id, user, 'cahier_liaison', f"Note {category} pour {student['full_name']}")
    conn.commit()
    flash('Note publiee dans le cahier de liaison.', 'success')
    return redirect(url_for('messaging.child_thread', student_id=student_id))


# ───────────────────────── annonces generales ─────────────────────────

@messaging_bp.route('/messaging/announcements')
@login_required
@permission_required('messaging.announcements')
def announcements():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    comms = conn.execute("SELECT * FROM communications WHERE school_id = ? ORDER BY created_at DESC", (school_id,)).fetchall()
    parents = conn.execute("SELECT id, full_name, phone FROM parents WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    staff_members = conn.execute("SELECT id, full_name FROM staff WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    classes = conn.execute("SELECT DISTINCT class_name FROM students WHERE school_id = ? ORDER BY class_name", (school_id,)).fetchall()
    departments = conn.execute("SELECT DISTINCT department FROM staff WHERE school_id = ? AND department IS NOT NULL AND department != '' ORDER BY department", (school_id,)).fetchall()
    sms_cfg = get_sms_settings(conn, school_id)
    att_ids = [c['id'] for c in comms]
    comm_attachments = {}
    if att_ids:
        for row in conn.execute(
            "SELECT * FROM message_attachments WHERE communication_id IN ({})".format(','.join('?' * len(att_ids))),
            att_ids,
        ).fetchall():
            comm_attachments.setdefault(row['communication_id'], []).append(dict(row))
    return render_template('messaging/announcements.html',
        page_title='Annonces generales',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        communications=[dict(c) for c in comms],
        parents=[dict(p) for p in parents],
        staff_members=[dict(s) for s in staff_members],
        classes=[dict(c) for c in classes],
        departments=[dict(d) for d in departments],
        sms_configured=bool(sms_cfg["api_key"]),
        comm_attachments=comm_attachments,
        active_page='announcements',
    )


@messaging_bp.route('/messaging/announcements/add', methods=['POST'])
@login_required
@permission_required('messaging.announcements')
def add_announcement():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    title = request.form.get('title', '').strip()
    content = request.form.get('content', '').strip()
    target_type = request.form.get('target_type', 'parent')
    target = request.form.get('target', 'all')
    class_name = request.form.get('class_name', '').strip()
    department = request.form.get('department', '').strip()
    parent_id = request.form.get('parent_id', '').strip()
    staff_id = request.form.get('staff_id', '').strip()
    send_email_flag = request.form.get('send_email') == 'on'
    send_push_flag = request.form.get('send_push') == 'on'
    send_sms_flag = request.form.get('send_sms') == 'on'

    if not title or not content:
        flash('Titre et contenu sont requis.', 'error')
        return redirect(url_for('messaging.announcements'))

    cursor = conn.execute(
        """INSERT INTO communications(school_id, title, content, author, target, parent_id, target_type, staff_id, class_name, department)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (school_id, title, content, user['full_name'], target,
         int(parent_id) if target_type == 'parent' and parent_id else None,
         target_type,
         int(staff_id) if target_type == 'staff' and staff_id else None,
         class_name or None, department or None),
    )
    comm_id = cursor.lastrowid
    _attach_file(request, conn, school_id, user, communication_id=comm_id)

    def _send_message(recipient_type, recipient_id, subject, body):
        if recipient_type == 'parent':
            conn.execute(
                "INSERT INTO messages (school_id, parent_id, subject, body, sender_role, is_draft, archived, author_name) VALUES (?, ?, ?, ?, 'admin', 0, 0, ?)",
                (school_id, recipient_id, subject, body, user['full_name']),
            )
        else:
            conn.execute(
                "INSERT INTO staff_messages (school_id, staff_id, subject, body, sender_role, is_draft, archived, author_name) VALUES (?, ?, ?, ?, 'admin', 0, 0, ?)",
                (school_id, recipient_id, subject, body, user['full_name']),
            )

    delivered = 0
    if target_type == 'parent':
        parent_ids = []
        if target == 'specific' and parent_id:
            parent_ids = [int(parent_id)]
        elif target == 'class' and class_name:
            rows = conn.execute("SELECT DISTINCT parent_id FROM students WHERE school_id = ? AND class_name = ?", (school_id, class_name)).fetchall()
            parent_ids = [r['parent_id'] for r in rows if r['parent_id']]
        elif target == 'all':
            rows = conn.execute("SELECT id FROM parents WHERE school_id = ?", (school_id,)).fetchall()
            parent_ids = [r['id'] for r in rows]
        for pid in parent_ids:
            _send_message('parent', pid, title, content)
            delivered += 1
        if delivered and (send_email_flag or send_sms_flag or send_push_flag):
            _notify_parents(conn, school_id, parent_ids, title, content, '/parents-space/messages',
                            do_email=send_email_flag, do_sms=send_sms_flag, subject=title)
    elif target_type == 'staff':
        staff_ids = []
        if target == 'specific' and staff_id:
            staff_ids = [int(staff_id)]
        elif target == 'group' and department:
            rows = conn.execute("SELECT id FROM staff WHERE school_id = ? AND department = ?", (school_id, department)).fetchall()
            staff_ids = [r['id'] for r in rows]
        elif target == 'all':
            rows = conn.execute("SELECT id FROM staff WHERE school_id = ?", (school_id,)).fetchall()
            staff_ids = [r['id'] for r in rows]
        for sid in staff_ids:
            _send_message('staff', sid, title, content)
            delivered += 1
        if delivered and (send_email_flag or send_sms_flag or send_push_flag):
            _notify_staff(conn, school_id, staff_ids, title, content, '/staff-space/messages',
                          do_email=send_email_flag, do_sms=send_sms_flag, subject=title)

    _audit(conn, school_id, user, 'annonce', f"Annonce '{title}' (cible {target_type}/{target}, {delivered} destinataires)")
    conn.commit()
    if delivered:
        flash(f'Annonce publiee a {delivered} destinataire(s).', 'success')
    else:
        flash('Annonce enregistree (aucun destinataire correspondant).', 'warning')
    return redirect(url_for('messaging.announcements'))


@messaging_bp.route('/messaging/announcements/<int:comm_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging.announcements')
def delete_announcement(comm_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    conn.execute("DELETE FROM message_attachments WHERE communication_id = ?", (comm_id,))
    conn.execute("DELETE FROM communications WHERE id = ? AND school_id = ?", (comm_id, user['school_id']))
    _audit(conn, user['school_id'], user, 'supprimer_annonce', f"Annonce {comm_id} supprimee")
    conn.commit()
    flash('Annonce supprimee.', 'success')
    return redirect(url_for('messaging.announcements'))


# ───────────────────────── pieces jointes ─────────────────────────

@messaging_bp.route('/messaging/attachments')
@login_required
@permission_required('messaging.attachments')
def attachments():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    rows = conn.execute(
        """SELECT a.*, m.subject as message_subject, m.sender_role as message_role, m.student_name,
                  p.full_name as parent_name, st.full_name as staff_name, c.title as comm_title
           FROM message_attachments a
           LEFT JOIN messages m ON a.message_id = m.id
           LEFT JOIN staff_messages sm ON a.staff_message_id = sm.id
           LEFT JOIN parents p ON m.parent_id = p.id
           LEFT JOIN staff st ON sm.staff_id = st.id
           LEFT JOIN communications c ON a.communication_id = c.id
           WHERE a.school_id = ? ORDER BY a.id DESC LIMIT 200""",
        (school_id,),
    ).fetchall()
    return render_template('messaging/attachments.html',
        page_title='Pieces jointes',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        attachments=[dict(a) for a in rows],
        active_page='attachments',
    )


# ───────────────────────── parametres ─────────────────────────

@messaging_bp.route('/messaging/settings', methods=['GET', 'POST'])
@login_required
@permission_required('messaging.settings')
def settings():
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    school_id = user['school_id']
    conn = get_db()
    if request.method == 'POST':
        keys = {
            'comm_email': request.form.get('comm_email') == 'on',
            'comm_sms': request.form.get('comm_sms') == 'on',
            'comm_translate': request.form.get('comm_translate') == 'on',
            'comm_read_receipts': request.form.get('comm_read_receipts') == 'on',
        }
        for k, v in keys.items():
            conn.execute(
                "INSERT OR REPLACE INTO settings(school_id, key, value) VALUES (?, ?, ?)",
                (school_id, k, '1' if v else '0'),
            )
        _audit(conn, school_id, user, 'parametres', 'Parametres de communication mis a jour')
        conn.commit()
        flash('Parametres enregistres.', 'success')
        return redirect(url_for('messaging.settings'))

    flags = _settings_flags(conn, school_id)
    return render_template('messaging/settings.html',
        page_title='Parametres de communication',
        user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        flags=flags,
        active_page='settings',
    )


# ───────────────────────── API / utilitaires ─────────────────────────

@messaging_bp.route('/messaging/api/unread')
@login_required
def api_unread():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    data = {'unread_messages': 0, 'unread_staff_messages': 0}
    try:
        if user['role'] == 'parent':
            pid = user.get('linked_parent_id')
            if pid:
                data['unread_messages'] = conn.execute(
                    "SELECT COUNT(*) FROM messages WHERE parent_id = ? AND school_id = ? AND sender_role = 'admin' AND is_read = 0",
                    (pid, school_id),
                ).fetchone()[0]
        elif user['role'] == 'staff':
            sid = user.get('linked_staff_id')
            if sid:
                data['unread_messages'] = conn.execute(
                    "SELECT COUNT(*) FROM staff_messages WHERE staff_id = ? AND school_id = ? AND sender_role = 'admin' AND is_read = 0",
                    (sid, school_id),
                ).fetchone()[0]
        else:
            data['unread_messages'] = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND is_read = 0",
                (school_id,),
            ).fetchone()[0]
            data['unread_staff_messages'] = conn.execute(
                "SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND sender_role = 'staff' AND is_read = 0",
                (school_id,),
            ).fetchone()[0]
    except Exception:
        pass
    return jsonify(data)


@messaging_bp.route('/messaging/translate')
@login_required
def translate():
    q = request.args.get('q', '').strip()
    to_lang = request.args.get('to', 'en')
    from_lang = request.args.get('from', 'fr')
    if not q:
        return jsonify({'error': 'empty'}), 400
    try:
        import requests as http
        resp = http.get(
            "https://api.mymemory.translated.net/get",
            params={'q': q[:500], 'langpair': f"{from_lang}|{to_lang}"},
            timeout=8,
        )
        data = resp.json()
        translated = data.get('responseData', {}).get('translatedText')
        if not translated:
            return jsonify({'error': 'no_result', 'fallback': q}), 200
        return jsonify({'translated': translated})
    except Exception:
        return jsonify({'error': 'unavailable', 'fallback': q}), 200


# ───────────────────────── compat backward (anciennes routes) ─────────────────────────

@messaging_bp.route('/messaging/<int:parent_id>')
@login_required
@permission_required('messaging_parents.view')
def conversation(parent_id):
    return parent_conversation(parent_id)


@messaging_bp.route('/messaging/<int:parent_id>/reply', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def reply(parent_id):
    return parent_reply(parent_id)


@messaging_bp.route('/messaging/staff')
@login_required
@permission_required('messaging_staff.view')
def staff_inbox():
    return team_list()


@messaging_bp.route('/messaging/staff/<int:staff_id>')
@login_required
@permission_required('messaging_staff.view')
def staff_messages_view(staff_id):
    return staff_conversation(staff_id)


@messaging_bp.route('/messaging/staff/<int:staff_id>/reply', methods=['POST'])
@login_required
@permission_required('messaging_staff.manage')
def staff_reply_view(staff_id):
    return staff_reply(staff_id)


@messaging_bp.route('/messaging/<int:message_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def delete_message(message_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    conn.execute("DELETE FROM message_attachments WHERE message_id = ?", (message_id,))
    conn.execute("DELETE FROM messages WHERE id = ? AND school_id = ?", (message_id, user['school_id']))
    conn.commit()
    flash('Message supprime.', 'success')
    return redirect(request.referrer or url_for('messaging.inbox'))


@messaging_bp.route('/messaging/staff/<int:message_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging_staff.manage')
def delete_staff_message(message_id):
    user = session['user']
    if _blocked(user):
        return redirect(url_for('dashboard.index'))
    conn = get_db()
    conn.execute("DELETE FROM message_attachments WHERE staff_message_id = ?", (message_id,))
    conn.execute("DELETE FROM staff_messages WHERE id = ? AND school_id = ?", (message_id, user['school_id']))
    conn.commit()
    flash('Message supprime.', 'success')
    return redirect(request.referrer or url_for('messaging.team_list'))


@messaging_bp.route('/messaging/conversation/<int:parent_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging_parents.manage')
def delete_conversation_legacy(parent_id):
    return delete_conversation(parent_id)


@messaging_bp.route('/messaging/staff/conversation/<int:staff_id>/delete', methods=['POST'])
@login_required
@permission_required('messaging_staff.manage')
def delete_staff_conversation_legacy(staff_id):
    return delete_staff_conversation(staff_id)


@messaging_bp.route('/messaging/attachments/<int:att_id>/download')
@login_required
def download_attachment(att_id):
    user = session['user']
    conn = get_db()
    att = conn.execute("SELECT * FROM message_attachments WHERE id = ? AND school_id = ?", (att_id, user['school_id'])).fetchone()
    if not att:
        flash('Piece jointe introuvable.', 'error')
        return redirect(request.referrer or url_for('messaging.inbox'))
    return send_from_directory(MESSAGES_FOLDER, att['filename'], as_attachment=True, download_name=att['original_name'])
