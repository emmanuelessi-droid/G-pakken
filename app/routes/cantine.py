import time
from datetime import date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings

cantine_bp = Blueprint('cantine', __name__)

MENU_TYPE_LABELS = {
    'petit_dejeuner': 'Petit-dejeuner',
    'dejeuner': 'Dejeuner',
    'gouter': 'Gouter',
}

def _start_of_week(today=None):
    today = today or date.today()
    return today - timedelta(days=today.weekday())

def _end_of_week(today=None):
    return _start_of_week(today) + timedelta(days=6)

@cantine_bp.route('/cantine')
@login_required
@permission_required('cantine.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    today = date.today()
    today_str = today.strftime('%Y-%m-%d')
    week_start = _start_of_week(today).strftime('%Y-%m-%d')
    week_end = _end_of_week(today).strftime('%Y-%m-%d')

    stats = {
        'menus_week': conn.execute("SELECT COUNT(*) FROM cantine_menus WHERE school_id=? AND menu_date BETWEEN ? AND ?", (school_id, week_start, week_end)).fetchone()[0],
        'menus_today': conn.execute("SELECT COUNT(*) FROM cantine_menus WHERE school_id=? AND menu_date=?", (school_id, today_str)).fetchone()[0],
        'total': conn.execute("SELECT COUNT(*) FROM cantine_menus WHERE school_id=?", (school_id,)).fetchone()[0],
    }

    week_menus = conn.execute("""
        SELECT * FROM cantine_menus
        WHERE school_id=? AND menu_date BETWEEN ? AND ?
        ORDER BY menu_date, CASE menu_type WHEN 'petit_dejeuner' THEN 0 WHEN 'dejeuner' THEN 1 ELSE 2 END
    """, (school_id, week_start, week_end)).fetchall()
    menus_by_day = {}
    for m in week_menus:
        md = dict(m)
        md['type_label'] = MENU_TYPE_LABELS.get(md['menu_type'], md['menu_type'])
        menus_by_day.setdefault(md['menu_date'], []).append(md)

    menus_today = menus_by_day.get(today_str, [])

    by_type = conn.execute("""
        SELECT menu_type, COUNT(*) AS n FROM cantine_menus
        WHERE school_id=? AND menu_date BETWEEN ? AND ?
        GROUP BY menu_type ORDER BY n DESC
    """, (school_id, week_start, week_end)).fetchall()
    stats['by_type'] = [{'type': MENU_TYPE_LABELS.get(r['menu_type'], r['menu_type']), 'n': r['n']} for r in by_type]

    return render_template('cantine/index.html',
        page_title='Cantine', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        stats=stats, menus_by_day=menus_by_day, menus_today=menus_today,
        today_str=today_str, week_start=week_start, week_end=week_end,
        type_labels=MENU_TYPE_LABELS,
    )


@cantine_bp.route('/cantine/menus')
@login_required
@permission_required('cantine.view')
def menus():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    date_filter = request.args.get('date', '')
    type_filter = request.args.get('type', '')

    query = "SELECT * FROM cantine_menus WHERE school_id=?"
    params = [school_id]
    if date_filter:
        query += " AND menu_date=?"
        params.append(date_filter)
    if type_filter:
        query += " AND menu_type=?"
        params.append(type_filter)
    query += " ORDER BY menu_date DESC, id DESC"

    rows = conn.execute(query, params).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d['type_label'] = MENU_TYPE_LABELS.get(d['menu_type'], d['menu_type'])
        items.append(d)

    stats = {
        'total': conn.execute("SELECT COUNT(*) FROM cantine_menus WHERE school_id=?", (school_id,)).fetchone()[0],
        'semaine': conn.execute("SELECT COUNT(*) FROM cantine_menus WHERE school_id=? AND menu_date BETWEEN ? AND ?", (school_id, _start_of_week().strftime('%Y-%m-%d'), _end_of_week().strftime('%Y-%m-%d'))).fetchone()[0],
        'ajd': conn.execute("SELECT COUNT(*) FROM cantine_menus WHERE school_id=? AND menu_date=?", (school_id, date.today().strftime('%Y-%m-%d'))).fetchone()[0],
    }

    return render_template('cantine/menus.html',
        page_title='Menus de la cantine', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        items=items, stats=stats,
        date_filter=date_filter, type_filter=type_filter,
        type_labels=MENU_TYPE_LABELS, today=date.today().strftime('%Y-%m-%d'),
    )


@cantine_bp.route('/cantine/menus/add', methods=['GET', 'POST'])
@login_required
@permission_required('cantine.manage')
def add_menu():
    user = session['user']
    school_id = user['school_id']
    conn = get_db()

    if request.method == 'POST':
        menu_date = request.form.get('menu_date', '').strip()
        menu_type = request.form.get('menu_type', '').strip()
        entree = request.form.get('entree', '').strip()
        plat_principal = request.form.get('plat_principal', '').strip()
        accompagnement = request.form.get('accompagnement', '').strip()
        dessert = request.form.get('dessert', '').strip()
        notes = request.form.get('notes', '').strip()
        if not menu_date or not plat_principal:
            flash('La date et le plat principal sont requis.', 'error')
            return redirect(url_for('cantine.add_menu'))
        if menu_type not in MENU_TYPE_LABELS:
            menu_type = 'dejeuner'
        conn.execute(
            "INSERT INTO cantine_menus(school_id, menu_date, menu_type, entree, plat_principal, accompagnement, dessert, notes) VALUES (?,?,?,?,?,?,?,?)",
            (school_id, menu_date, menu_type, entree or None, plat_principal, accompagnement or None, dessert or None, notes or None))
        conn.commit()
        flash('Menu ajoute avec succes.', 'success')
        return redirect(url_for('cantine.menus', date=menu_date))

    return render_template('cantine/menu_form.html',
        page_title='Ajouter un menu', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        menu=None, type_labels=MENU_TYPE_LABELS, today=date.today().strftime('%Y-%m-%d'),
    )


@cantine_bp.route('/cantine/menus/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('cantine.manage')
def edit_menu(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    menu = conn.execute("SELECT * FROM cantine_menus WHERE id=? AND school_id=?", (id, school_id)).fetchone()
    if not menu:
        flash('Menu introuvable.', 'error')
        return redirect(url_for('cantine.menus'))

    if request.method == 'POST':
        menu_date = request.form.get('menu_date', '').strip()
        menu_type = request.form.get('menu_type', '').strip()
        entree = request.form.get('entree', '').strip()
        plat_principal = request.form.get('plat_principal', '').strip()
        accompagnement = request.form.get('accompagnement', '').strip()
        dessert = request.form.get('dessert', '').strip()
        notes = request.form.get('notes', '').strip()
        if not menu_date or not plat_principal:
            flash('La date et le plat principal sont requis.', 'error')
            return redirect(url_for('cantine.edit_menu', id=id))
        if menu_type not in MENU_TYPE_LABELS:
            menu_type = 'dejeuner'
        conn.execute(
            "UPDATE cantine_menus SET menu_date=?, menu_type=?, entree=?, plat_principal=?, accompagnement=?, dessert=?, notes=? WHERE id=?",
            (menu_date, menu_type, entree or None, plat_principal, accompagnement or None, dessert or None, notes or None, id))
        conn.commit()
        flash('Menu mis a jour.', 'success')
        return redirect(url_for('cantine.menus', date=menu_date))

    m = dict(menu)
    return render_template('cantine/menu_form.html',
        page_title='Modifier le menu', user=user, settings=fetch_settings(school_id),
        initials=get_user_initials(user['full_name']),
        menu=m, type_labels=MENU_TYPE_LABELS, today=date.today().strftime('%Y-%m-%d'),
    )


@cantine_bp.route('/cantine/menus/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('cantine.manage')
def delete_menu(id):
    conn = get_db()
    conn.execute("DELETE FROM cantine_menus WHERE id=? AND school_id=?", (id, session['user']['school_id']))
    conn.commit()
    flash('Menu supprime.', 'success')
    return redirect(url_for('cantine.menus'))
