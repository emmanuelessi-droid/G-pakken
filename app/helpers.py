import html
from flask import request, session
from app.db import get_db

def esc(value):
    return html.escape(str(value or ""))

def nav_links(role, current_path):
    icon_map = {
        "Tableau de bord": "layout-dashboard",
        "Inscriptions": "user-plus",
        "Parents": "users",
        "Enfants": "graduation-cap",
        "Personnel": "briefcase",
        "Bibliotheque": "library",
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
            sub = [
                ("/pedagogie/normale", "book", "Enseignement normal"),
                ("/pedagogie/specialisee", "puzzle", "Enseignement specialise"),
                ("/pedagogie/bilan", "bar-chart-3", "Bilan des competences"),
                ("/pedagogie/exercices", "file-text", "Espace exercices"),
                ("/pedagogie/procedures", "list-checks", "Procedures"),
                ("/pedagogie/cantine", "utensils", "Cantine"),
                ("/pedagogie/tarifs", "banknote", "Tarifs"),
                ("/pedagogie/dossiers", "folder-open", "Documents d'inscription"),
                ("/pedagogie/medical", "heart-pulse", "Dossiers medicaux"),
            ]
            sub_html = "".join(
                f'<a class="nav-item {"active" if href == current_path else ""}" href="{href}"><i data-lucide="{icon}" width="15" height="15"></i>{label}</a>'
                for href, icon, label in sub
            )
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/pedagogie"><i data-lucide="book-open" width="18" height="18"></i>Pedagogie<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">{sub_html}</div>
            </div>""")
        elif label == "Planning et activites":
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/planning-activites"><i data-lucide="calendar" width="18" height="18"></i>Planning et activites<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">
                    <a class="nav-item {"active" if current_path == "/planning" else ""}" href="/planning"><i data-lucide="calendar-days" width="15" height="15"></i>Planning</a>
                    <a class="nav-item {"active" if current_path == "/activities" else ""}" href="/activities"><i data-lucide="sparkles" width="15" height="15"></i>Activites</a>
                </div>
            </div>""")
        elif label == "Personnel":
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/staff"><i data-lucide="briefcase" width="18" height="18"></i>Personnel<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">
                    <a class="nav-item {"active" if current_path == "/staff" else ""}" href="/staff"><i data-lucide="users" width="15" height="15"></i>Liste du personnel</a>
                    <a class="nav-item {"active" if current_path == "/staff/evaluations" else ""}" href="/staff/evaluations"><i data-lucide="clipboard-check" width="15" height="15"></i>Evaluations</a>
                    <a class="nav-item {"active" if current_path == "/staff/pointage" else ""}" href="/staff/pointage"><i data-lucide="clock" width="15" height="15"></i>Feuille de pointage</a>
                    <a class="nav-item {"active" if current_path == "/staff/permissions" else ""}" href="/staff/permissions"><i data-lucide="shield-check" width="15" height="15"></i>Permissions</a>
                </div>
            </div>""")
        elif label == "Comptabilite":
            rendered.append(f"""
            <div class="nav-group">
                <a class="nav-item" href="/accounting"><i data-lucide="landmark" width="18" height="18"></i>Comptabilite<i data-lucide="chevron-down" width="14" height="14" class="nav-chevron"></i></a>
                <div class="nav-submenu">
                    <a class="nav-item {"active" if current_path == "/accounting" else ""}" href="/accounting"><i data-lucide="bar-chart-3" width="15" height="15"></i>Tableau de bord</a>
                    <a class="nav-item {"active" if current_path == "/billing" else ""}" href="/billing"><i data-lucide="credit-card" width="15" height="15"></i>Facturation</a>
                    <a class="nav-item {"active" if current_path == "/payroll" else ""}" href="/payroll"><i data-lucide="wallet" width="15" height="15"></i>Paie</a>
                </div>
            </div>""")
        else:
            cls = "nav-item active" if href == current_path else "nav-item"
            icon = icon_map.get(label, "")
            rendered.append(f'<a class="{cls}" href="{href}"><i data-lucide="{icon}" width="18" height="18"></i>{label}</a>')
    rendered.append('<a class="nav-item" href="/logout"><i data-lucide="log-out" width="18" height="18"></i>Deconnexion</a>')
    return "".join(rendered)

def school_switcher(user):
    if user["role"] != "superadmin":
        return ""
    conn = get_db()
    schools = conn.execute("SELECT id, name, code FROM schools WHERE status = 'active' ORDER BY name").fetchall()
    options = ""
    for s in schools:
        sd = dict(s)
        selected = "selected" if int(sd["id"]) == int(user["school_id"]) else ""
        options += f'<option value="/switch-school/{sd["id"]}" {selected}>{esc(sd["name"])} ({esc(sd["code"])})</option>'
    return f"""
    <select class="school-switcher" onchange="window.location.href=this.value">
        {options}
    </select>"""

def notification_bell(current_path, school_id=1):
    conn = get_db()
    unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE is_read = 0 AND school_id = ?", (school_id,)).fetchone()[0]
    notifications = conn.execute("SELECT * FROM notifications WHERE is_read = 0 AND school_id = ? ORDER BY created_at DESC LIMIT 10", (school_id,)).fetchall()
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
    </script>"""
