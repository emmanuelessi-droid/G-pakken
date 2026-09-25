from datetime import datetime, date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion

biometric_bp = Blueprint('biometric', __name__)

def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')

def today():
    return date.today().strftime('%Y-%m-%d')

@biometric_bp.route('/biometrie')
@login_required
@permission_required('biometric.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    t = today()

    devices = [dict(r) for r in conn.execute(
        "SELECT * FROM biometric_devices WHERE school_id = ? ORDER BY name", (school_id,)
    ).fetchall()]

    logs = [dict(r) for r in conn.execute(
        """SELECT bl.*, s.full_name as staff_name, s.position, bd.name as device_name
        FROM biometric_logs bl
        JOIN staff s ON bl.staff_id = s.id
        LEFT JOIN biometric_devices bd ON bl.device_id = bd.id
        WHERE bl.school_id = ?
        ORDER BY bl.event_time DESC LIMIT 30""", (school_id,)
    ).fetchall()]

    # KPI counts
    today_checkins = conn.execute(
        "SELECT COUNT(*) FROM biometric_logs WHERE school_id=? AND event_type='check_in' AND date(event_time)=?", (school_id, t)
    ).fetchone()[0]
    late_today = conn.execute(
        "SELECT COUNT(*) FROM staff_pointage WHERE school_id=? AND date=? AND status='late'", (school_id, t)
    ).fetchone()[0]
    absent_today = conn.execute(
        "SELECT COUNT(*) FROM staff_pointage WHERE school_id=? AND date=? AND status='absent'", (school_id, t)
    ).fetchone()[0]
    present_today = conn.execute(
        "SELECT COUNT(*) FROM staff_pointage WHERE school_id=? AND date=? AND status='present'", (school_id, t)
    ).fetchone()[0]

    staff_count = conn.execute(
        "SELECT COUNT(*) FROM staff WHERE school_id=?", (school_id,)
    ).fetchone()[0]
    online_count = sum(1 for d in devices if d['status'] == 'online')

    # Daily trend (last 7 days)
    daily_trend = []
    for i in range(6, -1, -1):
        d = (date.today() - timedelta(days=i)).strftime('%Y-%m-%d')
        cnt = conn.execute(
            "SELECT COUNT(*) FROM biometric_logs WHERE school_id=? AND event_type='check_in' AND date(event_time)=?",
            (school_id, d)
        ).fetchone()[0]
        daily_trend.append({'day': d, 'count': cnt})

    # Staff list for manual pointage
    staff_list = [dict(r) for r in conn.execute(
        "SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)
    ).fetchall()]

    # Today's attendance roster
    today_roster = [dict(r) for r in conn.execute(
        """SELECT s.id, s.full_name, s.position,
           COALESCE(sp.status, 'absent') as status,
           sp.check_in, sp.check_out
        FROM staff s
        LEFT JOIN staff_pointage sp ON sp.staff_id=s.id AND sp.school_id=? AND sp.date=?
        WHERE s.school_id=?
        ORDER BY s.full_name""", (school_id, t, school_id)
    ).fetchall()]

    return render_template('biometric/index.html',
        page_title='Pointage numérique',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        devices=devices, logs=logs,
        today_checkins=today_checkins,
        late_today=late_today, absent_today=absent_today,
        present_today=present_today,
        staff_count=staff_count, online_count=online_count,
        daily_trend=daily_trend,
        staff_list=staff_list, today_roster=today_roster,
    )

@biometric_bp.route('/biometrie/terminal')
@login_required
@permission_required('biometric.view')
def terminal():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    devices = [dict(r) for r in conn.execute(
        "SELECT * FROM biometric_devices WHERE school_id=? ORDER BY name", (school_id,)
    ).fetchall()]
    return render_template('biometric/terminal.html',
        page_title='Terminaux biométriques',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        devices=devices,
    )

@biometric_bp.route('/biometrie/terminal/ajouter', methods=['POST'])
@login_required
@permission_required('biometric.manage')
def add_device():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    name = request.form.get('name', '').strip()
    ip_address = request.form.get('ip_address', '').strip()
    port = request.form.get('port', 80, type=int)
    api_key = request.form.get('api_key', '').strip()
    device_model = request.form.get('device_model', 'ZKTeco').strip()
    location = request.form.get('location', '').strip()
    if not name or not ip_address:
        flash('Nom et adresse IP requis.', 'error')
        return redirect(url_for('biometric.terminal'))
    conn.execute(
        "INSERT INTO biometric_devices(school_id, name, ip_address, port, api_key, device_model, location) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (school_id, name, ip_address, port, api_key if api_key else None, device_model, location or None),
    )
    conn.commit()
    flash('Terminal ajouté avec succès.', 'success')
    return redirect(url_for('biometric.terminal'))

@biometric_bp.route('/biometrie/terminal/<int:device_id>/modifier', methods=['POST'])
@login_required
@permission_required('biometric.manage')
def edit_device(device_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    name = request.form.get('name', '').strip()
    ip_address = request.form.get('ip_address', '').strip()
    port = request.form.get('port', 80, type=int)
    api_key = request.form.get('api_key', '').strip()
    device_model = request.form.get('device_model', 'ZKTeco').strip()
    location = request.form.get('location', '').strip()
    conn.execute(
        "UPDATE biometric_devices SET name=?, ip_address=?, port=?, api_key=?, device_model=?, location=? WHERE id=? AND school_id=?",
        (name, ip_address, port, api_key or None, device_model, location or None, device_id, school_id),
    )
    conn.commit()
    flash('Terminal mis à jour.', 'success')
    return redirect(url_for('biometric.terminal'))

@biometric_bp.route('/biometrie/terminal/<int:device_id>/supprimer', methods=['POST'])
@login_required
@permission_required('biometric.manage')
def delete_device(device_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM biometric_logs WHERE device_id=?", (device_id,))
    conn.execute("DELETE FROM biometric_devices WHERE id=? AND school_id=?", (device_id, school_id))
    notify_deletion(conn, session['user'], "un terminal", url_for('biometric.terminal'), session['user']['school_id'])
    conn.commit()
    flash('Terminal supprimé.', 'success')
    return redirect(url_for('biometric.terminal'))

@biometric_bp.route('/biometrie/terminal/<int:device_id>/ping')
@login_required
@permission_required('biometric.view')
def ping_device(device_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    device = conn.execute(
        "SELECT * FROM biometric_devices WHERE id=? AND school_id=?", (device_id, school_id)
    ).fetchone()
    if not device:
        flash('Terminal introuvable.', 'error')
        return redirect(url_for('biometric.terminal'))
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(3)
    try:
        result = sock.connect_ex((device['ip_address'], device['port']))
        if result == 0:
            new_status = 'online'
            flash(f'{device["name"]} : connecté ({device["ip_address"]}:{device["port"]}).', 'success')
        else:
            new_status = 'offline'
            flash(f'{device["name"]} : hors ligne (code {result}).', 'error')
    except Exception as e:
        new_status = 'offline'
        flash(f'{device["name"]} : erreur {e}', 'error')
    finally:
        sock.close()
    conn.execute("UPDATE biometric_devices SET status=?, last_ping=? WHERE id=?", (new_status, now(), device_id))
    conn.commit()
    return redirect(url_for('biometric.terminal'))

@biometric_bp.route('/biometrie/terminal/<int:device_id>/statut')
@login_required
@permission_required('biometric.view')
def device_status(device_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    device = conn.execute(
        "SELECT * FROM biometric_devices WHERE id=? AND school_id=?", (device_id, school_id)
    ).fetchone()
    if not device:
        return jsonify({'error': 'Device not found'}), 404
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(3)
    try:
        result = sock.connect_ex((device['ip_address'], device['port']))
        status = 'online' if result == 0 else 'offline'
    except Exception:
        status = 'offline'
    finally:
        sock.close()
    conn.execute("UPDATE biometric_devices SET status=?, last_ping=? WHERE id=?", (status, now(), device_id))
    conn.commit()
    return jsonify({
        'id': device_id, 'name': device['name'],
        'status': status, 'ip': device['ip_address'],
        'port': device['port'], 'last_ping': now(),
    })

@biometric_bp.route('/biometrie/historique')
@login_required
@permission_required('biometric.view')
def historique():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    date_from = request.args.get('date_from', '').strip()
    date_to = request.args.get('date_to', '').strip()
    staff_id = request.args.get('staff_id', '').strip()
    event_type = request.args.get('event_type', '').strip()

    query = """SELECT bl.*, s.full_name as staff_name, s.position, s.department,
               bd.name as device_name
               FROM biometric_logs bl
               JOIN staff s ON bl.staff_id = s.id
               LEFT JOIN biometric_devices bd ON bl.device_id = bd.id
               WHERE bl.school_id = ?"""
    params = [school_id]
    if date_from:
        query += " AND date(bl.event_time) >= ?"; params.append(date_from)
    if date_to:
        query += " AND date(bl.event_time) <= ?"; params.append(date_to)
    if staff_id:
        query += " AND bl.staff_id = ?"; params.append(int(staff_id))
    if event_type:
        query += " AND bl.event_type = ?"; params.append(event_type)
    query += " ORDER BY bl.event_time DESC LIMIT 500"
    logs = [dict(r) for r in conn.execute(query, params).fetchall()]
    staff_list = [dict(r) for r in conn.execute(
        "SELECT id, full_name FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)
    ).fetchall()]

    # Group logs by date
    grouped = {}
    for r in logs:
        d = r['event_time'][:10]
        if d not in grouped:
            grouped[d] = []
        grouped[d].append(r)

    return render_template('biometric/historique.html',
        page_title='Historique des pointages',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        grouped=grouped, logs=logs,
        staff_list=staff_list,
        date_from=date_from, date_to=date_to,
        filter_staff_id=staff_id, filter_event_type=event_type,
    )

@biometric_bp.route('/biometrie/webhook', methods=['POST'])
def webhook():
    data = request.get_json(silent=True) or {}
    api_key = request.headers.get('X-API-Key', '') or data.get('api_key', '')
    school_id = data.get('school_id', 1)
    conn = get_db()
    if not api_key:
        return jsonify({'error': 'api_key required'}), 401
    dev = conn.execute(
        "SELECT id FROM biometric_devices WHERE api_key=? AND school_id=?", (api_key, school_id)
    ).fetchone()
    if not dev:
        return jsonify({'error': 'Invalid api_key'}), 401
    device_id = dev['id']
    staff_identifier = data.get('staff_id') or data.get('employee_id') or data.get('badge_id')
    if not staff_identifier:
        return jsonify({'error': 'staff_id required'}), 400
    staff = conn.execute(
        "SELECT id, full_name FROM staff WHERE (id=? OR matricule=?) AND school_id=?",
        (staff_identifier, str(staff_identifier), school_id)
    ).fetchone()
    if not staff:
        return jsonify({'error': 'Staff not found'}), 404
    event_type = data.get('event_type', 'check_in')
    if event_type not in ('check_in', 'check_out'):
        return jsonify({'error': 'Invalid event_type'}), 400
    mode = data.get('mode', 'fingerprint')
    event_time = data.get('timestamp') or now()
    conn.execute(
        "INSERT INTO biometric_logs(school_id, staff_id, device_id, event_type, mode, event_time, raw_data) VALUES (?,?,?,?,?,?,?)",
        (school_id, staff['id'], device_id, event_type, mode, event_time, str(data.get('raw_data', ''))),
    )
    event_date = event_time[:10]
    existing = conn.execute(
        "SELECT id, check_in, check_out FROM staff_pointage WHERE school_id=? AND staff_id=? AND date=?",
        (school_id, staff['id'], event_date)
    ).fetchone()
    if event_type == 'check_in':
        if existing:
            if not existing['check_in']:
                conn.execute("UPDATE staff_pointage SET check_in=? WHERE id=?", (event_time[11:19], existing['id']))
        else:
            conn.execute(
                "INSERT INTO staff_pointage(school_id, staff_id, date, check_in, status) VALUES (?,?,?,?,?)",
                (school_id, staff['id'], event_date, event_time[11:19], 'present'),
            )
    elif event_type == 'check_out':
        if existing and not existing['check_out']:
            conn.execute("UPDATE staff_pointage SET check_out=? WHERE id=?", (event_time[11:19], existing['id']))
    conn.commit()
    if device_id:
        conn.execute("UPDATE biometric_devices SET status='online', last_ping=? WHERE id=?", (now(), device_id))
        conn.commit()
    return jsonify({'status': 'ok', 'staff': staff['full_name'], 'event': event_type})

@biometric_bp.route('/biometrie/api/status')
def api_status():
    school_id = request.args.get('school_id', 1, type=int)
    conn = get_db()
    devices = [dict(r) for r in conn.execute(
        "SELECT id, name, ip_address, port, status, last_ping FROM biometric_devices WHERE school_id=?",
        (school_id,)
    ).fetchall()]
    return jsonify({'devices': devices})

@biometric_bp.route('/biometrie/enrolement')
@login_required
@permission_required('biometric.view')
def enrollment():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    staff_list = [dict(r) for r in conn.execute(
        "SELECT id, full_name, position, matricule FROM staff WHERE school_id=? ORDER BY full_name", (school_id,)
    ).fetchall()]
    devices = [dict(r) for r in conn.execute(
        "SELECT id, name, ip_address, port FROM biometric_devices WHERE school_id=? ORDER BY name", (school_id,)
    ).fetchall()]
    return render_template('biometric/enrollment.html',
        page_title='Enrôlement biométrique',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_list=staff_list, devices=devices,
    )

@biometric_bp.route('/biometrie/pointage/manuel', methods=['POST'])
@login_required
@permission_required('biometric.manage')
def manual_pointage():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    staff_id = request.form.get('staff_id', type=int)
    event_type = request.form.get('event_type', 'check_in')
    if not staff_id:
        flash('Employé requis.', 'error')
        return redirect(url_for('biometric.index'))
    staff = conn.execute("SELECT id, full_name FROM staff WHERE id=? AND school_id=?", (staff_id, school_id)).fetchone()
    if not staff:
        flash('Employé introuvable.', 'error')
        return redirect(url_for('biometric.index'))
    event_time = now()
    conn.execute(
        "INSERT INTO biometric_logs(school_id, staff_id, device_id, event_type, mode, event_time) VALUES (?,?,NULL,?,'manual',?)",
        (school_id, staff_id, event_type, event_time),
    )
    event_date = event_time[:10]
    existing = conn.execute(
        "SELECT id, check_in, check_out FROM staff_pointage WHERE school_id=? AND staff_id=? AND date=?",
        (school_id, staff_id, event_date)
    ).fetchone()
    if event_type == 'check_in':
        if existing:
            if not existing['check_in']:
                conn.execute("UPDATE staff_pointage SET check_in=? WHERE id=?", (event_time[11:19], existing['id']))
        else:
            conn.execute(
                "INSERT INTO staff_pointage(school_id, staff_id, date, check_in, status) VALUES (?,?,?,?,?)",
                (school_id, staff_id, event_date, event_time[11:19], 'present'),
            )
    elif event_type == 'check_out':
        if existing and not existing['check_out']:
            conn.execute("UPDATE staff_pointage SET check_out=? WHERE id=?", (event_time[11:19], existing['id']))
    conn.commit()
    flash(f'Pointage {event_type} enregistré pour {staff["full_name"]}.', 'success')
    return redirect(url_for('biometric.index'))

@biometric_bp.route('/biometrie/rapport')
@login_required
@permission_required('biometric.view')
def rapport():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    month = request.args.get('month', today()[:7])

    staff_data = [dict(r) for r in conn.execute(
        """SELECT s.id, s.full_name, s.position, s.department,
           COALESCE(SUM(CASE WHEN sp.status='present' THEN 1 ELSE 0 END), 0) as present_count,
           COALESCE(SUM(CASE WHEN sp.status='absent' THEN 1 ELSE 0 END), 0) as absent_count,
           COALESCE(SUM(CASE WHEN sp.status='late' THEN 1 ELSE 0 END), 0) as late_count,
           COALESCE(SUM(CASE WHEN sp.status='mission' THEN 1 ELSE 0 END), 0) as mission_count
           FROM staff s
           LEFT JOIN staff_pointage sp ON sp.staff_id=s.id AND sp.school_id=? AND strftime('%Y-%m', sp.date)=?
           WHERE s.school_id=?
           GROUP BY s.id ORDER BY s.full_name""",
        (school_id, month, school_id),
    ).fetchall()]

    # Daily summary for the month (for chart)
    import calendar
    from datetime import datetime as dt
    year, mo = int(month[:4]), int(month[5:])
    last_day = calendar.monthrange(year, mo)[1]
    monthly_daily = []
    for d in range(1, last_day + 1):
        day_str = f'{month}-{d:02d}'
        cnt = conn.execute(
            "SELECT COUNT(*) FROM biometric_logs WHERE school_id=? AND event_type='check_in' AND date(event_time)=?",
            (school_id, day_str)
        ).fetchone()[0]
        monthly_daily.append({'day': day_str, 'count': cnt})

    # Summary
    total_present = sum(s['present_count'] for s in staff_data)
    total_absent = sum(s['absent_count'] for s in staff_data)
    total_late = sum(s['late_count'] for s in staff_data)
    total_mission = sum(s['mission_count'] for s in staff_data)
    grand_total = total_present + total_absent + total_late + total_mission

    return render_template('biometric/rapport.html',
        page_title='Rapport de pointage',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        staff_data=staff_data, month=month,
        total_present=total_present, total_absent=total_absent,
        total_late=total_late, total_mission=total_mission,
        grand_total=grand_total, monthly_daily=monthly_daily,
    )
