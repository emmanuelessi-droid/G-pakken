import os
from datetime import datetime, timedelta, date
from collections import defaultdict
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_from_directory
from werkzeug.utils import secure_filename
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
import config
from helpers import notify_deletion

vehicles_bp = Blueprint('vehicles', __name__)

VEHICLE_TYPE_LABELS = {'bus': 'Bus', 'minibus': 'Minibus', 'car': 'Voiture'}
VEHICLE_CONDITION_LABELS = {'excellent': 'Excellent', 'bon': 'Bon', 'correct': 'Correct', 'mauvais': 'Mauvais'}
VEHICLE_STATUS_LABELS = {'active': 'Actif', 'maintenance': 'En entretien', 'out_of_service': 'Hors service'}
MAINTENANCE_TYPE_LABELS = {
    'oil_change': 'Vidange', 'repair': 'Réparation', 'tires': 'Pneus', 'insurance': 'Assurance',
    'brakes': 'Freins', 'battery': 'Batterie', 'ac': 'Climatisation', 'other': 'Autre',
}
# Preventive maintenance intervals in km (None = not km scheduled)
MAINTENANCE_INTERVALS = {
    'oil_change': 5000, 'brakes': 10000, 'tires': 20000, 'battery': 30000,
    'repair': None, 'insurance': None, 'ac': None, 'other': None,
}
INCIDENT_TYPE_LABELS = {'accident': 'Accident', 'panne': 'Panne', 'retard': 'Retard', 'reclamation': 'Réclamation'}
INCIDENT_STATUS_LABELS = {'open': 'Ouvert', 'in_progress': 'En cours', 'resolved': 'Résolu'}
DOC_TYPE_LABELS = {
    'assurance': 'Assurance', 'carte_grise': 'Carte grise',
    'visite_technique': 'Visite technique', 'permis': 'Permis de conduire',
}
INSPECTION_RESULT_LABELS = {'ok': 'Favorable', 'fail': 'Défavorable', 'pending': 'En attente'}
TRIP_STATUS_LABELS = {'scheduled': 'Planifié', 'ongoing': 'En cours', 'completed': 'Terminé', 'cancelled': 'Annulé'}

def _num(val):
    if val is None: return 0
    try: return float(val)
    except (ValueError, TypeError): return 0

def _expiry_status(date_str, days_alert=30):
    """Retourne (label, classe badge) pour une date d'expiration."""
    if not date_str:
        return None, 'badge'
    try:
        d = datetime.strptime(date_str[:10], '%Y-%m-%d').date()
    except ValueError:
        return None, 'badge'
    delta = (d - date.today()).days
    if delta < 0:
        return f'Expire depuis {-delta} j', 'badge-unavailable'
    if delta <= days_alert:
        return f'Expire dans {delta} j', 'badge-late'
    return f'Dans {delta} j', 'badge-available'

def _preventive_alerts(conn, school_id):
    """Alertes kilometriques: vidange/freins/pneus/batterie dans moins de X km."""
    alerts = []
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ?", (school_id,)).fetchall()
    for v in vehicles:
        mileage = _num(v['mileage'])
        for mtype, interval in MAINTENANCE_INTERVALS.items():
            if not interval:
                continue
            last = conn.execute(
                "SELECT * FROM vehicle_maintenance WHERE vehicle_id = ? AND maintenance_type = ? ORDER BY date DESC, id DESC LIMIT 1",
                (v['id'], mtype),
            ).fetchone()
            if last:
                last_mileage = _num(last['mileage'])
            else:
                last_mileage = _num(v['mileage']) or 0
            remaining = (last_mileage + interval) - mileage
            if remaining <= 500:
                label = MAINTENANCE_TYPE_LABELS.get(mtype, mtype)
                if remaining <= 0:
                    msg = f"{label} a faire (depasse de {-remaining:g} km)"
                    cls = 'badge-unavailable'
                else:
                    msg = f"{label} dans {remaining:g} km"
                    cls = 'badge-warning'
                alerts.append({'vehicle': v, 'type': mtype, 'label': label, 'msg': msg, 'cls': cls, 'remaining': remaining})
    return alerts

def _doc_expiring(conn, school_id, days=30):
    docs = conn.execute(
        "SELECT d.*, v.vehicle_number, v.plate, d2.name AS driver_name FROM vehicle_documents d "
        "LEFT JOIN vehicles v ON v.id = d.vehicle_id "
        "LEFT JOIN vehicle_drivers d2 ON d2.id = d.driver_id "
        "WHERE d.school_id = ? AND d.expires_at IS NOT NULL AND d.expires_at != ''",
        (school_id,),
    ).fetchall()
    out = []
    for d in docs:
        label, cls = _expiry_status(d['expires_at'], days)
        if label:
            out.append({'doc': d, 'label': label, 'cls': cls})
    return sorted(out, key=lambda x: x['doc']['expires_at'])

def _trips_list(rows):
    out = []
    for r in rows:
        d = dict(r)
        if d.get('km_start') is not None and d.get('km_end') is not None:
            d['km_driven'] = _num(d['km_end']) - _num(d['km_start'])
        else:
            d['km_driven'] = 0
        out.append(d)
    return out

# ──────────────────────────────
# Tableau de bord
# ──────────────────────────────
@vehicles_bp.route('/vehicles')
@login_required
@permission_required('vehicles.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    today = date.today()

    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    status_counts = defaultdict(int)
    type_counts = defaultdict(int)
    for v in vehicles:
        status_counts[v['status']] += 1
        type_counts[v['vehicle_type']] += 1

    month_start = today.replace(day=1).strftime('%Y-%m-%d')
    fuel_month = conn.execute(
        "SELECT COALESCE(SUM(cost),0) cost, COALESCE(SUM(liters),0) liters FROM vehicle_fuel WHERE school_id = ? AND date >= ?",
        (school_id, month_start),
    ).fetchone()
    maint_month = conn.execute(
        "SELECT COALESCE(SUM(cost),0) cost, COUNT(*) count FROM vehicle_maintenance WHERE school_id = ? AND date >= ?",
        (school_id, month_start),
    ).fetchone()

    # Monthly expenses (6 months)
    months = []
    for i in range(5, -1, -1):
        y = today.year
        m = today.month - i
        while m <= 0:
            m += 12
            y -= 1
        months.append((y, m))
    monthly = []
    for y, m in months:
        month_key = f"{y:04d}-{m:02d}"
        f = conn.execute("SELECT COALESCE(SUM(cost),0) cost, COALESCE(SUM(liters),0) liters FROM vehicle_fuel WHERE school_id = ? AND substr(date,1,7) = ?", (school_id, month_key)).fetchone()
        mt = conn.execute("SELECT COALESCE(SUM(cost),0) cost FROM vehicle_maintenance WHERE school_id = ? AND substr(date,1,7) = ?", (school_id, month_key)).fetchone()
        monthly.append({'key': month_key, 'label': f"{m:02d}/{y}", 'fuel': round(_num(f['cost'])), 'maint': round(_num(mt['cost'])), 'liters': round(_num(f['liters']))})

    maintenance_by_type = conn.execute(
        "SELECT maintenance_type, COALESCE(SUM(cost),0) total, COUNT(*) count FROM vehicle_maintenance WHERE school_id = ? GROUP BY maintenance_type",
        (school_id,),
    ).fetchall()

    # Expirations (assurance + visite technique sur le véhicule + documents)
    expiring_vehicles = []
    for v in vehicles:
        for field, label in [('insurance_expiry', 'Assurance'), ('inspection_expiry', 'Visite technique')]:
            l, cls = _expiry_status(v[field], 30)
            if l:
                expiring_vehicles.append({'vehicle': v, 'label': label, 'msg': l, 'cls': cls, 'field': field})
    expiring_vehicles.sort(key=lambda x: (x['vehicle'][x['field']] or '9999', x['label']))

    preventive = _preventive_alerts(conn, school_id)

    circuits_active = conn.execute("SELECT COUNT(*) c FROM transport_circuits WHERE school_id = ? AND active = 1", (school_id,)).fetchone()['c']
    enrolled = conn.execute("SELECT COUNT(*) c FROM transport_enrollments WHERE active = 1", ()).fetchone()['c']
    trips_count = conn.execute("SELECT COUNT(*) c FROM transport_trips WHERE school_id = ? AND substr(trip_date,1,7) = ?", (school_id, month_start)).fetchone()['c']

    recent = conn.execute("""
        SELECT 'Carburant' as type, v.vehicle_number, f.date, f.cost, f.liters, f.notes
        FROM vehicle_fuel f JOIN vehicles v ON v.id = f.vehicle_id WHERE f.school_id = ?
        UNION ALL
        SELECT vm.maintenance_type, v.vehicle_number, vm.date, vm.cost, NULL, vm.description
        FROM vehicle_maintenance vm JOIN vehicles v ON v.id = vm.vehicle_id WHERE vm.school_id = ?
        UNION ALL
        SELECT 'Trajet', v.vehicle_number, t.trip_date, 0, NULL, t.departure_time || ' -> ' || t.arrival_time
        FROM transport_trips t JOIN vehicles v ON v.id = t.vehicle_id WHERE t.school_id = ?
        ORDER BY date DESC LIMIT 12
    """, (school_id, school_id, school_id)).fetchall()

    return render_template('vehicles/index.html',
        page_title='Tableau de bord - Véhicules', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles],
        status_counts=dict(status_counts), type_counts=dict(type_counts),
        fuel_month=dict(fuel_month), maint_month=dict(maint_month),
        monthly=monthly,
        maintenance_by_type=[dict(r) for r in maintenance_by_type],
        expiring_vehicles=expiring_vehicles, expiring_docs=_doc_expiring(conn, school_id),
        preventive=preventive,
        circuits_active=circuits_active, enrolled=enrolled, trips_count=trips_count,
        recent=[dict(r) for r in recent],
        vehicle_type_labels=VEHICLE_TYPE_LABELS, status_labels=VEHICLE_STATUS_LABELS,
        maintenance_type_labels=MAINTENANCE_TYPE_LABELS, doc_type_labels=DOC_TYPE_LABELS,
    )

@vehicles_bp.route('/vehicles/dashboard')
@login_required
@permission_required('vehicles.view')
def expense_dashboard():
    return redirect(url_for('vehicles.index'))

# ──────────────────────────────
# Parc automobile
# ──────────────────────────────
@vehicles_bp.route('/vehicles/fleet')
@login_required
@permission_required('vehicles.view')
def fleet():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    status = request.args.get('status', '')
    vtype = request.args.get('type', '')
    query = "SELECT v.*, d.name AS driver_name_d, d.phone AS driver_phone_d FROM vehicles v LEFT JOIN vehicle_drivers d ON d.id = v.driver_id WHERE v.school_id = ?"
    params = [school_id]
    if status:
        query += " AND v.status = ?"
        params.append(status)
    if vtype:
        query += " AND v.vehicle_type = ?"
        params.append(vtype)
    query += " ORDER BY v.vehicle_number"
    vehicles = [dict(r) for r in conn.execute(query, params).fetchall()]
    fleet_value = 0
    for v in vehicles:
        v['km_driven_total'] = 0
        t = conn.execute("SELECT COALESCE(SUM(km_end - km_start),0) s FROM transport_trips WHERE vehicle_id = ? AND status = 'completed'", (v['id'],)).fetchone()
        v['km_driven_total'] = _num(t['s'])

    return render_template('vehicles/fleet.html',
        page_title='Parc automobile', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=vehicles,
        total_count=len(vehicles),
        active_count=sum(1 for v in vehicles if v['status'] == 'active'),
        maintenance_count=sum(1 for v in vehicles if v['status'] == 'maintenance'),
        out_count=sum(1 for v in vehicles if v['status'] == 'out_of_service'),
        current_status=status, current_type=vtype,
        vehicle_type_labels=VEHICLE_TYPE_LABELS, status_labels=VEHICLE_STATUS_LABELS,
        condition_labels=VEHICLE_CONDITION_LABELS,
    )

@vehicles_bp.route('/vehicles/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def add_vehicle():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        vehicle_number = request.form.get('vehicle_number', '').strip()
        plate = request.form.get('plate', '').strip()
        if not vehicle_number or not plate:
            flash('Le numéro du véhicule et la plaque sont obligatoires.', 'error')
            return redirect(url_for('vehicles.add_vehicle'))
        photo_url = None
        if 'photo' in request.files and request.files['photo'].filename:
            f = request.files['photo']
            ext = os.path.splitext(f.filename)[1].lower()
            if ext in config.ALLOWED_IMAGE_EXTENSIONS:
                upload_dir = config.UPLOADS_DIR / 'vehicles'
                upload_dir.mkdir(parents=True, exist_ok=True)
                filename = secure_filename(f"vehicle_{school_id}_{int(datetime.now().timestamp())}{ext}")
                f.save(upload_dir / filename)
                photo_url = f"/static/uploads/vehicles/{filename}"
        driver_id = request.form.get('driver_id') or None
        cur = conn.execute(
            """INSERT INTO vehicles(school_id, vehicle_number, plate, capacity, vehicle_type, make, model, year,
               mileage, condition, registration_date, photo_url, status, escort_name,
               insurance_expiry, inspection_expiry, driver_id, driver_name, driver_license, driver_phone, driver_id_card, insurance_info)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (school_id, vehicle_number, plate, int(request.form.get('capacity', 1) or 1),
             request.form.get('vehicle_type', 'car'),
             request.form.get('make', '').strip() or None,
             request.form.get('model', '').strip() or None,
             int(request.form.get('year', 0) or 0) or None,
             _num(request.form.get('mileage', 0)),
             request.form.get('condition', 'bon'),
             request.form.get('registration_date', '').strip() or None,
             photo_url,
             request.form.get('status', 'active'),
             request.form.get('escort_name', '').strip() or None,
             request.form.get('insurance_expiry', '').strip() or None,
             request.form.get('inspection_expiry', '').strip() or None,
             driver_id,
             request.form.get('driver_name', '').strip() or None,
             request.form.get('driver_license', '').strip() or None,
             request.form.get('driver_phone', '').strip() or None,
             request.form.get('driver_id_card', '').strip() or None,
             request.form.get('insurance_info', '').strip() or None),
        )
        conn.commit()
        flash('Véhicule ajouté avec succès.', 'success')
        return redirect(url_for('vehicles.fleet'))
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    return render_template('vehicles/form.html',
        page_title='Ajouter un véhicule', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=None, drivers=[dict(d) for d in drivers],
        vehicle_type_labels=VEHICLE_TYPE_LABELS, condition_labels=VEHICLE_CONDITION_LABELS,
    )

@vehicles_bp.route('/vehicles/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def edit_vehicle(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not vehicle:
        flash('Véhicule introuvable.', 'error')
        return redirect(url_for('vehicles.fleet'))
    if request.method == 'POST':
        vehicle_number = request.form.get('vehicle_number', '').strip()
        plate = request.form.get('plate', '').strip()
        if not vehicle_number or not plate:
            flash('Le numéro du véhicule et la plaque sont obligatoires.', 'error')
            return redirect(url_for('vehicles.edit_vehicle', id=id))
        photo_url = vehicle['photo_url']
        if 'photo' in request.files and request.files['photo'].filename:
            f = request.files['photo']
            ext = os.path.splitext(f.filename)[1].lower()
            if ext in config.ALLOWED_IMAGE_EXTENSIONS:
                upload_dir = config.UPLOADS_DIR / 'vehicles'
                upload_dir.mkdir(parents=True, exist_ok=True)
                filename = secure_filename(f"vehicle_{school_id}_{int(datetime.now().timestamp())}{ext}")
                f.save(upload_dir / filename)
                photo_url = f"/static/uploads/vehicles/{filename}"
        conn.execute(
            """UPDATE vehicles SET vehicle_number=?, plate=?, capacity=?, vehicle_type=?, make=?, model=?, year=?,
               mileage=?, condition=?, registration_date=?, photo_url=?, status=?, escort_name=?,
               insurance_expiry=?, inspection_expiry=?, driver_id=?,
               driver_name=?, driver_license=?, driver_phone=?, driver_id_card=?, insurance_info=? WHERE id=?""",
            (vehicle_number, plate, int(request.form.get('capacity', 1) or 1),
             request.form.get('vehicle_type', 'car'),
             request.form.get('make', '').strip() or None,
             request.form.get('model', '').strip() or None,
             int(request.form.get('year', 0) or 0) or None,
             _num(request.form.get('mileage', 0)),
             request.form.get('condition', 'bon'),
             request.form.get('registration_date', '').strip() or None,
             photo_url,
             request.form.get('status', 'active'),
             request.form.get('escort_name', '').strip() or None,
             request.form.get('insurance_expiry', '').strip() or None,
             request.form.get('inspection_expiry', '').strip() or None,
             request.form.get('driver_id') or None,
             request.form.get('driver_name', '').strip() or None,
             request.form.get('driver_license', '').strip() or None,
             request.form.get('driver_phone', '').strip() or None,
             request.form.get('driver_id_card', '').strip() or None,
             request.form.get('insurance_info', '').strip() or None,
             id),
        )
        conn.commit()
        flash('Véhicule modifié avec succès.', 'success')
        return redirect(url_for('vehicles.fleet'))
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    return render_template('vehicles/form.html',
        page_title='Modifier un véhicule', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle), drivers=[dict(d) for d in drivers],
        vehicle_type_labels=VEHICLE_TYPE_LABELS, condition_labels=VEHICLE_CONDITION_LABELS,
    )

@vehicles_bp.route('/vehicles/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def delete_vehicle(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM vehicle_fuel WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM vehicle_maintenance WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM vehicle_documents WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM vehicle_inspections WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM vehicle_incidents WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM vehicle_gps_logs WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM transport_trips WHERE vehicle_id = ?", (id,))
    conn.execute("UPDATE transport_circuits SET vehicle_id = NULL WHERE vehicle_id = ?", (id,))
    v = conn.execute("SELECT vehicle_number FROM vehicles WHERE id = ?", (id,)).fetchone()
    conn.execute("DELETE FROM vehicles WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, user, f"le véhicule {v['vehicle_number'] if v else ''}", url_for('vehicles.fleet'), school_id)
    conn.commit()
    flash('Véhicule supprimé.', 'success')
    return redirect(url_for('vehicles.fleet'))

@vehicles_bp.route('/vehicles/<int:vehicle_id>/detail')
@login_required
@permission_required('vehicles.view')
def detail(vehicle_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (vehicle_id, school_id)).fetchone()
    if not vehicle:
        flash('Véhicule introuvable.', 'error')
        return redirect(url_for('vehicles.fleet'))
    vehicle = dict(vehicle)
    driver = conn.execute("SELECT * FROM vehicle_drivers WHERE id = ?", (vehicle['driver_id'],)).fetchone() if vehicle.get('driver_id') else None
    fuel = conn.execute("SELECT * FROM vehicle_fuel WHERE vehicle_id = ? ORDER BY date DESC, id DESC LIMIT 50", (vehicle_id,)).fetchall()
    maint = conn.execute("SELECT * FROM vehicle_maintenance WHERE vehicle_id = ? ORDER BY date DESC, id DESC LIMIT 50", (vehicle_id,)).fetchall()
    docs = conn.execute("SELECT * FROM vehicle_documents WHERE vehicle_id = ? ORDER BY expires_at", (vehicle_id,)).fetchall()
    inspections = conn.execute("SELECT * FROM vehicle_inspections WHERE vehicle_id = ? ORDER BY date DESC, id DESC LIMIT 30", (vehicle_id,)).fetchall()
    incidents = conn.execute("SELECT * FROM vehicle_incidents WHERE vehicle_id = ? ORDER BY date DESC, id DESC LIMIT 30", (vehicle_id,)).fetchall()
    trips = conn.execute("SELECT t.*, d.name AS driver_name FROM transport_trips t LEFT JOIN vehicle_drivers d ON d.id = t.driver_id WHERE t.vehicle_id = ? ORDER BY t.trip_date DESC, t.id DESC LIMIT 30", (vehicle_id,)).fetchall()
    fuel_total = conn.execute("SELECT COALESCE(SUM(cost),0) cost, COALESCE(SUM(liters),0) liters FROM vehicle_fuel WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
    maint_total = conn.execute("SELECT COALESCE(SUM(cost),0) cost, COUNT(*) count FROM vehicle_maintenance WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
    return render_template('vehicles/detail.html',
        page_title='Fiche véhicule', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicle=vehicle, driver=dict(driver) if driver else None,
        fuel=[dict(f) for f in fuel], maintenance=[dict(m) for m in maint],
        docs=[dict(d) for d in docs], inspections=[dict(i) for i in inspections],
        incidents=[dict(i) for i in incidents], trips=_trips_list(trips),
        fuel_total=dict(fuel_total), maint_total=dict(maint_total),
        vehicle_type_labels=VEHICLE_TYPE_LABELS, status_labels=VEHICLE_STATUS_LABELS,
        condition_labels=VEHICLE_CONDITION_LABELS,
        maintenance_type_labels=MAINTENANCE_TYPE_LABELS,
        incident_type_labels=INCIDENT_TYPE_LABELS, incident_status_labels=INCIDENT_STATUS_LABELS,
        doc_type_labels=DOC_TYPE_LABELS, inspection_result_labels=INSPECTION_RESULT_LABELS,
        trip_status_labels=TRIP_STATUS_LABELS,
    )

# ──────────────────────────────
# Chauffeurs
# ──────────────────────────────
@vehicles_bp.route('/vehicles/drivers')
@login_required
@permission_required('vehicles.view')
def drivers():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    drivers = conn.execute(
        "SELECT d.*, COUNT(v.id) vehicles_count FROM vehicle_drivers d "
        "LEFT JOIN vehicles v ON v.driver_id = d.id AND v.school_id = d.school_id "
        "WHERE d.school_id = ? GROUP BY d.id ORDER BY d.name",
        (school_id,),
    ).fetchall()
    licensed = 0
    for d in drivers:
        if _expiry_status(d['license_expiry'], 30)[0] and 'Expire' not in _expiry_status(d['license_expiry'], 30)[0]:
            licensed += 1
    return render_template('vehicles/drivers.html',
        page_title='Chauffeurs', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        drivers=[dict(d) for d in drivers],
        total_count=len(drivers),
        active_count=sum(1 for d in drivers if d['active']),
        licensed_count=licensed,
    )

@vehicles_bp.route('/vehicles/drivers/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def add_driver():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du chauffeur est obligatoire.', 'error')
            return redirect(url_for('vehicles.add_driver'))
        photo_url = None
        if 'photo' in request.files and request.files['photo'].filename:
            f = request.files['photo']
            ext = os.path.splitext(f.filename)[1].lower()
            if ext in config.ALLOWED_IMAGE_EXTENSIONS:
                upload_dir = config.UPLOADS_DIR / 'vehicles' / 'drivers'
                upload_dir.mkdir(parents=True, exist_ok=True)
                filename = secure_filename(f"driver_{school_id}_{int(datetime.now().timestamp())}{ext}")
                f.save(upload_dir / filename)
                photo_url = f"/static/uploads/vehicles/drivers/{filename}"
        conn.execute(
            "INSERT INTO vehicle_drivers(school_id, name, phone, license_number, license_expiry, photo_url, active, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, name, request.form.get('phone', '').strip() or None,
             request.form.get('license_number', '').strip() or None,
             request.form.get('license_expiry', '').strip() or None,
             photo_url, 1 if request.form.get('active', '1') == '1' else 0,
             request.form.get('notes', '').strip() or None),
        )
        conn.commit()
        flash('Chauffeur ajouté avec succès.', 'success')
        return redirect(url_for('vehicles.drivers'))
    return render_template('vehicles/driver_form.html',
        page_title='Ajouter un chauffeur', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), driver=None,
    )

@vehicles_bp.route('/vehicles/drivers/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def edit_driver(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    driver = conn.execute("SELECT * FROM vehicle_drivers WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not driver:
        flash('Chauffeur introuvable.', 'error')
        return redirect(url_for('vehicles.drivers'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du chauffeur est obligatoire.', 'error')
            return redirect(url_for('vehicles.edit_driver', id=id))
        photo_url = driver['photo_url']
        if 'photo' in request.files and request.files['photo'].filename:
            f = request.files['photo']
            ext = os.path.splitext(f.filename)[1].lower()
            if ext in config.ALLOWED_IMAGE_EXTENSIONS:
                upload_dir = config.UPLOADS_DIR / 'vehicles' / 'drivers'
                upload_dir.mkdir(parents=True, exist_ok=True)
                filename = secure_filename(f"driver_{school_id}_{int(datetime.now().timestamp())}{ext}")
                f.save(upload_dir / filename)
                photo_url = f"/static/uploads/vehicles/drivers/{filename}"
        conn.execute(
            "UPDATE vehicle_drivers SET name=?, phone=?, license_number=?, license_expiry=?, photo_url=?, active=?, notes=? WHERE id=?",
            (name, request.form.get('phone', '').strip() or None,
             request.form.get('license_number', '').strip() or None,
             request.form.get('license_expiry', '').strip() or None,
             photo_url, 1 if request.form.get('active', '1') == '1' else 0,
             request.form.get('notes', '').strip() or None, id),
        )
        conn.commit()
        flash('Chauffeur modifié avec succès.', 'success')
        return redirect(url_for('vehicles.drivers'))
    return render_template('vehicles/driver_form.html',
        page_title='Modifier un chauffeur', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), driver=dict(driver),
    )

@vehicles_bp.route('/vehicles/drivers/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def delete_driver(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("UPDATE vehicles SET driver_id = NULL WHERE driver_id = ?", (id,))
    conn.execute("UPDATE transport_circuits SET driver_id = NULL WHERE driver_id = ?", (id,))
    conn.execute("DELETE FROM vehicle_documents WHERE driver_id = ?", (id,))
    d = conn.execute("SELECT name FROM vehicle_drivers WHERE id = ?", (id,)).fetchone()
    conn.execute("DELETE FROM vehicle_drivers WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, user, f"le chauffeur {d['name'] if d else ''}", url_for('vehicles.drivers'), school_id)
    conn.commit()
    flash('Chauffeur supprimé.', 'success')
    return redirect(url_for('vehicles.drivers'))

@vehicles_bp.route('/vehicles/drivers/<int:id>')
@login_required
@permission_required('vehicles.view')
def driver_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    driver = conn.execute("SELECT * FROM vehicle_drivers WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not driver:
        flash('Chauffeur introuvable.', 'error')
        return redirect(url_for('vehicles.drivers'))
    driver = dict(driver)
    vehicles = conn.execute("SELECT * FROM vehicles WHERE driver_id = ? AND school_id = ?", (id, school_id)).fetchall()
    trips = conn.execute(
        "SELECT t.*, v.vehicle_number FROM transport_trips t JOIN vehicles v ON v.id = t.vehicle_id WHERE t.driver_id = ? ORDER BY t.trip_date DESC, t.id DESC LIMIT 50",
        (id,),
    ).fetchall()
    circuits = conn.execute("SELECT * FROM transport_circuits WHERE driver_id = ? AND school_id = ?", (id, school_id)).fetchall()
    docs = conn.execute("SELECT * FROM vehicle_documents WHERE driver_id = ? ORDER BY expires_at", (id,)).fetchall()
    license_label, license_cls = _expiry_status(driver.get('license_expiry'), 30)
    return render_template('vehicles/driver_detail.html',
        page_title='Profil chauffeur', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        driver=driver, vehicles=[dict(v) for v in vehicles],
        trips=_trips_list(trips), circuits=[dict(c) for c in circuits],
        docs=[dict(d) for d in docs], license_label=license_label, license_cls=license_cls,
        status_labels=VEHICLE_STATUS_LABELS, trip_status_labels=TRIP_STATUS_LABELS,
        doc_type_labels=DOC_TYPE_LABELS,
    )

# ──────────────────────────────
# Affectations véhicule <-> chauffeur
# ──────────────────────────────
@vehicles_bp.route('/vehicles/assignments')
@login_required
@permission_required('vehicles.view')
def assignments():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicles = conn.execute(
        "SELECT v.*, d.name AS driver_name_d, d.phone AS driver_phone_d FROM vehicles v LEFT JOIN vehicle_drivers d ON d.id = v.driver_id WHERE v.school_id = ? ORDER BY v.vehicle_number",
        (school_id,),
    ).fetchall()
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()
    unassigned = [dict(d) for d in drivers if not conn.execute("SELECT COUNT(*) c FROM vehicles WHERE driver_id = ?", (d['id'],)).fetchone()['c']]
    circuits = conn.execute("SELECT c.*, v.vehicle_number FROM transport_circuits c LEFT JOIN vehicles v ON v.id = c.vehicle_id WHERE c.school_id = ? ORDER BY c.name", (school_id,)).fetchall()
    return render_template('vehicles/assignments.html',
        page_title='Affectations', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles], drivers=[dict(d) for d in drivers],
        unassigned=unassigned, circuits=[dict(c) for c in circuits],
        status_labels=VEHICLE_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/assignments/assign', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def assign_driver():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    vehicle_id = request.form.get('vehicle_id')
    driver_id = request.form.get('driver_id')
    if vehicle_id and driver_id:
        conn.execute("UPDATE vehicles SET driver_id = ? WHERE id = ? AND school_id = ?", (driver_id, vehicle_id, school_id))
        conn.commit()
        flash('Chauffeur affecté au véhicule.', 'success')
    return redirect(url_for('vehicles.assignments'))

# ──────────────────────────────
# Transport scolaire (circuits, arrêts, inscriptions, trajets)
# ──────────────────────────────
@vehicles_bp.route('/vehicles/transport')
@login_required
@permission_required('vehicles.view')
def transport():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    circuits = conn.execute(
        "SELECT c.*, v.vehicle_number, v.plate, d.name AS driver_name, "
        "(SELECT COUNT(*) FROM transport_stops s WHERE s.circuit_id = c.id) stops_count, "
        "(SELECT COUNT(*) FROM transport_enrollments e WHERE e.circuit_id = c.id AND e.active = 1) enrolled_count "
        "FROM transport_circuits c "
        "LEFT JOIN vehicles v ON v.id = c.vehicle_id "
        "LEFT JOIN vehicle_drivers d ON d.id = c.driver_id "
        "WHERE c.school_id = ? ORDER BY c.name",
        (school_id,),
    ).fetchall()
    enrollments = conn.execute(
        "SELECT e.*, s.full_name, st.name AS stop_name, st.pickup_time, st2.name AS dropoff_name, c.name AS circuit_name "
        "FROM transport_enrollments e "
        "JOIN students s ON s.id = e.student_id "
        "LEFT JOIN transport_stops st ON st.id = e.pickup_stop_id "
        "LEFT JOIN transport_stops st2 ON st2.id = e.dropoff_stop_id "
        "JOIN transport_circuits c ON c.id = e.circuit_id "
        "WHERE e.active = 1 ORDER BY c.name, s.full_name",
    ).fetchall()
    return render_template('vehicles/transport.html',
        page_title='Transport scolaire', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        circuits=[dict(c) for c in circuits],
        enrollments=[dict(e) for e in enrollments],
        circuits_active=sum(1 for c in circuits if c['active']),
        total_stops=sum(c['stops_count'] for c in circuits),
        total_enrolled=len(enrollments),
    )

@vehicles_bp.route('/vehicles/transport/circuits/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.transport')
def add_circuit():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du circuit est obligatoire.', 'error')
            return redirect(url_for('vehicles.add_circuit'))
        cur = conn.execute(
            "INSERT INTO transport_circuits(school_id, name, vehicle_id, driver_id, start_time, end_time, active, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, name,
             int(request.form['vehicle_id']) if request.form.get('vehicle_id') else None,
             int(request.form['driver_id']) if request.form.get('driver_id') else None,
             request.form.get('start_time', '').strip() or None,
             request.form.get('end_time', '').strip() or None,
             1 if request.form.get('active', '1') == '1' else 0,
             request.form.get('notes', '').strip() or None),
        )
        circuit_id = cur.lastrowid
        # Stops inline
        labels = request.form.getlist('stop_name')
        times = request.form.getlist('stop_time')
        addresses = request.form.getlist('stop_address')
        for i, (lab, t) in enumerate(zip(labels, times)):
            if lab and lab.strip():
                conn.execute(
                    "INSERT INTO transport_stops(circuit_id, name, address, order_index, pickup_time) VALUES (?, ?, ?, ?, ?)",
                    (circuit_id, lab.strip(), (addresses[i] if i < len(addresses) else '').strip() or None, i, t.strip() or None),
                )
        conn.commit()
        flash('Circuit créé avec succès.', 'success')
        return redirect(url_for('vehicles.transport'))
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? AND status = 'active' ORDER BY vehicle_number", (school_id,)).fetchall()
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    return render_template('vehicles/circuit_form.html',
        page_title='Ajouter un circuit', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), circuit=None,
        vehicles=[dict(v) for v in vehicles], drivers=[dict(d) for d in drivers],
    )

@vehicles_bp.route('/vehicles/transport/circuits/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.transport')
def edit_circuit(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    circuit = conn.execute("SELECT * FROM transport_circuits WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not circuit:
        flash('Circuit introuvable.', 'error')
        return redirect(url_for('vehicles.transport'))
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash('Le nom du circuit est obligatoire.', 'error')
            return redirect(url_for('vehicles.edit_circuit', id=id))
        conn.execute(
            "UPDATE transport_circuits SET name=?, vehicle_id=?, driver_id=?, start_time=?, end_time=?, active=?, notes=? WHERE id=?",
            (name,
             int(request.form['vehicle_id']) if request.form.get('vehicle_id') else None,
             int(request.form['driver_id']) if request.form.get('driver_id') else None,
             request.form.get('start_time', '').strip() or None,
             request.form.get('end_time', '').strip() or None,
             1 if request.form.get('active', '1') == '1' else 0,
             request.form.get('notes', '').strip() or None, id),
        )
        conn.execute("DELETE FROM transport_stops WHERE circuit_id = ?", (id,))
        labels = request.form.getlist('stop_name')
        times = request.form.getlist('stop_time')
        addresses = request.form.getlist('stop_address')
        for i, (lab, t) in enumerate(zip(labels, times)):
            if lab and lab.strip():
                conn.execute(
                    "INSERT INTO transport_stops(circuit_id, name, address, order_index, pickup_time) VALUES (?, ?, ?, ?, ?)",
                    (id, lab.strip(), (addresses[i] if i < len(addresses) else '').strip() or None, i, t.strip() or None),
                )
        conn.commit()
        flash('Circuit modifié avec succès.', 'success')
        return redirect(url_for('vehicles.circuit_detail', id=id))
    stops = conn.execute("SELECT * FROM transport_stops WHERE circuit_id = ? ORDER BY order_index", (id,)).fetchall()
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? AND status = 'active' ORDER BY vehicle_number", (school_id,)).fetchall()
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    return render_template('vehicles/circuit_form.html',
        page_title='Modifier un circuit', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), circuit=dict(circuit),
        stops=[dict(s) for s in stops],
        vehicles=[dict(v) for v in vehicles], drivers=[dict(d) for d in drivers],
    )

@vehicles_bp.route('/vehicles/transport/circuits/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.transport')
def delete_circuit(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM transport_enrollments WHERE circuit_id = ?", (id,))
    conn.execute("DELETE FROM transport_stops WHERE circuit_id = ?", (id,))
    conn.execute("DELETE FROM transport_circuits WHERE id = ? AND school_id = ?", (id, school_id))
    conn.commit()
    flash('Circuit supprimé.', 'success')
    return redirect(url_for('vehicles.transport'))

@vehicles_bp.route('/vehicles/transport/circuits/<int:id>')
@login_required
@permission_required('vehicles.view')
def circuit_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    circuit = conn.execute(
        "SELECT c.*, v.vehicle_number, v.plate, d.name AS driver_name FROM transport_circuits c "
        "LEFT JOIN vehicles v ON v.id = c.vehicle_id LEFT JOIN vehicle_drivers d ON d.id = c.driver_id "
        "WHERE c.id = ? AND c.school_id = ?",
        (id, school_id),
    ).fetchone()
    if not circuit:
        flash('Circuit introuvable.', 'error')
        return redirect(url_for('vehicles.transport'))
    circuit = dict(circuit)
    stops = conn.execute("SELECT * FROM transport_stops WHERE circuit_id = ? ORDER BY order_index", (id,)).fetchall()
    enrollments = conn.execute(
        "SELECT e.*, s.full_name, st.name AS stop_name, st.pickup_time FROM transport_enrollments e "
        "JOIN students s ON s.id = e.student_id LEFT JOIN transport_stops st ON st.id = e.pickup_stop_id "
        "WHERE e.circuit_id = ? AND e.active = 1 ORDER BY s.full_name",
        (id,),
    ).fetchall()
    trips = conn.execute(
        "SELECT t.*, v.vehicle_number FROM transport_trips t LEFT JOIN vehicles v ON v.id = t.vehicle_id "
        "WHERE t.circuit_id = ? ORDER BY t.trip_date DESC, t.id DESC LIMIT 20",
        (id,),
    ).fetchall()
    return render_template('vehicles/circuit_detail.html',
        page_title='Circuit ' + circuit['name'], user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        circuit=circuit, stops=[dict(s) for s in stops],
        enrollments=[dict(e) for e in enrollments], trips=_trips_list(trips),
        trip_status_labels=TRIP_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/transport/stops/delete/<int:stop_id>', methods=['POST'])
@login_required
@permission_required('vehicles.transport')
def delete_stop(stop_id):
    conn = get_db()
    s = conn.execute("SELECT circuit_id FROM transport_stops WHERE id = ?", (stop_id,)).fetchone()
    if s:
        conn.execute("DELETE FROM transport_stops WHERE id = ?", (stop_id,))
        conn.commit()
    return redirect(url_for('vehicles.circuit_detail', id=s['circuit_id']))

@vehicles_bp.route('/vehicles/transport/enrollments/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.transport')
def add_enrollment():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        student_id = request.form.get('student_id')
        circuit_id = request.form.get('circuit_id')
        if not student_id or not circuit_id:
            flash('Sélectionnez un élève et un circuit.', 'error')
            return redirect(url_for('vehicles.add_enrollment'))
        conn.execute(
            "INSERT INTO transport_enrollments(student_id, circuit_id, pickup_stop_id, dropoff_stop_id, active) VALUES (?, ?, ?, ?, 1)",
            (student_id, circuit_id,
             int(request.form['pickup_stop_id']) if request.form.get('pickup_stop_id') else None,
             int(request.form['dropoff_stop_id']) if request.form.get('dropoff_stop_id') else None),
        )
        conn.commit()
        flash('Élève inscrit au transport.', 'success')
        return redirect(url_for('vehicles.transport'))
    students = conn.execute("SELECT * FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    circuits = conn.execute("SELECT * FROM transport_circuits WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()
    import json as _json
    stops_map = {}
    for c in circuits:
        stops_map[c['id']] = [dict(s) for s in conn.execute("SELECT id, name, pickup_time FROM transport_stops WHERE circuit_id = ? ORDER BY order_index", (c['id'],)).fetchall()]
    return render_template('vehicles/enrollment_form.html',
        page_title='Inscrire un élève', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        students=[dict(s) for s in students], circuits=[dict(c) for c in circuits],
        stops_json=_json.dumps({str(k): v for k, v in stops_map.items()}),
    )

@vehicles_bp.route('/vehicles/transport/enrollments/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.transport')
def delete_enrollment(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM transport_enrollments WHERE id = ?", (id,))
    conn.commit()
    flash('Inscription au transport retirée.', 'success')
    return redirect(url_for('vehicles.transport'))

@vehicles_bp.route('/vehicles/transport/trips')
@login_required
@permission_required('vehicles.view')
def trips():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    status = request.args.get('status', '')
    date_from = request.args.get('date_from', '')
    query = """SELECT t.*, v.vehicle_number, v.plate, d.name AS driver_name
               FROM transport_trips t
               JOIN vehicles v ON v.id = t.vehicle_id
               LEFT JOIN vehicle_drivers d ON d.id = t.driver_id
               WHERE t.school_id = ?"""
    params = [school_id]
    if status:
        query += " AND t.status = ?"
        params.append(status)
    if date_from:
        query += " AND t.trip_date = ?"
        params.append(date_from)
    query += " ORDER BY t.trip_date DESC, t.id DESC LIMIT 300"
    trips = _trips_list(conn.execute(query, params).fetchall())
    return render_template('vehicles/trips.html',
        page_title='Carnet de bord', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        trips=trips, current_status=status, current_date=date_from,
        total_count=len(trips),
        completed_count=sum(1 for t in trips if t['status'] == 'completed'),
        children_transported=sum(int(t['children_count'] or 0) for t in trips),
        total_km=sum(t['km_driven'] for t in trips),
        trip_status_labels=TRIP_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/transport/trips/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.transport')
def add_trip():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        vehicle_id = request.form.get('vehicle_id')
        if not vehicle_id:
            flash('Sélectionnez un véhicule.', 'error')
            return redirect(url_for('vehicles.add_trip'))
        trip_date = request.form.get('trip_date', '').strip() or date.today().strftime('%Y-%m-%d')
        km_start = _num(request.form.get('km_start', 0))
        km_end = _num(request.form.get('km_end', 0))
        if km_end > 0 and km_end < km_start:
            flash('Le kilométrage de fin doit être supérieur au kilométrage de départ.', 'error')
            return redirect(url_for('vehicles.add_trip'))
        km_driven = max(km_end - km_start, 0)
        avg_consumption = request.form.get('avg_consumption') or None
        estimated_fuel = None
        if avg_consumption and _num(avg_consumption) > 0 and km_driven > 0:
            estimated_fuel = round((_num(avg_consumption) / 100.0) * km_driven, 2)
        students = request.form.getlist('student_ids')
        children_count = len(students) or int(request.form.get('children_count', 0) or 0)
        cur = conn.execute(
            """INSERT INTO transport_trips(school_id, vehicle_id, driver_id, circuit_id, trip_date,
               departure_time, arrival_time, km_start, km_end, children_count, status, estimated_fuel, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (school_id, vehicle_id,
             int(request.form['driver_id']) if request.form.get('driver_id') else None,
             int(request.form['circuit_id']) if request.form.get('circuit_id') else None,
             trip_date,
             request.form.get('departure_time', '').strip() or None,
             request.form.get('arrival_time', '').strip() or None,
             km_start, km_end, children_count,
             request.form.get('status', 'completed'),
             estimated_fuel, request.form.get('notes', '').strip() or None),
        )
        trip_id = cur.lastrowid
        for sid in students:
            conn.execute("INSERT INTO transport_trip_students(trip_id, student_id, present) VALUES (?, ?, 1)", (trip_id, sid))
        conn.commit()
        flash('Trajet enregistré au carnet de bord.', 'success')
        return redirect(url_for('vehicles.trip_detail', id=trip_id))
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? AND status = 'active' ORDER BY vehicle_number", (school_id,)).fetchall()
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    circuits = conn.execute("SELECT * FROM transport_circuits WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    students = conn.execute("SELECT * FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('vehicles/trip_form.html',
        page_title='Nouveau trajet', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles], drivers=[dict(d) for d in drivers],
        circuits=[dict(c) for c in circuits], students=[dict(s) for s in students],
        trip_status_labels=TRIP_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/transport/trips/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.transport')
def edit_trip(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    trip = conn.execute("SELECT * FROM transport_trips WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not trip:
        flash('Trajet introuvable.', 'error')
        return redirect(url_for('vehicles.trips'))
    if request.method == 'POST':
        vehicle_id = request.form.get('vehicle_id')
        if not vehicle_id:
            flash('Sélectionnez un véhicule.', 'error')
            return redirect(url_for('vehicles.edit_trip', id=id))
        trip_date = request.form.get('trip_date', '').strip() or trip['trip_date']
        km_start = _num(request.form.get('km_start', 0))
        km_end = _num(request.form.get('km_end', 0))
        if km_end > 0 and km_end < km_start:
            flash('Le kilométrage de fin doit être supérieur au kilométrage de départ.', 'error')
            return redirect(url_for('vehicles.edit_trip', id=id))
        km_driven = max(km_end - km_start, 0)
        avg_consumption = request.form.get('avg_consumption') or None
        estimated_fuel = None
        if avg_consumption and _num(avg_consumption) > 0 and km_driven > 0:
            estimated_fuel = round((_num(avg_consumption) / 100.0) * km_driven, 2)
        students = request.form.getlist('student_ids')
        children_count = len(students) or int(request.form.get('children_count', 0) or 0)
        conn.execute(
            """UPDATE transport_trips SET vehicle_id=?, driver_id=?, circuit_id=?, trip_date=?, departure_time=?,
               arrival_time=?, km_start=?, km_end=?, children_count=?, status=?, estimated_fuel=?, notes=? WHERE id=?""",
            (vehicle_id,
             int(request.form['driver_id']) if request.form.get('driver_id') else None,
             int(request.form['circuit_id']) if request.form.get('circuit_id') else None,
             trip_date,
             request.form.get('departure_time', '').strip() or None,
             request.form.get('arrival_time', '').strip() or None,
             km_start, km_end, children_count,
             request.form.get('status', trip['status']),
             estimated_fuel, request.form.get('notes', '').strip() or None, id),
        )
        conn.execute("DELETE FROM transport_trip_students WHERE trip_id = ?", (id,))
        for sid in students:
            conn.execute("INSERT INTO transport_trip_students(trip_id, student_id, present) VALUES (?, ?, 1)", (id, sid))
        conn.commit()
        flash('Trajet modifié.', 'success')
        return redirect(url_for('vehicles.trip_detail', id=id))
    trip = dict(trip)
    selected = [r['student_id'] for r in conn.execute("SELECT student_id FROM transport_trip_students WHERE trip_id = ?", (id,)).fetchall()]
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? AND active = 1 ORDER BY name", (school_id,)).fetchall()
    circuits = conn.execute("SELECT * FROM transport_circuits WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()
    students = conn.execute("SELECT * FROM students WHERE school_id = ? ORDER BY full_name", (school_id,)).fetchall()
    return render_template('vehicles/trip_form.html',
        page_title='Modifier le trajet', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        trip=trip, selected_ids=selected,
        vehicles=[dict(v) for v in vehicles], drivers=[dict(d) for d in drivers],
        circuits=[dict(c) for c in circuits], students=[dict(s) for s in students],
        trip_status_labels=TRIP_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/transport/trips/<int:id>')
@login_required
@permission_required('vehicles.view')
def trip_detail(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    trip = conn.execute(
        "SELECT t.*, v.vehicle_number, v.plate, d.name AS driver_name, c.name AS circuit_name "
        "FROM transport_trips t "
        "JOIN vehicles v ON v.id = t.vehicle_id "
        "LEFT JOIN vehicle_drivers d ON d.id = t.driver_id "
        "LEFT JOIN transport_circuits c ON c.id = t.circuit_id "
        "WHERE t.id = ? AND t.school_id = ?",
        (id, school_id),
    ).fetchone()
    if not trip:
        flash('Trajet introuvable.', 'error')
        return redirect(url_for('vehicles.trips'))
    trip = dict(trip)
    trip['km_driven'] = max(_num(trip['km_end']) - _num(trip['km_start']), 0)
    students = conn.execute(
        "SELECT s.full_name, s.class_name FROM transport_trip_students ts "
        "JOIN students s ON s.id = ts.student_id WHERE ts.trip_id = ?",
        (id,),
    ).fetchall()
    fuel_costs = conn.execute(
        "SELECT * FROM vehicle_fuel WHERE vehicle_id = ? ORDER BY date DESC, id DESC LIMIT 5",
        (trip['vehicle_id'],),
    ).fetchall()
    return render_template('vehicles/trip_detail.html',
        page_title='Trajet du carnet de bord', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        trip=trip, students=[dict(s) for s in students],
        fuel_costs=[dict(f) for f in fuel_costs],
        trip_status_labels=TRIP_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/transport/trips/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.transport')
def delete_trip(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM transport_trip_students WHERE trip_id = ?", (id,))
    conn.execute("DELETE FROM transport_trips WHERE id = ? AND school_id = ?", (id, school_id))
    conn.commit()
    flash('Trajet supprimé.', 'success')
    return redirect(url_for('vehicles.trips'))

# ──────────────────────────────
# Carburant
# ──────────────────────────────
@vehicles_bp.route('/vehicles/fuel')
@login_required
@permission_required('vehicles.view')
def fuel():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle_id = request.args.get('vehicle_id', '')
    query = "SELECT f.*, v.vehicle_number, v.plate FROM vehicle_fuel f JOIN vehicles v ON v.id = f.vehicle_id WHERE f.school_id = ?"
    params = [school_id]
    if vehicle_id:
        query += " AND f.vehicle_id = ?"
        params.append(int(vehicle_id))
    query += " ORDER BY f.date DESC, f.id DESC LIMIT 300"
    rows = conn.execute(query, params).fetchall()
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    total_liters = sum(_num(r['liters']) for r in rows)
    total_cost = sum(_num(r['cost']) for r in rows)
    avg_price = (total_cost / total_liters) if total_liters else 0
    # Average consumption L/100km using completed trips
    month_key = date.today().strftime('%Y-%m')
    month_cost = conn.execute("SELECT COALESCE(SUM(cost),0) c, COALESCE(SUM(liters),0) l FROM vehicle_fuel WHERE school_id = ? AND substr(date,1,7) = ?", (school_id, month_key)).fetchone()
    return render_template('vehicles/fuel.html',
        page_title='Carburant', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fuel=[dict(r) for r in rows], vehicles=[dict(v) for v in vehicles],
        current_vehicle=vehicle_id,
        total_liters=round(total_liters, 1), total_cost=round(total_cost),
        avg_price=round(avg_price, 2) if avg_price else 0,
        month_cost=round(_num(month_cost['c'])), month_liters=round(_num(month_cost['l'])),
    )

@vehicles_bp.route('/vehicles/<int:vehicle_id>/fuel', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def add_fuel(vehicle_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (vehicle_id, school_id)).fetchone()
    if not vehicle:
        flash('Véhicule introuvable.', 'error')
        return redirect(url_for('vehicles.fuel'))
    if request.method == 'POST':
        liters = _num(request.form.get('liters', 0))
        if liters <= 0:
            flash('La quantité de carburant est invalide.', 'error')
            return redirect(url_for('vehicles.add_fuel', vehicle_id=vehicle_id))
        conn.execute(
            "INSERT INTO vehicle_fuel(school_id, vehicle_id, date, liters, cost, station, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_id, request.form.get('date', '') or date.today().strftime('%Y-%m-%d'), liters,
             _num(request.form.get('cost', 0)),
             request.form.get('station', '').strip() or None,
             request.form.get('notes', '').strip() or None),
        )
        conn.commit()
        flash('Carburant enregistré.', 'success')
        return redirect(url_for('vehicles.fuel'))
    return render_template('vehicles/fuel_form.html',
        page_title='Ajouter du carburant', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle),
    )

@vehicles_bp.route('/vehicles/fuel/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def edit_fuel(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    f = conn.execute("SELECT * FROM vehicle_fuel WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not f:
        flash('Relevé introuvable.', 'error')
        return redirect(url_for('vehicles.fuel'))
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ?", (f['vehicle_id'],)).fetchone()
    if request.method == 'POST':
        liters = _num(request.form.get('liters', 0))
        if liters <= 0:
            flash('La quantité de carburant est invalide.', 'error')
            return redirect(url_for('vehicles.edit_fuel', id=id))
        conn.execute(
            "UPDATE vehicle_fuel SET date=?, liters=?, cost=?, station=?, notes=? WHERE id=?",
            (request.form.get('date', '') or date.today().strftime('%Y-%m-%d'), liters,
             _num(request.form.get('cost', 0)),
             request.form.get('station', '').strip() or None,
             request.form.get('notes', '').strip() or None, id),
        )
        conn.commit()
        flash('Relevé modifié.', 'success')
        return redirect(url_for('vehicles.fuel'))
    return render_template('vehicles/fuel_form.html',
        page_title='Modifier un relevé de carburant', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle), record=dict(f),
    )

@vehicles_bp.route('/vehicles/fuel/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def delete_fuel(id):
    conn = get_db()
    conn.execute("DELETE FROM vehicle_fuel WHERE id = ?", (id,))
    conn.commit()
    flash('Relevé supprimé.', 'success')
    return redirect(url_for('vehicles.fuel'))

# ──────────────────────────────
# Entretien préventif
# ──────────────────────────────
@vehicles_bp.route('/vehicles/maintenance')
@login_required
@permission_required('vehicles.view')
def maintenance():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle_id = request.args.get('vehicle_id', '')
    mtype = request.args.get('type', '')
    query = "SELECT m.*, v.vehicle_number, v.plate FROM vehicle_maintenance m JOIN vehicles v ON v.id = m.vehicle_id WHERE m.school_id = ?"
    params = [school_id]
    if vehicle_id:
        query += " AND m.vehicle_id = ?"
        params.append(int(vehicle_id))
    if mtype:
        query += " AND m.maintenance_type = ?"
        params.append(mtype)
    query += " ORDER BY m.date DESC, m.id DESC LIMIT 300"
    rows = conn.execute(query, params).fetchall()
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    total_cost = sum(_num(r['cost']) for r in rows)
    month_cost = conn.execute("SELECT COALESCE(SUM(cost),0) c FROM vehicle_maintenance WHERE school_id = ? AND substr(date,1,7) = ?", (school_id, date.today().strftime('%Y-%m'))).fetchone()['c']
    return render_template('vehicles/maintenance.html',
        page_title='Entretien', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        maintenance=[dict(r) for r in rows], vehicles=[dict(v) for v in vehicles],
        current_vehicle=vehicle_id, current_type=mtype,
        total_cost=round(total_cost), month_cost=round(_num(month_cost)),
        count=len(rows),
        maintenance_type_labels=MAINTENANCE_TYPE_LABELS,
    )

@vehicles_bp.route('/vehicles/<int:vehicle_id>/maintenance', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def add_maintenance(vehicle_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (vehicle_id, school_id)).fetchone()
    if not vehicle:
        flash('Véhicule introuvable.', 'error')
        return redirect(url_for('vehicles.maintenance'))
    if request.method == 'POST':
        conn.execute(
            "INSERT INTO vehicle_maintenance(school_id, vehicle_id, maintenance_type, date, mileage, description, cost, next_due, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_id, request.form.get('maintenance_type', 'other'),
             request.form.get('date', '') or date.today().strftime('%Y-%m-%d'),
             _num(request.form.get('mileage', 0)) or None,
             request.form.get('description', '').strip() or None,
             _num(request.form.get('cost', 0)),
             request.form.get('next_due', '').strip() or None,
             request.form.get('notes', '').strip() or None),
        )
        conn.commit()
        flash('Entretien enregistré.', 'success')
        return redirect(url_for('vehicles.maintenance'))
    return render_template('vehicles/maintenance_form.html',
        page_title='Ajouter un entretien', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle),
        maintenance_type_labels=MAINTENANCE_TYPE_LABELS,
    )

@vehicles_bp.route('/vehicles/maintenance/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def edit_maintenance(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    m = conn.execute("SELECT * FROM vehicle_maintenance WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not m:
        flash('Entretien introuvable.', 'error')
        return redirect(url_for('vehicles.maintenance'))
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ?", (m['vehicle_id'],)).fetchone()
    if request.method == 'POST':
        conn.execute(
            "UPDATE vehicle_maintenance SET maintenance_type=?, date=?, mileage=?, description=?, cost=?, next_due=?, notes=? WHERE id=?",
            (request.form.get('maintenance_type', 'other'),
             request.form.get('date', '') or date.today().strftime('%Y-%m-%d'),
             _num(request.form.get('mileage', 0)) or None,
             request.form.get('description', '').strip() or None,
             _num(request.form.get('cost', 0)),
             request.form.get('next_due', '').strip() or None,
             request.form.get('notes', '').strip() or None, id),
        )
        conn.commit()
        flash('Entretien modifié.', 'success')
        return redirect(url_for('vehicles.maintenance'))
    return render_template('vehicles/maintenance_form.html',
        page_title='Modifier un entretien', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle), record=dict(m),
        maintenance_type_labels=MAINTENANCE_TYPE_LABELS,
    )

@vehicles_bp.route('/vehicles/maintenance/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def delete_maintenance(id):
    conn = get_db()
    conn.execute("DELETE FROM vehicle_maintenance WHERE id = ?", (id,))
    conn.commit()
    flash('Entretien supprimé.', 'success')
    return redirect(url_for('vehicles.maintenance'))

# ──────────────────────────────
# Assurance & documents
# ──────────────────────────────
@vehicles_bp.route('/vehicles/documents')
@login_required
@permission_required('vehicles.view')
def documents():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    docs = conn.execute(
        "SELECT d.*, v.vehicle_number, v.plate, d2.name AS driver_name FROM vehicle_documents d "
        "LEFT JOIN vehicles v ON v.id = d.vehicle_id "
        "LEFT JOIN vehicle_drivers d2 ON d2.id = d.driver_id "
        "WHERE d.school_id = ? ORDER BY d.expires_at",
        (school_id,),
    ).fetchall()
    docs = [dict(d) for d in docs]
    for d in docs:
        label, cls = _expiry_status(d.get('expires_at'), 30)
        d['expiry_label'], d['expiry_cls'] = label, cls
    return render_template('vehicles/documents.html',
        page_title='Assurance & documents', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        docs=docs,
        total_count=len(docs),
        expiring_count=sum(1 for d in docs if d['expiry_cls'] in ('badge-late', 'badge-unavailable')),
        ok_count=sum(1 for d in docs if d['expiry_cls'] == 'badge-available'),
        no_date_count=sum(1 for d in docs if not d['expiry_label']),
        doc_type_labels=DOC_TYPE_LABELS,
    )

@vehicles_bp.route('/vehicles/documents/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def add_document():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        doc_type = request.form.get('doc_type', 'assurance')
        vehicle_id = request.form.get('vehicle_id') or None
        driver_id = request.form.get('driver_id') or None
        if not vehicle_id and not driver_id:
            flash('Associez le document à un véhicule ou à un chauffeur.', 'error')
            return redirect(url_for('vehicles.add_document'))
        file_path = None
        original_name = None
        if 'file' in request.files and request.files['file'].filename:
            f = request.files['file']
            ext = os.path.splitext(f.filename)[1].lower()
            if ext in config.ALLOWED_DOC_EXTENSIONS or ext in config.ALLOWED_IMAGE_EXTENSIONS:
                upload_dir = config.UPLOADS_DIR / 'vehicle_documents'
                upload_dir.mkdir(parents=True, exist_ok=True)
                original_name = secure_filename(f.filename) or f.filename
                filename = secure_filename(f"doc_{doc_type}_{school_id}_{int(datetime.now().timestamp())}{ext}")
                f.save(upload_dir / filename)
                file_path = f"/static/uploads/vehicle_documents/{filename}"
        conn.execute(
            "INSERT INTO vehicle_documents(school_id, vehicle_id, driver_id, doc_type, title, file_path, original_name, expires_at, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_id, driver_id, doc_type,
             request.form.get('title', '').strip() or None,
             file_path, original_name,
             request.form.get('expires_at', '').strip() or None,
             request.form.get('notes', '').strip() or None),
        )
        conn.commit()
        flash('Document ajouté.', 'success')
        return redirect(url_for('vehicles.documents'))
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    drivers = conn.execute("SELECT * FROM vehicle_drivers WHERE school_id = ? ORDER BY name", (school_id,)).fetchall()
    return render_template('vehicles/document_form.html',
        page_title='Ajouter un document', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles], drivers=[dict(d) for d in drivers],
        doc_type_labels=DOC_TYPE_LABELS,
    )

@vehicles_bp.route('/vehicles/documents/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def delete_document(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    d = conn.execute("SELECT * FROM vehicle_documents WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not d:
        return redirect(url_for('vehicles.documents'))
    if d['file_path']:
        try:
            rel = d['file_path'].replace('/static/uploads/', '')
            fp = config.UPLOADS_DIR / rel
            if fp.exists():
                fp.unlink()
        except Exception:
            pass
    conn.execute("DELETE FROM vehicle_documents WHERE id = ?", (id,))
    notify_deletion(conn, user, "un document véhicule", url_for('vehicles.documents'), school_id)
    conn.commit()
    flash('Document supprimé.', 'success')
    return redirect(url_for('vehicles.documents'))

@vehicles_bp.route('/vehicles/documents/<int:id>/download')
@login_required
@permission_required('vehicles.view')
def download_document(id):
    user = session['user']
    conn = get_db()
    d = conn.execute("SELECT * FROM vehicle_documents WHERE id = ? AND school_id = ?", (id, user['school_id'])).fetchone()
    if not d or not d['file_path']:
        flash('Document introuvable.', 'error')
        return redirect(url_for('vehicles.documents'))
    rel = d['file_path'].replace('/static/uploads/', '')
    directory = config.UPLOADS_DIR / os.path.dirname(rel)
    filename = os.path.basename(rel)
    return send_from_directory(directory, filename, as_attachment=True, download_name=d['original_name'] or filename)

# ──────────────────────────────
# Contrôles techniques
# ──────────────────────────────
@vehicles_bp.route('/vehicles/inspections')
@login_required
@permission_required('vehicles.view')
def inspections():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    rows = conn.execute(
        "SELECT i.*, v.vehicle_number, v.plate FROM vehicle_inspections i JOIN vehicles v ON v.id = i.vehicle_id WHERE i.school_id = ? ORDER BY i.date DESC, i.id DESC LIMIT 300",
        (school_id,),
    ).fetchall()
    rows = [dict(r) for r in rows]
    for r in rows:
        label, cls = _expiry_status(r.get('next_due'), 30)
        r['next_label'], r['next_cls'] = label, cls
    return render_template('vehicles/inspections.html',
        page_title='Contrôles techniques', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        inspections=rows,
        total_count=len(rows),
        ok_count=sum(1 for r in rows if r['result'] == 'ok'),
        fail_count=sum(1 for r in rows if r['result'] == 'fail'),
        expiring_count=sum(1 for r in rows if r['next_cls'] in ('badge-late', 'badge-unavailable')),
        inspection_result_labels=INSPECTION_RESULT_LABELS,
    )

@vehicles_bp.route('/vehicles/inspections/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def add_inspection():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        vehicle_id = request.form.get('vehicle_id')
        if not vehicle_id:
            flash('Sélectionnez un véhicule.', 'error')
            return redirect(url_for('vehicles.add_inspection'))
        conn.execute(
            "INSERT INTO vehicle_inspections(school_id, vehicle_id, date, station, result, next_due, cost, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_id,
             request.form.get('date', '') or date.today().strftime('%Y-%m-%d'),
             request.form.get('station', '').strip() or None,
             request.form.get('result', 'pending'),
             request.form.get('next_due', '').strip() or None,
             _num(request.form.get('cost', 0)),
             request.form.get('notes', '').strip() or None),
        )
        if request.form.get('next_due', '').strip():
            conn.execute("UPDATE vehicles SET inspection_expiry = ? WHERE id = ?", (request.form.get('next_due', '').strip(), vehicle_id))
        conn.commit()
        flash('Contrôle technique enregistré.', 'success')
        return redirect(url_for('vehicles.inspections'))
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    return render_template('vehicles/inspection_form.html',
        page_title='Ajouter un contrôle technique', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles], inspection=None,
        inspection_result_labels=INSPECTION_RESULT_LABELS,
    )

@vehicles_bp.route('/vehicles/inspections/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def edit_inspection(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    insp = conn.execute("SELECT * FROM vehicle_inspections WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not insp:
        flash('Contrôle introuvable.', 'error')
        return redirect(url_for('vehicles.inspections'))
    if request.method == 'POST':
        conn.execute(
            "UPDATE vehicle_inspections SET date=?, station=?, result=?, next_due=?, cost=?, notes=? WHERE id=?",
            (request.form.get('date', '') or insp['date'],
             request.form.get('station', '').strip() or None,
             request.form.get('result', 'pending'),
             request.form.get('next_due', '').strip() or None,
             _num(request.form.get('cost', 0)),
             request.form.get('notes', '').strip() or None, id),
        )
        conn.commit()
        flash('Contrôle modifié.', 'success')
        return redirect(url_for('vehicles.inspections'))
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    return render_template('vehicles/inspection_form.html',
        page_title='Modifier un contrôle', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles], inspection=dict(insp),
        inspection_result_labels=INSPECTION_RESULT_LABELS,
    )

@vehicles_bp.route('/vehicles/inspections/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def delete_inspection(id):
    conn = get_db()
    conn.execute("DELETE FROM vehicle_inspections WHERE id = ?", (id,))
    conn.commit()
    flash('Contrôle supprimé.', 'success')
    return redirect(url_for('vehicles.inspections'))

# ──────────────────────────────
# Incidents
# ──────────────────────────────
@vehicles_bp.route('/vehicles/incidents')
@login_required
@permission_required('vehicles.view')
def incidents():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    rows = conn.execute(
        "SELECT i.*, v.vehicle_number, v.plate FROM vehicle_incidents i JOIN vehicles v ON v.id = i.vehicle_id WHERE i.school_id = ? ORDER BY i.date DESC, i.id DESC LIMIT 300",
        (school_id,),
    ).fetchall()
    return render_template('vehicles/incidents.html',
        page_title='Incidents', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        incidents=[dict(r) for r in rows],
        total_count=len(rows),
        open_count=sum(1 for r in rows if r['status'] == 'open'),
        in_progress_count=sum(1 for r in rows if r['status'] == 'in_progress'),
        resolved_count=sum(1 for r in rows if r['status'] == 'resolved'),
        total_cost=sum(_num(r['cost']) for r in rows),
        incident_type_labels=INCIDENT_TYPE_LABELS, incident_status_labels=INCIDENT_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/incidents/add', methods=['GET', 'POST'])
@login_required
@permission_required('vehicles.manage')
def add_incident():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        vehicle_id = request.form.get('vehicle_id')
        if not vehicle_id:
            flash('Sélectionnez un véhicule.', 'error')
            return redirect(url_for('vehicles.add_incident'))
        photo_url = None
        if 'photo' in request.files and request.files['photo'].filename:
            f = request.files['photo']
            ext = os.path.splitext(f.filename)[1].lower()
            if ext in config.ALLOWED_IMAGE_EXTENSIONS:
                upload_dir = config.UPLOADS_DIR / 'vehicle_incidents'
                upload_dir.mkdir(parents=True, exist_ok=True)
                filename = secure_filename(f"inc_{school_id}_{int(datetime.now().timestamp())}{ext}")
                f.save(upload_dir / filename)
                photo_url = f"/static/uploads/vehicle_incidents/{filename}"
        conn.execute(
            "INSERT INTO vehicle_incidents(school_id, vehicle_id, incident_type, date, description, status, photo_url, cost, resolution) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_id,
             request.form.get('incident_type', 'panne'),
             request.form.get('date', '') or date.today().strftime('%Y-%m-%d'),
             request.form.get('description', '').strip(),
             request.form.get('status', 'open'),
             photo_url, _num(request.form.get('cost', 0)),
             request.form.get('resolution', '').strip() or None),
        )
        conn.commit()
        flash('Incident déclaré.', 'success')
        return redirect(url_for('vehicles.incidents'))
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    return render_template('vehicles/incident_form.html',
        page_title='Déclarer un incident', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles],
        incident_type_labels=INCIDENT_TYPE_LABELS, incident_status_labels=INCIDENT_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/incidents/<int:id>/status', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def update_incident_status(id):
    conn = get_db()
    status = request.form.get('status', 'open')
    resolution = request.form.get('resolution', '').strip() or None
    conn.execute("UPDATE vehicle_incidents SET status = ?, resolution = ? WHERE id = ?", (status, resolution, id))
    conn.commit()
    flash('Statut de l\'incident mis à jour.', 'success')
    return redirect(url_for('vehicles.incidents'))

@vehicles_bp.route('/vehicles/incidents/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def delete_incident(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    i = conn.execute("SELECT * FROM vehicle_incidents WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if i and i['photo_url']:
        try:
            rel = i['photo_url'].replace('/static/uploads/', '')
            fp = config.UPLOADS_DIR / rel
            if fp.exists():
                fp.unlink()
        except Exception:
            pass
    conn.execute("DELETE FROM vehicle_incidents WHERE id = ?", (id,))
    conn.commit()
    flash('Incident supprimé.', 'success')
    return redirect(url_for('vehicles.incidents'))

# ──────────────────────────────
# Géolocalisation
# ──────────────────────────────
@vehicles_bp.route('/vehicles/gps')
@login_required
@permission_required('vehicles.view')
def gps():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    positions = []
    for v in vehicles:
        last = conn.execute(
            "SELECT * FROM vehicle_gps_logs WHERE vehicle_id = ? ORDER BY recorded_at DESC, id DESC LIMIT 1",
            (v['id'],),
        ).fetchone()
        positions.append({'vehicle': dict(v), 'log': dict(last) if last else None})
    today_trips = conn.execute(
        "SELECT t.*, v.vehicle_number FROM transport_trips t JOIN vehicles v ON v.id = t.vehicle_id "
        "WHERE t.school_id = ? AND t.trip_date = ? AND t.status != 'cancelled'",
        (school_id, date.today().strftime('%Y-%m-%d')),
    ).fetchall()
    return render_template('vehicles/gps.html',
        page_title='Géolocalisation', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        positions=positions, today_trips=[dict(t) for t in today_trips],
        trip_status_labels=TRIP_STATUS_LABELS,
    )

@vehicles_bp.route('/vehicles/gps/<int:vehicle_id>/log', methods=['POST'])
@login_required
@permission_required('vehicles.manage')
def gps_log(vehicle_id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    lat = request.form.get('lat', '')
    lng = request.form.get('lng', '')
    speed = _num(request.form.get('speed', 0))
    if not lat or not lng:
        flash('Position invalide.', 'error')
        return redirect(url_for('vehicles.gps'))
    conn.execute(
        "INSERT INTO vehicle_gps_logs(school_id, vehicle_id, lat, lng, speed, recorded_at) VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%S', 'now'))",
        (school_id, vehicle_id, float(lat), float(lng), speed),
    )
    conn.commit()
    flash('Position enregistrée.', 'success')
    return redirect(url_for('vehicles.gps'))

# ──────────────────────────────
# Rapports
# ──────────────────────────────
@vehicles_bp.route('/vehicles/reports')
@login_required
@permission_required('vehicles.view')
def reports():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    today = date.today()
    fuel_total = conn.execute("SELECT COALESCE(SUM(cost),0) cost, COALESCE(SUM(liters),0) liters FROM vehicle_fuel WHERE school_id = ?", (school_id,)).fetchone()
    maint_total = conn.execute("SELECT COALESCE(SUM(cost),0) cost, COUNT(*) count FROM vehicle_maintenance WHERE school_id = ?", (school_id,)).fetchone()
    insp_total = conn.execute("SELECT COALESCE(SUM(cost),0) cost FROM vehicle_inspections WHERE school_id = ?", (school_id,)).fetchone()
    inc_total = conn.execute("SELECT COALESCE(SUM(cost),0) cost FROM vehicle_incidents WHERE school_id = ?", (school_id,)).fetchone()

    months = []
    for i in range(5, -1, -1):
        y = today.year
        m = today.month - i
        while m <= 0:
            m += 12
            y -= 1
        months.append((y, m))
    monthly = []
    for y, m in months:
        month_key = f"{y:04d}-{m:02d}"
        f = conn.execute("SELECT COALESCE(SUM(cost),0) cost, COALESCE(SUM(liters),0) liters FROM vehicle_fuel WHERE school_id = ? AND substr(date,1,7) = ?", (school_id, month_key)).fetchone()
        mt = conn.execute("SELECT COALESCE(SUM(cost),0) cost FROM vehicle_maintenance WHERE school_id = ? AND substr(date,1,7) = ?", (school_id, month_key)).fetchone()
        monthly.append({'key': month_key, 'label': f"{m:02d}/{y}", 'fuel': round(_num(f['cost'])), 'maint': round(_num(mt['cost']))})

    per_vehicle = conn.execute("""
        SELECT v.id, v.vehicle_number, v.plate, v.vehicle_type, v.mileage,
            COALESCE(f.fuel_cost, 0) fuel_cost, COALESCE(f.liters, 0) liters,
            COALESCE(m.maint_cost, 0) maint_cost,
            COALESCE(i.insp_cost, 0) insp_cost, COALESCE(ic.inc_cost, 0) inc_cost,
            (SELECT COALESCE(SUM(km_end - km_start),0) FROM transport_trips WHERE vehicle_id = v.id AND status = 'completed') km_total
        FROM vehicles v
        LEFT JOIN (SELECT vehicle_id, SUM(cost) fuel_cost, SUM(liters) liters FROM vehicle_fuel WHERE school_id = ? GROUP BY vehicle_id) f ON f.vehicle_id = v.id
        LEFT JOIN (SELECT vehicle_id, SUM(cost) maint_cost FROM vehicle_maintenance WHERE school_id = ? GROUP BY vehicle_id) m ON m.vehicle_id = v.id
        LEFT JOIN (SELECT vehicle_id, SUM(cost) insp_cost FROM vehicle_inspections WHERE school_id = ? GROUP BY vehicle_id) i ON i.vehicle_id = v.id
        LEFT JOIN (SELECT vehicle_id, SUM(cost) inc_cost FROM vehicle_incidents WHERE school_id = ? GROUP BY vehicle_id) ic ON ic.vehicle_id = v.id
        WHERE v.school_id = ?
        ORDER BY v.vehicle_number
    """, (school_id, school_id, school_id, school_id, school_id)).fetchall()

    per_driver = conn.execute("""
        SELECT d.name, d.phone,
            (SELECT COUNT(*) FROM transport_trips t WHERE t.driver_id = d.id) trips_count,
            (SELECT COALESCE(SUM(km_end - km_start),0) FROM transport_trips t WHERE t.driver_id = d.id AND t.status = 'completed') km_total,
            (SELECT COALESCE(SUM(f.cost),0) FROM vehicles v JOIN vehicle_fuel f ON f.vehicle_id = v.id WHERE v.driver_id = d.id) fuel_cost
        FROM vehicle_drivers d WHERE d.school_id = ? ORDER BY d.name
    """, (school_id,)).fetchall()

    journal = conn.execute("""
        SELECT 'Carburant' type, v.vehicle_number, f.date, f.cost montant, f.liters detail FROM vehicle_fuel f JOIN vehicles v ON v.id = f.vehicle_id WHERE f.school_id = ?
        UNION ALL
        SELECT m.maintenance_type, v.vehicle_number, m.date, m.cost, m.description FROM vehicle_maintenance m JOIN vehicles v ON v.id = m.vehicle_id WHERE m.school_id = ?
        UNION ALL
        SELECT i.result, v.vehicle_number, i.date, i.cost, i.station FROM vehicle_inspections i JOIN vehicles v ON v.id = i.vehicle_id WHERE i.school_id = ?
        UNION ALL
        SELECT ic.incident_type, v.vehicle_number, ic.date, ic.cost, ic.description FROM vehicle_incidents ic JOIN vehicles v ON v.id = ic.vehicle_id WHERE ic.school_id = ?
        ORDER BY date DESC LIMIT 200
    """, (school_id, school_id, school_id, school_id)).fetchall()

    return render_template('vehicles/reports.html',
        page_title='Rapports - Véhicules', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        fuel_total=dict(fuel_total), maint_total=dict(maint_total),
        insp_total=dict(insp_total), inc_total=dict(inc_total),
        total_cost=round(_num(fuel_total['cost']) + _num(maint_total['cost']) + _num(insp_total['cost']) + _num(inc_total['cost'])),
        monthly=monthly,
        per_vehicle=[dict(r) for r in per_vehicle],
        per_driver=[dict(r) for r in per_driver],
        journal=[dict(r) for r in journal],
        vehicle_type_labels=VEHICLE_TYPE_LABELS,
        maintenance_type_labels=MAINTENANCE_TYPE_LABELS,
        incident_type_labels=INCIDENT_TYPE_LABELS,
        inspection_result_labels=INSPECTION_RESULT_LABELS,
    )
