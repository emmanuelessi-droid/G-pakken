from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from app.auth import login_required, get_user_initials
from app.db import get_db, fetch_settings

library_bp = Blueprint('library', __name__)

@library_bp.route('/library')
@login_required
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    books = conn.execute("SELECT * FROM books WHERE school_id = ? ORDER BY title", (school_id,)).fetchall()
    loans = conn.execute("""
        SELECT bl.*, b.title as book_title
        FROM book_loans bl
        JOIN books b ON bl.book_id = b.id
        WHERE bl.school_id = ? AND bl.return_date IS NULL
        ORDER BY bl.due_date
    """, (school_id,)).fetchall()
    return render_template('library/index.html',
        page_title='Bibliotheque',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        books=[dict(b) for b in books],
        loans=[dict(l) for l in loans],
    )
