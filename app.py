import os
import io
from pathlib import Path

import mysql.connector
from flask import Flask, render_template, request, redirect, session, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.platypus import SimpleDocTemplate, Paragraph
from reportlab.lib.styles import getSampleStyleSheet
from datetime import datetime, date

app = Flask(__name__)
app.secret_key = "secret123"


def load_env_file():
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()

# Initialize the database schema and seed the admin account before any queries run.
import init_db  # noqa: F401

# =========================
# DATABASE CONNECTION (MYSQL)
# =========================
def get_db():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "emergency_system"),
        port=int(os.getenv("DB_PORT", "3306")),
    )


def log_audit(action, patient_id=None, details=""):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO audit_logs (action, patient_id, performed_by, details) VALUES (%s, %s, %s, %s)",
        (action, patient_id, session.get("user"), details),
    )
    conn.commit()
    cursor.close()
    conn.close()


def patient_list_scope(priority="ALL", keyword="", page=1, per_page=10):
    filters = ["1=1"]
    params = []

    priority = (priority or "ALL").upper()
    keyword = (keyword or "").strip()

    if priority in {"CRITICAL", "URGENT", "NORMAL"}:
        filters.append("UPPER(priority_level) = %s")
        params.append(priority)

    if keyword:
        filters.append("name LIKE %s")
        params.append(f"%{keyword}%")

    where_clause = " AND ".join(filters)
    offset = (page - 1) * per_page

    conn = get_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(f"SELECT COUNT(*) AS total FROM patients WHERE {where_clause}", params)
    total = cursor.fetchone()["total"]

    cursor.execute(
        f"""
        SELECT *
        FROM patients
        WHERE {where_clause}
        ORDER BY registered_at DESC, patient_id DESC
        LIMIT %s OFFSET %s
        """,
        params + [per_page, offset],
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()

    total_pages = max(1, (total + per_page - 1) // per_page)
    return rows, total, total_pages


def patient_pdf_bytes(rows, title):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer)
    styles = getSampleStyleSheet()
    elements = [Paragraph(title, styles["Title"])]

    if not rows:
        elements.append(Paragraph("No patients found.", styles["Normal"]))
    else:
        for row in rows:
            elements.append(
                Paragraph(
                    f"#{row['patient_id']} - {row['name']} | {row['status']} | {row.get('priority_level') or 'N/A'} | Room {row.get('room') or 'N/A'}",
                    styles["Normal"],
                )
            )

    doc.build(elements)
    buffer.seek(0)
    return buffer


def safe_positive_int(value, default=1):
    try:
        return max(int(value), 1)
    except (TypeError, ValueError):
        return default


def ensure_admin_credentials():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT user_id, password FROM users WHERE username=%s", ("admin",))
    user = cursor.fetchone()
    hashed_password = generate_password_hash("Admin@123")

    if not user:
        cursor.execute(
            "INSERT INTO users (username, password, role) VALUES (%s, %s, %s)",
            ("admin", hashed_password, "Admin"),
        )
    elif not check_password_hash(user["password"], "Admin@123"):
        cursor.execute(
            "UPDATE users SET password=%s, role=%s WHERE user_id=%s",
            (hashed_password, "Admin", user["user_id"]),
        )

    conn.commit()
    cursor.close()
    conn.close()


# =========================
# HOME
# =========================
@app.route('/')
def home():
    return render_template('login.html')


# =========================
# ENSURE ADMIN PASSWORD
# =========================
ensure_admin_credentials()


# =========================
# LOGIN
# =========================
@app.route('/login', methods=['POST'])
def login():
    username = request.form['username']
    password = request.form['password']

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users WHERE username=%s", (username,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    if user and check_password_hash(user['password'], password):
        session['user'] = user['username']
        session['role'] = user['role']

        if user['role'] == 'Admin':
            return redirect('/dashboard')
        elif user['role'] == 'Nurse':
            return redirect('/triage')
        elif user['role'] == 'Receptionist':
            return redirect('/register')
        elif user['role'] == 'Doctor':
            return redirect('/queue')

    return render_template('login.html', error="Invalid login")


# =========================
# DASHBOARD
# =========================
@app.route('/dashboard')
def dashboard():
    if session.get('role') != 'Admin':
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT COUNT(*) as total FROM patients")
    total = cursor.fetchone()['total']
    cursor.execute("SELECT COUNT(*) as critical FROM patients WHERE UPPER(priority_level)='CRITICAL'")
    critical = cursor.fetchone()['critical']
    cursor.execute("SELECT COUNT(*) as today_total FROM patients WHERE DATE(registered_at)=CURDATE()")
    today_total = cursor.fetchone()['today_total']
    cursor.execute(
        """
        SELECT COALESCE(ROUND(AVG(TIMESTAMPDIFF(MINUTE, triaged_at, attended_at)), 1), 0) AS avg_waiting
        FROM patients
        WHERE status='ATTENDED' AND triaged_at IS NOT NULL AND attended_at IS NOT NULL
        """
    )
    avg_waiting = cursor.fetchone()['avg_waiting']
    cursor.execute("SELECT COUNT(*) as attended FROM patients WHERE status='ATTENDED'")
    attended = cursor.fetchone()['attended']
    cursor.execute("SELECT COUNT(*) as pending FROM patients WHERE status IN ('REGISTERED', 'TRIAGED')")
    pending = cursor.fetchone()['pending']
    cursor.close()
    conn.close()

    return render_template(
        'dashboard.html',
        total=total,
        critical=critical,
        today_total=today_total,
        avg_waiting=avg_waiting,
        attended=attended,
        pending=pending,
    )


# =========================
# PATIENT LIST
# =========================
@app.route('/patients')
def patients_list():
    if session.get('role') not in ('Admin', 'Receptionist'):
        return "Access Denied"

    page = safe_positive_int(request.args.get('page', 1))
    priority = request.args.get('priority', 'ALL')
    keyword = request.args.get('q', '').strip()

    patients, total, total_pages = patient_list_scope(priority=priority, keyword=keyword, page=page, per_page=10)
    return render_template(
        'patients.html',
        patients=patients,
        total=total,
        page=page,
        total_pages=total_pages,
        priority=priority.upper(),
        keyword=keyword,
    )


@app.route('/patients/<int:patient_id>')
def patient_detail(patient_id):
    if session.get('role') not in ('Admin', 'Receptionist'):
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM patients WHERE patient_id=%s", (patient_id,))
    patient = cursor.fetchone()
    cursor.close()
    conn.close()

    if not patient:
        return "Patient not found"

    return render_template('patient_detail.html', patient=patient)


@app.route('/patients/pdf')
def patients_pdf():
    if session.get('role') not in ('Admin', 'Receptionist'):
        return "Access Denied"

    page = safe_positive_int(request.args.get('page', 1))
    priority = request.args.get('priority', 'ALL')
    keyword = request.args.get('q', '').strip()
    patients, _, _ = patient_list_scope(priority=priority, keyword=keyword, page=page, per_page=10)

    buffer = patient_pdf_bytes(patients, 'Patients List')
    filename = f"patients-page-{page}.pdf"
    return send_file(buffer, as_attachment=True, download_name=filename, mimetype='application/pdf')


# =========================
# REGISTER PATIENT
# =========================
@app.route('/register', methods=['GET', 'POST'])
def register():
    if session.get('role') != 'Receptionist':
        return "Access Denied"

    if request.method == 'POST':
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO patients (name, age, gender, contact, status, registered_at)
            VALUES (%s, %s, %s, %s, 'REGISTERED', NOW())
        """, (request.form['name'], request.form['age'],
              request.form['gender'], request.form['contact']))
        conn.commit()
        cursor.close()
        conn.close()
        return redirect('/register')

    return render_template('register.html')


# =========================
# TRIAGE
# =========================
@app.route('/triage', methods=['GET', 'POST'])
def triage():
    if session.get('role') != 'Nurse':
        return "Access Denied"
    conn = get_db()

    if request.method == 'POST':
        pid = int(request.form['patient_id'])
        priority = request.form['priority']
        room = request.form.get('room', 'General')
        notes = request.form.get('notes', '')

        cursor = conn.cursor(dictionary=True)

        # prevent double-triage
        cursor.execute("SELECT status FROM patients WHERE patient_id=%s", (pid,))
        cur = cursor.fetchone()
        if not cur:
            cursor.close()
            conn.close()
            return "Patient not found"
        if cur['status'] and cur['status'] != 'REGISTERED':
            cursor.close()
            conn.close()
            return "Cannot triage: patient not in REGISTERED state"

        # assign queue_number unique per room per day (transactional)
        today = date.today().isoformat()
        cursor.execute(
            "SELECT MAX(queue_number) as m FROM patients WHERE room=%s AND DATE(triaged_at)=%s",
            (room, today)
        )
        curmax = cursor.fetchone()['m']
        next_q = 1 if curmax is None else (curmax or 0) + 1

        triaged_at = datetime.utcnow()

        # insert triage record
        cursor.execute(
            "INSERT INTO triage (admission_id, priority_level, notes, triaged_at) VALUES (%s, %s, %s, %s)",
            (pid, priority, notes, triaged_at),
        )

        # update patient state and queue info
        cursor.execute(
            "UPDATE patients SET status='TRIAGED', priority_level=%s, queue_number=%s, room=%s, triaged_at=%s WHERE patient_id=%s",
            (priority, next_q, room, triaged_at, pid)
        )

        conn.commit()
        log_audit('TRIAGE', pid, f"priority={priority}, queue={next_q}, room={room}")
        cursor.close()
        conn.close()
        return redirect('/triage')

    # GET: show REGISTERED patients to triage
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM patients WHERE status='REGISTERED'")
    patients = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('triage.html', patients=patients)


# =========================
# QUEUE
# =========================
@app.route('/queue')
def queue():
    if session.get('role') != 'Doctor':
        return "Access Denied"

    room = request.args.get('room')
    conn = get_db()
    cursor = conn.cursor(dictionary=True)

    sql = "SELECT * FROM patients WHERE status='TRIAGED'"
    params = []
    if room:
        sql += " AND room = %s"
        params.append(room)

    sql += " ORDER BY CASE UPPER(priority_level) WHEN 'CRITICAL' THEN 1 WHEN 'URGENT' THEN 2 WHEN 'NORMAL' THEN 3 ELSE 4 END, queue_number ASC, triaged_at ASC"

    cursor.execute(sql, params)
    patients = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template('queue.html', patients=patients)


@app.route('/attend/<int:patient_id>', methods=['POST'])
def attend(patient_id):
    if session.get('role') != 'Doctor':
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT status FROM patients WHERE patient_id=%s", (patient_id,))
    p = cursor.fetchone()
    if not p:
        cursor.close()
        conn.close()
        return "Patient not found"
    if p['status'] != 'TRIAGED':
        cursor.close()
        conn.close()
        return "Cannot attend: patient not TRIAGED"

    attended_at = datetime.utcnow()
    cursor.execute("UPDATE patients SET status='ATTENDED', attended_at=%s WHERE patient_id=%s", (attended_at, patient_id))
    conn.commit()
    log_audit('ATTEND', patient_id, f"attended_at={attended_at.isoformat()}")
    cursor.close()
    conn.close()
    return redirect('/queue')


@app.route('/receipt/<int:patient_id>')
def receipt(patient_id):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM patients WHERE patient_id=%s", (patient_id,))
    patient = cursor.fetchone()
    cursor.close()
    conn.close()
    if not patient:
        return "Patient not found"
    if patient['status'] not in ('TRIAGED', 'ATTENDED'):
        return "Receipt available after triage"
    return render_template('receipt.html', patient=patient)


# =========================
# SEARCH
# =========================
@app.route('/search', methods=['GET', 'POST'])
def search():
    patients = []

    if request.method == 'POST':
        keyword = request.form['keyword']

        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT * FROM patients WHERE name LIKE %s",
            ('%' + keyword + '%',)
        )
        patients = cursor.fetchall()
        cursor.close()
        conn.close()

    return render_template('search.html', patients=patients)


# =========================
# EDIT PATIENT
# =========================
@app.route('/edit/<int:id>', methods=['GET', 'POST'])
def edit(id):
    conn = get_db()

    if request.method == 'POST':
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE patients
            SET name=%s, age=%s, gender=%s, contact=%s
            WHERE patient_id=%s
        """, (request.form['name'], request.form['age'],
              request.form['gender'], request.form['contact'], id))
        conn.commit()
        cursor.close()
        conn.close()
        return redirect('/search')

    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT * FROM patients WHERE patient_id=%s",
        (id,)
    )
    patient = cursor.fetchone()
    cursor.close()

    conn.close()
    return render_template('edit.html', patient=patient)


# =========================
# DELETE PATIENT
# =========================
@app.route('/delete/<int:id>')
def delete(id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM patients WHERE patient_id=%s", (id,))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect('/search')


# =========================
# REPORTS
# =========================
@app.route('/reports')
def reports():
    if session.get('role') != 'Admin':
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT priority_level, COUNT(*) as count
        FROM triage
        GROUP BY priority_level
    """)
    data = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template('reports.html', data=data)


# =========================
# PDF
# =========================
@app.route('/pdf')
def pdf():
    doc = SimpleDocTemplate("report.pdf")
    styles = getSampleStyleSheet()
    elements = []

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM queue")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()

    for r in rows:
        elements.append(Paragraph(
            f"Admission {r['admission_id']} - Priority {r['status']}",
            styles['Normal']
        ))

    doc.build(elements)
    return "PDF generated!"


# =========================
# CREATE USER
# =========================
@app.route('/create_user', methods=['GET', 'POST'])
def create_user():
    if session.get('role') != 'Admin':
        return "Access Denied"

    if request.method == 'POST':
        hashed = generate_password_hash(request.form['password'])

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (username, password, role)
            VALUES (%s, %s, %s)
        """, (request.form['username'], hashed, request.form['role']))
        conn.commit()
        cursor.close()
        conn.close()

        return redirect('/dashboard')

    return render_template('create_user.html')


# =========================
# MANAGE USERS
# =========================
@app.route('/manage_users')
def manage_users():
    if session.get('role') != 'Admin':
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT user_id, username, role FROM users")
    users = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template('manage_users.html', users=users)


@app.route('/edit_user/<int:user_id>', methods=['GET', 'POST'])
def edit_user(user_id):
    if session.get('role') != 'Admin':
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT user_id, username, role FROM users WHERE user_id=%s", (user_id,))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        conn.close()
        return "User not found"

    if request.method == 'POST':
        username = request.form['username'].strip()
        role = request.form['role'].strip()

        cursor.execute(
            "SELECT user_id FROM users WHERE username=%s AND user_id<>%s",
            (username, user_id)
        )
        duplicate = cursor.fetchone()
        if duplicate:
            cursor.close()
            conn.close()
            return render_template('edit_user.html', user=user, error='Username already exists')

        update_cursor = conn.cursor()
        update_cursor.execute(
            "UPDATE users SET username=%s, role=%s WHERE user_id=%s",
            (username, role, user_id)
        )
        conn.commit()
        update_cursor.close()

        if session.get('user') == user['username']:
            session['user'] = username
            session['role'] = role

        cursor.close()
        conn.close()
        return redirect('/manage_users')

    cursor.close()
    conn.close()
    return render_template('edit_user.html', user=user)


@app.route('/delete_user/<int:user_id>')
def delete_user(user_id):
    if session.get('role') != 'Admin':
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT username FROM users WHERE user_id=%s", (user_id,))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        conn.close()
        return "User not found"

    if user['username'] == 'admin' or user['username'] == session.get('user'):
        cursor.close()
        conn.close()
        return "Cannot delete this user"

    delete_cursor = conn.cursor()
    delete_cursor.execute("DELETE FROM users WHERE user_id=%s", (user_id,))
    conn.commit()
    delete_cursor.close()
    cursor.close()
    conn.close()
    return redirect('/manage_users')


# =========================
# RESET USER PASSWORD
# =========================
@app.route('/reset_password/<int:user_id>', methods=['GET', 'POST'])
def reset_password(user_id):
    if session.get('role') != 'Admin':
        return "Access Denied"

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT user_id, username, role FROM users WHERE user_id=%s", (user_id,))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        conn.close()
        return "User not found"

    if request.method == 'POST':
        new_password = request.form['password'].strip()
        hashed_password = generate_password_hash(new_password)

        update_cursor = conn.cursor()
        update_cursor.execute(
            "UPDATE users SET password=%s WHERE user_id=%s",
            (hashed_password, user_id)
        )
        conn.commit()
        update_cursor.close()
        cursor.close()
        conn.close()
        return redirect('/manage_users')

    cursor.close()
    conn.close()
    return render_template('reset_password.html', user=user)


# =========================
# LOGOUT
# =========================
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


# =========================
# RUN APP
# =========================
if __name__ == '__main__':
    app.run(debug=True)