from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion

vehicles_bp = Blueprint('vehicles', __name__)

@vehicles_bp.route('/vehicles')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicles = conn.execute("SELECT * FROM vehicles WHERE school_id = ? ORDER BY vehicle_number", (school_id,)).fetchall()
    return render_template('vehicles/index.html',
        page_title='Vehicules', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicles=[dict(v) for v in vehicles],
    )

@vehicles_bp.route('/vehicles/add', methods=['GET', 'POST'])
@login_required
def add_vehicle():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    if request.method == 'POST':
        vehicle_number = request.form.get('vehicle_number', '').strip()
        plate = request.form.get('plate', '').strip()
        if not vehicle_number or not plate:
            flash('Le numero du vehicule et la plaque sont obligatoires.', 'error')
            return render_template('vehicles/form.html',
                page_title='Ajouter un vehicule', user=user, settings=settings,
                initials=get_user_initials(user['full_name']), vehicle=None,
            )
        conn.execute(
            "INSERT INTO vehicles(school_id, vehicle_number, plate, capacity, driver_name, driver_license, driver_phone, driver_id_card, escort_name, insurance_info, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_number, plate, int(request.form.get('capacity', 1)),
             request.form.get('driver_name', '').strip() or None,
             request.form.get('driver_license', '').strip() or None,
             request.form.get('driver_phone', '').strip() or None,
             request.form.get('driver_id_card', '').strip() or None,
             request.form.get('escort_name', '').strip() or None,
             request.form.get('insurance_info', '').strip() or None,
             request.form.get('status', 'active')),
        )
        conn.commit()
        flash('Vehicule ajoute avec succes.', 'success')
        return redirect(url_for('vehicles.index'))
    return render_template('vehicles/form.html',
        page_title='Ajouter un vehicule', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=None,
    )

@vehicles_bp.route('/vehicles/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_vehicle(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not vehicle:
        flash('Vehicule introuvable.', 'error')
        return redirect(url_for('vehicles.index'))
    if request.method == 'POST':
        vehicle_number = request.form.get('vehicle_number', '').strip()
        plate = request.form.get('plate', '').strip()
        if not vehicle_number or not plate:
            flash('Le numero du vehicule et la plaque sont obligatoires.', 'error')
            return redirect(url_for('vehicles.edit_vehicle', id=id))
        conn.execute(
            "UPDATE vehicles SET vehicle_number=?, plate=?, capacity=?, driver_name=?, driver_license=?, driver_phone=?, driver_id_card=?, escort_name=?, insurance_info=?, status=? WHERE id=?",
            (vehicle_number, plate, int(request.form.get('capacity', 1)),
             request.form.get('driver_name', '').strip() or None,
             request.form.get('driver_license', '').strip() or None,
             request.form.get('driver_phone', '').strip() or None,
             request.form.get('driver_id_card', '').strip() or None,
             request.form.get('escort_name', '').strip() or None,
             request.form.get('insurance_info', '').strip() or None,
             request.form.get('status', 'active'), id),
        )
        conn.commit()
        flash('Vehicule modifie avec succes.', 'success')
        return redirect(url_for('vehicles.index'))
    return render_template('vehicles/form.html',
        page_title='Modifier un vehicule', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle),
    )

@vehicles_bp.route('/vehicles/delete/<int:id>', methods=['POST'])
@login_required
def delete_vehicle(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM vehicle_fuel WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM vehicle_maintenance WHERE vehicle_id = ?", (id,))
    conn.execute("DELETE FROM vehicles WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un vehicule", url_for('vehicles.index'), session['user']['school_id'])
    conn.commit()
    flash('Vehicule supprime.', 'success')
    return redirect(url_for('vehicles.index'))

@vehicles_bp.route('/vehicles/<int:vehicle_id>/fuel', methods=['GET', 'POST'])
@login_required
def add_fuel(vehicle_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (vehicle_id, school_id)).fetchone()
    if not vehicle:
        flash('Vehicule introuvable.', 'error')
        return redirect(url_for('vehicles.index'))
    if request.method == 'POST':
        liters = float(request.form.get('liters', 0))
        cost = float(request.form.get('cost', 0))
        if liters <= 0:
            flash('La quantite de carburant est invalide.', 'error')
            return redirect(url_for('vehicles.add_fuel', vehicle_id=vehicle_id))
        conn.execute(
            "INSERT INTO vehicle_fuel(school_id, vehicle_id, date, liters, cost, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_id, request.form.get('date', ''), liters, cost,
             request.form.get('notes', '').strip() or None),
        )
        conn.commit()
        flash('Carburant enregistre.', 'success')
        return redirect(url_for('vehicles.index'))
    return render_template('vehicles/fuel_form.html',
        page_title='Ajouter du carburant', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle),
    )

@vehicles_bp.route('/vehicles/<int:vehicle_id>/maintenance', methods=['GET', 'POST'])
@login_required
def add_maintenance(vehicle_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (vehicle_id, school_id)).fetchone()
    if not vehicle:
        flash('Vehicule introuvable.', 'error')
        return redirect(url_for('vehicles.index'))
    if request.method == 'POST':
        conn.execute(
            "INSERT INTO vehicle_maintenance(school_id, vehicle_id, maintenance_type, date, description, cost, next_due, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, vehicle_id, request.form.get('maintenance_type', 'other'),
             request.form.get('date', ''), request.form.get('description', '').strip() or None,
             float(request.form.get('cost', 0)), request.form.get('next_due', '').strip() or None,
             request.form.get('notes', '').strip() or None),
        )
        conn.commit()
        flash('Entretien enregistre.', 'success')
        return redirect(url_for('vehicles.index'))
    return render_template('vehicles/maintenance_form.html',
        page_title='Ajouter un entretien', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), vehicle=dict(vehicle),
    )

@vehicles_bp.route('/vehicles/dashboard')
@login_required
def expense_dashboard():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    total_fuel = conn.execute(
        "SELECT COALESCE(SUM(cost), 0) as total, COALESCE(SUM(liters), 0) as total_liters FROM vehicle_fuel WHERE school_id = ?",
        (school_id,),
    ).fetchone()

    maintenance_by_type = conn.execute(
        "SELECT maintenance_type, COALESCE(SUM(cost), 0) as total, COUNT(*) as count FROM vehicle_maintenance WHERE school_id = ? GROUP BY maintenance_type ORDER BY total DESC",
        (school_id,),
    ).fetchall()

    per_vehicle = conn.execute("""
        SELECT v.id, v.vehicle_number, v.plate,
            COALESCE(f.fuel_cost, 0) as fuel_cost,
            COALESCE(m.maint_cost, 0) as maint_cost
        FROM vehicles v
        LEFT JOIN (SELECT vehicle_id, SUM(cost) as fuel_cost FROM vehicle_fuel WHERE school_id = ? GROUP BY vehicle_id) f ON f.vehicle_id = v.id
        LEFT JOIN (SELECT vehicle_id, SUM(cost) as maint_cost FROM vehicle_maintenance WHERE school_id = ? GROUP BY vehicle_id) m ON m.vehicle_id = v.id
        WHERE v.school_id = ?
        ORDER BY v.vehicle_number
    """, (school_id, school_id, school_id)).fetchall()

    recent = conn.execute("""
        SELECT 'Carburant' as type, v.vehicle_number, f.date, f.cost, f.liters, f.notes
        FROM vehicle_fuel f JOIN vehicles v ON v.id = f.vehicle_id
        WHERE f.school_id = ?
        UNION ALL
        SELECT vm.maintenance_type, v.vehicle_number, vm.date, vm.cost, NULL, vm.description
        FROM vehicle_maintenance vm JOIN vehicles v ON v.id = vm.vehicle_id
        WHERE vm.school_id = ?
        ORDER BY date DESC LIMIT 100
    """, (school_id, school_id)).fetchall()

    maint_total = sum(r['total'] for r in maintenance_by_type)
    return render_template('vehicles/dashboard.html',
        page_title='Tableau de bord depenses', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        total_fuel=dict(total_fuel),
        maintenance_by_type=[dict(r) for r in maintenance_by_type],
        maint_total=maint_total,
        per_vehicle=[dict(r) for r in per_vehicle],
        recent=[dict(r) for r in recent],
    )

@vehicles_bp.route('/vehicles/<int:vehicle_id>/detail')
@login_required
def detail(vehicle_id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    vehicle = conn.execute("SELECT * FROM vehicles WHERE id = ? AND school_id = ?", (vehicle_id, school_id)).fetchone()
    if not vehicle:
        flash('Vehicule introuvable.', 'error')
        return redirect(url_for('vehicles.index'))
    fuel = conn.execute("SELECT * FROM vehicle_fuel WHERE vehicle_id = ? ORDER BY date DESC LIMIT 50", (vehicle_id,)).fetchall()
    maint = conn.execute("SELECT * FROM vehicle_maintenance WHERE vehicle_id = ? ORDER BY date DESC LIMIT 50", (vehicle_id,)).fetchall()
    return render_template('vehicles/detail.html',
        page_title='Details du vehicule', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        vehicle=dict(vehicle), fuel=[dict(f) for f in fuel],
        maintenance=[dict(m) for m in maint],
    )
