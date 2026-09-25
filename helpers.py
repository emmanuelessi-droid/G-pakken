import html
import sqlite3

from auth import generate_csrf_token
from db import db_connection


def esc(value):
    return html.escape(str(value or ""))


def notification_bell(current_path: str, school_id=1):
    conn = db_connection()
    unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE is_read = 0 AND school_id = ?", (school_id,)).fetchone()[0]
    notifications = conn.execute("SELECT * FROM notifications WHERE is_read = 0 AND school_id = ? ORDER BY created_at DESC LIMIT 10", (school_id,)).fetchall()
    conn.close()
    bell_class = "notification-bell active" if unread > 0 else "notification-bell"
    badge = f"<span class='notif-badge'>{unread}</span>" if unread > 0 else ""
    items = ""
    icons = {"borrow_request": "book-open", "payment_request": "credit-card", "admission": "user-plus", "suggestion": "lightbulb"}
    for n in notifications:
        nd = dict(n)
        icon = icons.get(nd["type"], "bell")
        items += f"<a class='notif-item' href='{esc(nd['link'])}'><i data-lucide='{icon}' width='14' height='14'></i><div class='notif-content'><span>{esc(nd['message'])}</span><small>{esc(nd['created_at'][:16])}</small></div></a>"
    if not items:
        items = "<div class='notif-empty'>Aucune notification</div>"
    return f"""
    <div class="notif-dropdown" id="notif-dropdown">
        <button class="{bell_class}" onclick="toggleNotif()"><i data-lucide="bell" width="18" height="18"></i>{badge}</button>
        <div class="notif-panel" id="notif-panel">
            <div class="notif-panel-head"><strong>Notifications</strong><a class="notif-mark-all" href="/notif/read-all" onclick="event.stopPropagation()">Tout marquer lu</a></div>
            <div class="notif-list">{items}</div>
        </div>
    </div>
    <script>
    function toggleNotif() {{
        var panel = document.getElementById('notif-panel');
        panel.classList.toggle('show');
    }}
    document.addEventListener('click', function(e) {{
        var dd = document.getElementById('notif-dropdown');
        if (dd && !dd.contains(e.target)) {{
            var panel = document.getElementById('notif-panel');
            if (panel) panel.classList.remove('show');
        }}
    }});
    </script>
    """


def create_notification(conn, ntype, message, link, school_id=1):
    conn.execute("INSERT INTO notifications(type, message, link, school_id) VALUES (?, ?, ?, ?)", (ntype, message, link, school_id))


def notify_deletion(conn, user, item_label, link='', school_id=1):
    try:
        name = user.get('full_name', user.get('username', 'Un utilisateur'))
        create_notification(conn, 'delete', f"{name} a supprime {item_label}", link, school_id)
    except Exception:
        pass


def school_switcher(user):
    if user["role"] != "superadmin":
        return ""
    conn = db_connection()
    schools = conn.execute("SELECT id, name, code FROM schools WHERE status = 'active' ORDER BY name").fetchall()
    conn.close()
    options = ""
    for s in schools:
        sd = dict(s)
        selected = "selected" if int(sd["id"]) == int(user["school_id"]) else ""
        options += f'<option value="/switch-school/{sd["id"]}" {selected}>{esc(sd["name"])} ({esc(sd["code"])})</option>'
    return f"""
    <select class="school-switcher" onchange="window.location.href=this.value">
        {options}
    </select>
    """


def nav_links(role: str, current_path: str):
    icon_map = {
        "Tableau de bord": "layout-dashboard",
        "Inscriptions": "user-plus",
        "Parents": "users",
        "Enfants": "graduation-cap",
        "Personnel": "briefcase",
        "Bibliotheque": "library",
        "Stock": "package",
        "Vehicules": "truck",
        "Planning et activites": "calendar",
        "Planning": "calendar-days",
        "Activites": "sparkles",
        "Facturation": "credit-card",
        "Galerie": "image",
        "Parametres": "settings",
        "Espace parents": "user",
        "Communications": "message-square",
        "Suggestions": "lightbulb",
        "Pakken Event": "party-popper",
        "Ecoles": "building-2",
        "Pedagogie": "book-open",
        "Deconnexion": "log-out",
    }
    links = [
        ("/dashboard", "Tableau de bord"),
        ("/admissions", "Inscriptions"),
        ("/parents", "Parents"),
        ("/students", "Enfants"),
        ("/staff", "Personnel"),
        ("/library", "Bibliotheque"),
        ("/stock", "Stock"),
        ("/vehicles", "Vehicules"),
        ("/planning-activites", "Planning et activites"),
        ("/accounting", "Comptabilite"),
        ("/gallery", "Galerie"),
        ("/communications", "Communications"),
        ("/suggestions", "Suggestions"),
        ("/pakken-event", "Pakken Event"),
        ("/pedagogie", "Pedagogie"),
        ("/settings", "Parametres"),
        ("/parents-space", "Espace parents"),
    ]
    if role == "superadmin":
        links.insert(1, ("/schools", "Ecoles"))
    rendered = []
    for href, label in links:
        if label == "Pedagogie":
            active_normale = "active" if current_path == "/pedagogie/normale" else ""
            active_specialisee = "active" if current_path == "/pedagogie/specialisee" else ""
            active_bilan = "active" if current_path == "/pedagogie/bilan" else ""
            active_exercices = "active" if current_path == "/pedagogie/exercices" else ""
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/pedagogie"><i data-lucide="book-open" width="18" height="18"></i>Pedagogie<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">
                    <a class="nav-item {active_normale}" href="/pedagogie/normale"><i data-lucide="book" width="15" height="15"></i>Enseignement général</a>
                    <a class="nav-item {active_specialisee}" href="/pedagogie/specialisee"><i data-lucide="puzzle" width="15" height="15"></i>Enseignement spécialisé</a>
                    <a class="nav-item {active_bilan}" href="/pedagogie/bilan"><i data-lucide="bar-chart-3" width="15" height="15"></i>Bilan des competences</a>
                    <a class="nav-item {active_exercices}" href="/pedagogie/exercices"><i data-lucide="file-text" width="15" height="15"></i>Espace exercices</a>
                    <a class="nav-item {"active" if current_path == "/pedagogie/procedures" else ""}" href="/pedagogie/procedures"><i data-lucide="list-checks" width="15" height="15"></i>Procedures</a>
                    <a class="nav-item {"active" if current_path == "/pedagogie/cantine" else ""}" href="/pedagogie/cantine"><i data-lucide="utensils" width="15" height="15"></i>Cantine</a>
                    <a class="nav-item {"active" if current_path == "/pedagogie/tarifs" else ""}" href="/pedagogie/tarifs"><i data-lucide="banknote" width="15" height="15"></i>Tarifs</a>
                    <a class="nav-item {"active" if current_path == "/pedagogie/dossiers" else ""}" href="/pedagogie/dossiers"><i data-lucide="folder-open" width="15" height="15"></i>Documents d'inscription</a>
                    <a class="nav-item {"active" if current_path == "/pedagogie/medical" else ""}" href="/pedagogie/medical"><i data-lucide="heart-pulse" width="15" height="15"></i>Dossiers medicaux</a>
                </div>
            </div>""")
        elif label == "Planning et activites":
            active_planning = "active" if current_path == "/planning" else ""
            active_activities = "active" if current_path == "/activities" else ""
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/planning-activites"><i data-lucide="calendar" width="18" height="18"></i>Planning et activites<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">
                    <a class="nav-item {active_planning}" href="/planning"><i data-lucide="calendar-days" width="15" height="15"></i>Planning</a>
                    <a class="nav-item {active_activities}" href="/activities"><i data-lucide="sparkles" width="15" height="15"></i>Activites</a>
                </div>
            </div>""")
        elif label == "Personnel":
            active_staff = "active" if current_path == "/staff" else ""
            active_evals = "active" if current_path == "/staff/evaluations" else ""
            active_ptg = "active" if current_path == "/staff/pointage" else ""
            active_perms = "active" if current_path == "/staff/permissions" else ""
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/staff"><i data-lucide="briefcase" width="18" height="18"></i>Personnel<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">
                    <a class="nav-item {active_staff}" href="/staff"><i data-lucide="users" width="15" height="15"></i>Liste du personnel</a>
                    <a class="nav-item {active_evals}" href="/staff/evaluations"><i data-lucide="clipboard-check" width="15" height="15"></i>Evaluations</a>
                    <a class="nav-item {active_ptg}" href="/staff/pointage"><i data-lucide="clock" width="15" height="15"></i>Feuille de pointage</a>
                    <a class="nav-item {active_perms}" href="/staff/permissions"><i data-lucide="shield-check" width="15" height="15"></i>Permissions</a>
                </div>
            </div>""")
        elif label == "Comptabilite":
            active_billing = "active" if current_path == "/billing" else ""
            active_payroll = "active" if current_path == "/payroll" else ""
            active_acc_dashboard = "active" if current_path == "/accounting" else ""
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/accounting"><i data-lucide="landmark" width="18" height="18"></i>Comptabilite<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">
                    <a class="nav-item {active_acc_dashboard}" href="/accounting"><i data-lucide="bar-chart-3" width="15" height="15"></i>Tableau de bord</a>
                    <a class="nav-item {active_billing}" href="/billing"><i data-lucide="credit-card" width="15" height="15"></i>Facturation</a>
                    <a class="nav-item {active_payroll}" href="/payroll"><i data-lucide="wallet" width="15" height="15"></i>Paie</a>
                </div>
            </div>""")
        else:
            cls = "nav-item active" if href == current_path else "nav-item"
            icon = icon_map.get(label, "")
            rendered.append(f'<a class="{cls}" href="{href}"><i data-lucide="{icon}" width="18" height="18"></i>{label}</a>')
    rendered.append('<a class="nav-item" href="/logout"><i data-lucide="log-out" width="18" height="18"></i>Deconnexion</a>')
    return "".join(rendered)


def render_layout(title: str, body: str, user: sqlite3.Row | None = None, message: str = "", csrf_token: str = ""):
    school_name = "Maison Pakken"
    school_logo_url = "/static/maison.png"
    if user and user.get("school_id"):
        conn = db_connection()
        school = conn.execute("SELECT name FROM schools WHERE id = ?", (user["school_id"],)).fetchone()
        if school:
            school_name = school["name"]
        logo = conn.execute("SELECT value FROM settings WHERE school_id = ? AND key = 'school_logo_url'", (user["school_id"],)).fetchone()
        if logo and logo["value"]:
            school_logo_url = logo["value"]
        conn.close()
    current_path = "/"
    if user:
        current_path = user.get("current_path", "/")
    alert = f'<div class="alert">{esc(message)}</div>' if message else ""
    if not user:
        return f"""<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{esc(title)} | {school_name}</title>
    <link rel="stylesheet" href="/static/style.css">
    <script src="https://unpkg.com/lucide@latest"></script>
</head>
<body class="login-body">
    <div class="login-backdrop"></div>
    <main class="login-shell">
        {alert}
        {body}
    </main>
    <script>lucide.createIcons();</script>
</body>
</html>"""

    initials = "".join(w[0].upper() for w in user["full_name"].split() if w)[:2]
    token = csrf_token if csrf_token else generate_csrf_token(user["id"])
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{esc(title)} | {school_name}</title>
    <link rel="stylesheet" href="/static/style.css">
    <script src="https://unpkg.com/lucide@latest"></script>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js"></script>
</head>
<body>
<div class="app-shell">
    <aside class="sidebar">
        <div class="brand-block">
            <img class="brand-logo" src="{esc(school_logo_url)}" alt="Logo">
            <div>
                <div class="brand-name">{school_name}</div>
                <p class="brand-subtitle">Gestion scolaire</p>
            </div>
        </div>
        <nav class="nav-links">
            {nav_links(user["role"], current_path)}
        </nav>
        <div class="sidebar-note">
            <p>Annee scolaire {esc(user["school_year"])}</p>
        </div>
    </aside>
    <div class="main-shell">
        <header class="topbar">
            <div class="topbar-year">
                <span>Gestion</span>
                <strong>{esc(title)}</strong>
            </div>
            <div class="topbar-actions">
                {school_switcher(user)}
                <div class="user-chip">
                    <div class="avatar">{initials}</div>
                    <span>{esc(user["full_name"])}</span>
                </div>
                {notification_bell(user.get("current_path", ""), user["school_id"])}
            </div>
        </header>
        <section class="content">
            {alert}
            {body}
        </section>
    </div>
</div>
{f'<input type="hidden" id="_csrf_token" value="{esc(csrf_token)}">' if csrf_token else ""}
<script>lucide.createIcons();</script>
{f'''<script>
document.addEventListener('DOMContentLoaded', function() {{
    var csrfToken = document.getElementById('_csrf_token');
    if (csrfToken) {{
        var token = csrfToken.value;
        document.querySelectorAll('form[method="POST"]').forEach(function(form) {{
            if (!form.querySelector('input[name="_csrf_token"]')) {{
                var input = document.createElement('input');
                input.type = 'hidden';
                input.name = '_csrf_token';
                input.value = token;
                form.appendChild(input);
            }}
        }});
    }}
}});
</script>''' if csrf_token else ""}
</body>
</html>"""
