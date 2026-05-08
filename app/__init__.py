import os
from pathlib import Path
from flask import Flask
import config
import db as db_module
from app.db import close_db

def create_app():
    app = Flask(__name__)
    app.secret_key = config.SECRET_KEY
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        MAX_CONTENT_LENGTH=config.MAX_UPLOAD_SIZE,
        STATIC_DIR=str(config.STATIC_DIR),
        DATA_DIR=str(config.DATA_DIR),
        UPLOADS_DIR=str(config.UPLOADS_DIR),
        DB_PATH=str(config.DB_PATH),
    )

    db_module.init_db()
    app.teardown_appcontext(close_db)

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
    from app.routes.admissions import admissions_bp
    from app.routes.notifications import notif_bp
    from app.routes.parents_space import parents_space_bp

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
    app.register_blueprint(api_bp)

    @app.context_processor
    def inject_globals():
        from flask import session
        from app.db import get_db
        user = session.get('user')
        ctx = {}
        if user:
            try:
                conn = get_db()
                ctx['schools'] = [dict(s) for s in conn.execute(
                    "SELECT id, name, code FROM schools WHERE status = 'active' ORDER BY name"
                ).fetchall()]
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
        return ctx

    return app
