import os
import json
import secrets
from pathlib import Path
from flask import Flask, session, request, abort
from flask_cors import CORS
import config
import db as db_module
from app.db import close_db

def _generate_csrf_token():
    if '_csrf_token' not in session:
        session['_csrf_token'] = secrets.token_hex(32)
    return session['_csrf_token']

def _validate_csrf():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        endpoint = request.endpoint or ''
        if endpoint.startswith('auth.') or endpoint.startswith('api.') or endpoint.startswith('api_mobile.') or endpoint == 'service_worker' or endpoint in ('biometric.webhook', 'biometric.api_status', 'biometric.device_status', 'ai.ask', 'payment_gateway.wave_webhook', 'online_payments.webhook'):
            return
        token = request.form.get('_csrf_token') or request.headers.get('X-CSRF-Token', '')
        if not token or not secrets.compare_digest(token, session.get('_csrf_token', '')):
            abort(403, description='CSRF token invalide ou manquant. Veuillez rafraichir la page et reessayer.')

# Upload subfolders that must NOT be served directly by the web server.
# Files in these folders are only accessible through authenticated download routes.
PROTECTED_UPLOAD_FOLDERS = (
    '/static/uploads/hr_documents/',
    '/static/uploads/staff_documents/',
    '/static/uploads/staff_docs/',
    '/static/uploads/student_documents/',
    '/static/uploads/messages/',
    '/static/uploads/recruitment/',
    '/static/uploads/accounting/',
    '/static/uploads/admissions/documents/',
    '/static/uploads/assessments/',
    '/static/uploads/cahier_textes/',
)

def _block_protected_uploads():
    path = request.path
    if path.startswith(PROTECTED_UPLOAD_FOLDERS):
        abort(404)

def _security_headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    if request.endpoint and request.endpoint.startswith('static'):
        response.headers.setdefault('Cache-Control', 'public, max-age=3600')
    return response

def create_app():
    app = Flask(__name__, static_folder=str(config.STATIC_DIR), static_url_path='/static')
    app.secret_key = config.SECRET_KEY
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.getenv('APP_ENV', 'development') == 'production',
        PERMANENT_SESSION_LIFETIME=config.SESSION_TTL,
        MAX_CONTENT_LENGTH=config.MAX_UPLOAD_SIZE,
        STATIC_DIR=str(config.STATIC_DIR),
        DATA_DIR=str(config.DATA_DIR),
        UPLOADS_DIR=str(config.UPLOADS_DIR),
        DB_PATH=str(config.DB_PATH),
    )

    db_module.init_db()
    app.teardown_appcontext(close_db)
    app.before_request(_validate_csrf)
    app.before_request(_block_protected_uploads)
    app.after_request(_security_headers)
    # Restrict CORS to an explicit allowlist (no wildcard + credentials).
    _cors_origins = [o.strip() for o in os.getenv('ALLOWED_ORIGINS', '').split(',') if o.strip()]
    if not _cors_origins and os.getenv('APP_ENV', 'development') == 'development':
        # Defaults pour le developpement (Expo web + acces LAN) ; en production,
        # definir ALLOWED_ORIGINS explicitement.
        _cors_origins = [
            'http://localhost:8081', 'http://127.0.0.1:8081',
            'http://192.168.74.115:8081', 'http://localhost:3000',
        ]
    if _cors_origins:
        CORS(app, resources={r"/api/*": {"origins": _cors_origins}}, supports_credentials=True)
    else:
        CORS(app, resources={r"/api/*": {"origins": []}}, supports_credentials=True)

    from app.routes.auth import auth_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.students import students_bp
    from app.routes.parents import parents_bp
    from app.routes.staff import staff_bp
    from app.routes.payments import payments_bp
    from app.routes.attendance import attendance_bp
    from app.routes.library import library_bp
    from app.routes.gallery import gallery_bp
    from app.routes.communications import comms_bp
    from app.routes.settings import settings_bp
    from app.routes.schools import schools_bp
    from app.routes.accounting import accounting_bp
    from app.routes.pedagogy import pedagogy_bp
    from app.routes.planning import planning_bp
    from app.routes.suggestions import suggestions_bp
    from app.routes.events import events_bp
    from app.routes.api import api_bp
    from app.routes.api_mobile import api_mobile_bp
    from app.routes.admissions import admissions_bp
    from app.routes.notifications import notif_bp
    from app.routes.parents_space import parents_space_bp
    from app.routes.staff_space import staff_space_bp
    from app.routes.messaging import messaging_bp
    from app.routes.appointments import appointments_bp
    from app.routes.stock import stock_bp
    from app.routes.vehicles import vehicles_bp
    from app.routes.online_payments import online_payments_bp
    from app.routes.biometric import biometric_bp
    from app.routes.users import users_bp
    from app.routes.roles import roles_bp
    from app.routes.cantine import cantine_bp
    from app.routes.sante import sante_bp
    from app.routes.bilans import bilans_bp
    from app.routes.note import notes_bp
    from app.routes.finance import finance_bp
    from app.routes.hr import sirh_bp
    from app.routes.ai_assistant import ai_bp
    from app.routes.staff_documents import staff_docs_bp
    from app.routes.association import association_bp
    from app.routes.parent_educator import pe_bp
    from app.routes.pedagogie import pedagogie_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(students_bp)
    app.register_blueprint(parents_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(admissions_bp)
    app.register_blueprint(payments_bp)
    app.register_blueprint(attendance_bp)
    app.register_blueprint(library_bp)
    app.register_blueprint(gallery_bp)
    app.register_blueprint(comms_bp)
    app.register_blueprint(notif_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(schools_bp)
    app.register_blueprint(accounting_bp)
    app.register_blueprint(pedagogy_bp)
    app.register_blueprint(planning_bp)
    app.register_blueprint(suggestions_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(parents_space_bp)
    app.register_blueprint(staff_space_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(api_mobile_bp)
    app.register_blueprint(messaging_bp)
    app.register_blueprint(appointments_bp)
    app.register_blueprint(stock_bp)
    app.register_blueprint(vehicles_bp)
    app.register_blueprint(online_payments_bp)
    app.register_blueprint(biometric_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(roles_bp)
    app.register_blueprint(cantine_bp)
    app.register_blueprint(sante_bp)
    app.register_blueprint(bilans_bp)
    app.register_blueprint(notes_bp)
    app.register_blueprint(finance_bp)
    app.register_blueprint(sirh_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(staff_docs_bp)
    app.register_blueprint(association_bp)
    app.register_blueprint(pe_bp)
    app.register_blueprint(pedagogie_bp)

    def _from_json(val, default=None):
        if not val:
            return default or {}
        try:
            return json.loads(val)
        except (TypeError, ValueError):
            return default or {}
    app.jinja_env.filters['from_json'] = _from_json

    def _cfafilter(val):
        try:
            return '{:,}'.format(int(val)).replace(',', ' ') + ' FCFA'
        except (TypeError, ValueError):
            return '0 FCFA'
    app.jinja_env.filters['cfa'] = _cfafilter

    @app.route('/facture-proformat')
    def facture_proformat():
        from flask import render_template
        return render_template('facture.html')

    @app.route('/cahier-de-charge')
    def cahier_de_charge():
        from flask import render_template
        from app.db import fetch_settings
        from datetime import date
        settings = fetch_settings()
        return render_template('cahier_de_charge.html', settings=settings, today=date.today().strftime('%d/%m/%Y'))

    @app.route('/manuel')
    def manuel():
        from flask import render_template
        from app.db import fetch_settings
        from datetime import date
        settings = fetch_settings()
        return render_template('manuel.html', settings=settings, today=date.today().strftime('%d/%m/%Y'))

    @app.route('/sw.js')
    def service_worker():
        from flask import send_from_directory, make_response
        response = make_response(send_from_directory(str(config.STATIC_DIR), 'sw.js'))
        response.headers['Content-Type'] = 'application/javascript'
        response.headers['Service-Worker-Allowed'] = '/'
        return response

    @app.context_processor
    def inject_globals():
        from flask import session
        from app.db import get_db
        from app.auth import has_permission
        user = session.get('user')
        ctx = {'csrf_token': _generate_csrf_token(), 'has_perm': has_permission}
        if user:
            try:
                conn = get_db()
                ctx['schools'] = [dict(s) for s in conn.execute(
                    "SELECT id, name, code FROM schools WHERE status = 'active' ORDER BY name"
                ).fetchall()]

                if user['role'] == 'parent':
                    pid = user.get('linked_parent_id')
                    if pid:
                        ctx['unread_messages'] = conn.execute(
                            "SELECT COUNT(*) FROM messages WHERE parent_id = ? AND school_id = ? AND sender_role = 'admin' AND is_read = 0",
                            (pid, user['school_id']),
                        ).fetchone()[0]
                        ctx['unread_appointments'] = conn.execute(
                            "SELECT COUNT(*) FROM appointments WHERE parent_id = ? AND school_id = ? AND status IN ('confirmed','completed','cancelled') AND is_read = 0",
                            (pid, user['school_id']),
                        ).fetchone()[0]
                    else:
                        ctx['unread_messages'] = 0
                        ctx['unread_appointments'] = 0
                    billing_notifs = conn.execute(
                        "SELECT * FROM parent_notifications WHERE is_read = 0 AND school_id = ? AND parent_id = ? ORDER BY created_at DESC LIMIT 8",
                        (user['school_id'], pid),
                    ).fetchall() if pid else []
                    ctx['unread_billing'] = len(billing_notifs)
                    ctx['billing_notifications'] = [dict(n) for n in billing_notifs]
                    ctx['unread_count'] = conn.execute(
                        "SELECT COUNT(*) FROM notifications WHERE is_read = 0 AND school_id = ? AND type IN ('appointment','suggestion','message')",
                        (user['school_id'],),
                    ).fetchone()[0] + len(billing_notifs)
                    ctx['notifications'] = [dict(n) for n in conn.execute(
                        "SELECT * FROM notifications WHERE is_read = 0 AND school_id = ? AND type IN ('appointment','suggestion','message') ORDER BY created_at DESC LIMIT 10",
                        (user['school_id'],),
                    ).fetchall()][:2] + billing_notifs
                elif user['role'] == 'staff':
                    sid = user.get('linked_staff_id')
                    if sid:
                        ctx['unread_messages'] = conn.execute(
                            "SELECT COUNT(*) FROM staff_messages WHERE staff_id = ? AND school_id = ? AND sender_role = 'admin' AND is_read = 0",
                            (sid, user['school_id']),
                        ).fetchone()[0]
                    else:
                        ctx['unread_messages'] = 0
                    ctx['unread_appointments'] = 0
                    ctx['unread_count'] = conn.execute(
                        "SELECT COUNT(*) FROM notifications WHERE is_read = 0 AND school_id = ? AND type IN ('appointment','suggestion','message')",
                        (user['school_id'],),
                    ).fetchone()[0]
                    ctx['notifications'] = [dict(n) for n in conn.execute(
                        "SELECT * FROM notifications WHERE is_read = 0 AND school_id = ? AND type IN ('appointment','suggestion','message') ORDER BY created_at DESC LIMIT 10",
                        (user['school_id'],),
                    ).fetchall()]
                else:
                    ctx['unread_messages'] = conn.execute(
                        "SELECT COUNT(*) FROM messages WHERE school_id = ? AND sender_role = 'parent' AND is_read = 0",
                        (user['school_id'],),
                    ).fetchone()[0]
                    ctx['unread_staff_messages'] = conn.execute(
                        "SELECT COUNT(*) FROM staff_messages WHERE school_id = ? AND sender_role = 'staff' AND is_read = 0",
                        (user['school_id'],),
                    ).fetchone()[0]
                    ctx['unread_appointments'] = conn.execute(
                        "SELECT COUNT(*) FROM appointments WHERE school_id = ? AND status = 'pending'",
                        (user['school_id'],),
                    ).fetchone()[0]
                    ctx['unread_count'] = conn.execute(
                        "SELECT COUNT(*) FROM notifications WHERE is_read = 0 AND school_id = ?",
                        (user['school_id'],),
                    ).fetchone()[0]
                    ctx['notifications'] = [dict(n) for n in conn.execute(
                        "SELECT * FROM notifications WHERE is_read = 0 AND school_id = ? ORDER BY created_at DESC LIMIT 10",
                        (user['school_id'],),
                    ).fetchall()]
            except Exception:
                ctx['schools'] = []
                ctx['unread_count'] = 0
                ctx['notifications'] = []
                ctx['unread_messages'] = 0
                ctx['unread_appointments'] = 0
                ctx['unread_staff_messages'] = 0
            ctx['initials'] = ''.join(w[0].upper() for w in user['full_name'].split() if w)[:2]
        return ctx

    @app.errorhandler(403)
    def forbidden(e):
        from flask import render_template
        from app.db import fetch_settings
        user = session.get('user')
        settings = fetch_settings(user['school_id']) if user else {}
        return render_template('403.html', user=user, settings=settings), 403

    return app
