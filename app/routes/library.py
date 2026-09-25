import os
import tempfile
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, send_file
from app.auth import login_required, permission_required, get_user_initials
from app.db import get_db, fetch_settings
from helpers import notify_deletion
import config

library_bp = Blueprint('library', __name__)

@library_bp.route('/library')
@login_required
@permission_required('library.view')
def index():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()
    books = conn.execute("SELECT * FROM books WHERE school_id = ? ORDER BY title", (school_id,)).fetchall()
    return render_template('library/index.html',
        page_title='Bibliotheque',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        books=[dict(b) for b in books],
    )

@library_bp.route('/library/add', methods=['GET', 'POST'])
@login_required
@permission_required('library.manage')
def add_book():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        code = request.form.get('code', '').strip()
        if code and not code.startswith('LIV'):
            code = 'LIV' + code
        title = request.form.get('title', '').strip()
        author = request.form.get('author', '').strip()
        category = request.form.get('category', '').strip()
        book_group = request.form.get('book_group', '').strip()
        total_copies = request.form.get('total_copies', '1').strip()

        if not title:
            flash('Le titre est obligatoire.', 'error')
            return render_template('library/form.html',
                page_title='Ajouter un livre',
                user=user, settings=settings,
                initials=get_user_initials(user['full_name']),
            )

        conn.execute(
            "INSERT INTO books(school_id, title, author, code, category, book_group, total_copies, available_copies) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (school_id, title, author, code or None, category or None, book_group or None, int(total_copies), int(total_copies)),
        )
        conn.commit()
        flash('Livre ajouté avec succès.', 'success')
        return redirect(url_for('library.index'))

    return render_template('library/form.html',
        page_title='Ajouter un livre',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        book=None,
    )

@library_bp.route('/library/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@permission_required('library.manage')
def edit_book(id):
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    book = conn.execute("SELECT * FROM books WHERE id = ? AND school_id = ?", (id, school_id)).fetchone()
    if not book:
        flash('Livre introuvable.', 'error')
        return redirect(url_for('library.index'))

    if request.method == 'POST':
        code = request.form.get('code', '').strip()
        if code and not code.startswith('LIV'):
            code = 'LIV' + code
        title = request.form.get('title', '').strip()
        author = request.form.get('author', '').strip()
        category = request.form.get('category', '').strip()
        book_group = request.form.get('book_group', '').strip()
        total_copies = request.form.get('total_copies', '1').strip()

        if not title:
            flash('Le titre est obligatoire.', 'error')
            return redirect(url_for('library.edit_book', id=id))

        conn.execute(
            "UPDATE books SET code=?, title=?, author=?, category=?, book_group=?, total_copies=?, available_copies=? WHERE id=?",
            (code or None, title, author, category or None, book_group or None, int(total_copies), int(total_copies), id),
        )
        conn.commit()
        flash('Livre modifié avec succès.', 'success')
        return redirect(url_for('library.index'))

    return render_template('library/form.html',
        page_title='Modifier un livre',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
        book=dict(book),
    )

@library_bp.route('/library/delete/<int:id>', methods=['POST'])
@login_required
@permission_required('library.manage')
def delete_book(id):
    user = session['user']
    school_id = user['school_id']
    conn = get_db()
    conn.execute("DELETE FROM books WHERE id = ? AND school_id = ?", (id, school_id))
    notify_deletion(conn, session['user'], "un livre", url_for('library.index'), session['user']['school_id'])
    conn.commit()
    flash('Livre supprimé.', 'success')
    return redirect(url_for('library.index'))

@library_bp.route('/library/import', methods=['GET', 'POST'])
@login_required
@permission_required('library.manage')
def import_books():
    user = session['user']
    school_id = user['school_id']
    settings = fetch_settings(school_id)
    conn = get_db()

    if request.method == 'POST':
        file = request.files.get('file')
        if not file or not file.filename:
            flash('Veuillez selectionner un fichier Excel.', 'error')
            return redirect(url_for('library.import_books'))

        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ('.xlsx', '.xls'):
            flash('Format invalide. Utilisez un fichier .xlsx ou .xls.', 'error')
            return redirect(url_for('library.import_books'))

        try:
            import openpyxl
            wb = openpyxl.load_workbook(file, read_only=True, data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                flash('Le fichier est vide.', 'error')
                return redirect(url_for('library.import_books'))

            header = [str(c).strip().lower() if c else '' for c in rows[0]]
            expected = ['title']
            missing = [c for c in expected if c not in header]
            if missing:
                flash(f'Colonnes requises manquantes: {", ".join(missing)}. Attendu: code, titre, auteur, groupe, categorie, exemplaires.', 'error')
                return redirect(url_for('library.import_books'))

            def col_idx(name):
                try:
                    return header.index(name)
                except ValueError:
                    return None

            imported = 0
            errors = []
            for i, row in enumerate(rows[1:], start=2):
                if not row or all(c is None or str(c).strip() == '' for c in row):
                    continue
                try:
                    title = str(row[col_idx('title')]).strip() if col_idx('title') is not None and row[col_idx('title')] is not None else ''
                    author = str(row[col_idx('author')]).strip() if col_idx('author') is not None and row[col_idx('author')] is not None else ''
                    if not title:
                        errors.append(f"Ligne {i}: titre manquant")
                        continue
                    code = str(row[col_idx('code')]).strip() if col_idx('code') is not None and row[col_idx('code')] is not None else ''
                    if code and not code.startswith('LIV'):
                        code = 'LIV' + code
                    book_group = str(row[col_idx('groupe')]).strip() if col_idx('groupe') is not None and row[col_idx('groupe')] is not None else ''
                    category = str(row[col_idx('categorie')]).strip() if col_idx('categorie') is not None and row[col_idx('categorie')] is not None else ''
                    total = 1
                    if col_idx('exemplaires') is not None and row[col_idx('exemplaires')] is not None:
                        try:
                            total = int(float(str(row[col_idx('exemplaires')])))
                        except (ValueError, TypeError):
                            total = 1
                    conn.execute(
                        "INSERT INTO books(school_id, title, author, code, category, book_group, total_copies, available_copies) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (school_id, title, author, code or None, category or None, book_group or None, total, total),
                    )
                    imported += 1
                except Exception as e:
                    errors.append(f"Ligne {i}: {str(e)}")

            conn.commit()
            msg = f"{imported} livre(s) importe(s) avec succes."
            if errors:
                msg += f" {len(errors)} erreur(s): " + "; ".join(errors[:5])
            flash(msg, 'success' if imported else 'error')
        except Exception as e:
            flash(f'Erreur lors de la lecture du fichier: {str(e)}', 'error')

        return redirect(url_for('library.index'))

    return render_template('library/import.html',
        page_title='Importer des livres',
        user=user, settings=settings,
        initials=get_user_initials(user['full_name']),
    )

@library_bp.route('/library/import/sample')
@login_required
@permission_required('library.view')
def download_sample():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Livres"
    ws.append(["code", "title", "author", "groupe", "categorie", "exemplaires"])
    ws.append(["LIV-001", "Le Petit Prince", "Antoine de Saint-Exupery", "Roman", "Litterature", "3"])
    ws.append(["LIV-002", "Les Misérables", "Victor Hugo", "Roman", "Litterature", "2"])
    ws.append(["LIV-003", "La Bible", "", "Religieux", "Religieux", "1"])
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx')
    wb.save(tmp.name)
    tmp.close()
    return send_file(tmp.name, as_attachment=True, download_name='livres_sample.xlsx')
