from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings

roles_bp = Blueprint('roles', __name__)

MODULE_LABELS = {
    'dashboard': 'Tableau de bord',
    'students': 'Eleves',
    'parents': 'Parents',
    'staff': 'Personnel',
    'admissions': 'Inscriptions',
    'payments': 'Paiements',
    'online_payments': 'Paiements en ligne',
    'payroll': 'Paie',
    'communications': 'Communications',
    'planning': 'Planning',
    'pedagogy': 'Pedagogie',
    'bilans': 'Bilans',
    'notes': 'Notes',
    'cantine': 'Cantine',
    'library': 'Bibliotheque',
    'stock': 'Stock',
    'vehicles': 'Vehicules',
    'biometric': 'Biometrie',
    'messaging_parents': 'Messagerie parents',
    'messaging_staff': 'Messagerie personnel',
    'messaging': 'Centre de communication',
    'medical': 'Dossiers medicaux',
    'gallery': 'Galerie',
    'cahier': 'Cahier numerique',
    'settings': 'Parametres',
    'users': 'Utilisateurs',
    'roles': 'Roles & permissions',
    'reports': 'Rapports',
    'events': 'Evenements',
    'accounting': 'Comptabilite',
    'finance': 'Finance',
    'sirh': 'Ressources humaines',
    'hr_recruitment': 'RH - Recrutement',
    'hr_development': 'RH - Developpement',
    'hr_performance': 'RH - Performance',
    'hr_rewards': 'RH - Recompenses',
    'hr_schedules': 'RH - Horaires',
    'ai': 'Assistant IA',
}

def module_label(module):
    return MODULE_LABELS.get(module, module.replace('_', ' ').title())

def _roles_for_school(school_id):
    conn = get_db()
    roles = conn.execute(
        "SELECT * FROM roles WHERE school_id = ? ORDER BY is_system DESC, name", (school_id,)
    ).fetchall()
    perm_counts = dict(conn.execute(
        "SELECT role_id, COUNT(*) AS n FROM role_permissions GROUP BY role_id"
    ).fetchall())
    user_counts = dict(conn.execute(
        "SELECT role_id, COUNT(*) AS n FROM users WHERE role_id IS NOT NULL GROUP BY role_id"
    ).fetchall())
    out = []
    for r in roles:
        d = dict(r)
        d['perm_count'] = perm_counts.get(d['id'], 0)
        d['user_count'] = user_counts.get(d['id'], 0)
        out.append(d)
    return out

@roles_bp.route('/roles')
@login_required
@permission_required('roles.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    roles = _roles_for_school(school_id)
    stats = {
        'total': len(roles),
        'system': sum(1 for r in roles if r['is_system']),
        'custom': sum(1 for r in roles if not r['is_system']),
        'users_assigned': sum(r['user_count'] for r in roles),
    }
    return render_template('roles/index.html',
        page_title='Roles & permissions', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        roles=roles, stats=stats)


@roles_bp.route('/roles/add', methods=['GET', 'POST'])
@login_required
@permission_required('roles.manage')
def add_role():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        if not name:
            flash('Le nom du role est requis.', 'error')
            return redirect(url_for('roles.add_role'))
        duplicate = conn.execute(
            "SELECT id FROM roles WHERE school_id = ? AND LOWER(name) = LOWER(?)",
            (school_id, name)).fetchone()
        if duplicate:
            flash('Un role avec ce nom existe deja.', 'error')
            return redirect(url_for('roles.add_role'))
        conn.execute(
            "INSERT INTO roles(school_id, name, description, is_system) VALUES (?, ?, ?, 0)",
            (school_id, name, description or None))
        conn.commit()
        flash(f'Role "{name}" cree.', 'success')
        return redirect(url_for('roles.index'))

    return render_template('roles/role_form.html',
        page_title='Nouveau role', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), role=None)


@roles_bp.route('/roles/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('roles.manage')
def edit_role(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    role = conn.execute(
        "SELECT * FROM roles WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not role:
        flash('Role introuvable.', 'error')
        return redirect(url_for('roles.index'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        if not name:
            flash('Le nom du role est requis.', 'error')
            return redirect(url_for('roles.edit_role', id=id))
        duplicate = conn.execute(
            "SELECT id FROM roles WHERE school_id = ? AND LOWER(name) = LOWER(?) AND id != ?",
            (school_id, name, id)).fetchone()
        if duplicate:
            flash('Un role avec ce nom existe deja.', 'error')
            return redirect(url_for('roles.edit_role', id=id))
        if role['is_system']:
            conn.execute("UPDATE roles SET description = ? WHERE id = ?", (description or None, id))
            conn.commit()
            flash('Description du role systeme mise a jour.', 'success')
        else:
            conn.execute("UPDATE roles SET name = ?, description = ? WHERE id = ?",
                         (name, description or None, id))
            conn.commit()
            flash('Role mis a jour.', 'success')
        return redirect(url_for('roles.index'))

    return render_template('roles/role_form.html',
        page_title='Modifier le role', user=user, settings=settings,
        initials=get_user_initials(user['full_name']), role=dict(role))


@roles_bp.route('/roles/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('roles.manage')
def delete_role(id):
    conn = get_db()
    school_id = session['user']['school_id']
    role = conn.execute(
        "SELECT * FROM roles WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not role:
        flash('Role introuvable.', 'error')
        return redirect(url_for('roles.index'))
    if role['is_system']:
        flash('Impossible de supprimer un role systeme.', 'error')
        return redirect(url_for('roles.index'))
    count = conn.execute("SELECT COUNT(*) FROM users WHERE role_id = ?", (id,)).fetchone()[0]
    if count:
        flash(f'Impossible de supprimer ce role : {count} utilisateur(s) y sont rattaches.', 'error')
        return redirect(url_for('roles.index'))
    conn.execute("DELETE FROM roles WHERE id = ?", (id,))
    conn.commit()
    flash(f'Role "{role["name"]}" supprime.', 'success')
    return redirect(url_for('roles.index'))


@roles_bp.route('/roles/permissions/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('roles.manage')
def role_permissions(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    role = conn.execute(
        "SELECT * FROM roles WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not role:
        flash('Role introuvable.', 'error')
        return redirect(url_for('roles.index'))

    if request.method == 'POST':
        selected = set(request.form.getlist('permissions'))
        conn.execute("DELETE FROM role_permissions WHERE role_id = ?", (id,))
        if selected:
            placeholders = ','.join('?' * len(selected))
            perms = conn.execute(
                f"SELECT id FROM permissions WHERE code IN ({placeholders})", tuple(selected)).fetchall()
            conn.executemany(
                "INSERT OR IGNORE INTO role_permissions(role_id, permission_id) VALUES (?, ?)",
                [(id, p['id']) for p in perms])
        conn.commit()
        flash(f'Permissions du role "{role["name"]}" mises a jour.', 'success')
        return redirect(url_for('roles.index'))

    perms = conn.execute(
        "SELECT id, code, name, module, description FROM permissions ORDER BY module, code").fetchall()
    granted = {r['permission_id'] for r in conn.execute(
        "SELECT permission_id FROM role_permissions WHERE role_id = ?", (id,)).fetchall()}
    modules = []
    tmp = {}
    for p in perms:
        d = dict(p)
        d['granted'] = d['id'] in granted
        tmp.setdefault(d['module'], []).append(d)
    for module in sorted(tmp.keys()):
        perms_list = tmp[module]
        modules.append({
            'module': module,
            'label': module_label(module),
            'permissions': perms_list,
            'granted': sum(1 for x in perms_list if x['granted']),
        })

    return render_template('roles/permissions.html',
        page_title=f'Permissions : {role["name"]}', user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        role=dict(role), modules=modules, total_perms=len(perms), granted_count=len(granted))
