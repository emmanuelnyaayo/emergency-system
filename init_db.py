import os
from pathlib import Path

import mysql.connector
from werkzeug.security import generate_password_hash


def load_env_file():
    env_path = Path(__file__).with_name('.env')
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()

db_host = os.getenv('DB_HOST', 'localhost')
db_user = os.getenv('DB_USER', 'root')
db_password = os.getenv('DB_PASSWORD', '')
db_name = os.getenv('DB_NAME', 'emergency_system')
db_port = int(os.getenv('DB_PORT', '3306'))

server_conn = mysql.connector.connect(
    host=db_host,
    user=db_user,
    password=db_password,
    port=db_port,
)
server_cursor = server_conn.cursor()
server_cursor.execute(
    f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
)
server_cursor.close()
server_conn.close()

conn = mysql.connector.connect(
    host=db_host,
    user=db_user,
    password=db_password,
    database=db_name,
    port=db_port,
)
cursor = conn.cursor()

# --- USERS ---
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id   INT AUTO_INCREMENT PRIMARY KEY,
    username  VARCHAR(255) NOT NULL UNIQUE,
    password  VARCHAR(255) NOT NULL,
    role      VARCHAR(50) NOT NULL
)
""")

# --- PATIENTS ---
cursor.execute("""
CREATE TABLE IF NOT EXISTS patients (
    patient_id INT AUTO_INCREMENT PRIMARY KEY,
    name       VARCHAR(255) NOT NULL,
    age        INT,
    gender     VARCHAR(50),
    contact    VARCHAR(50),
    status     VARCHAR(20) DEFAULT 'REGISTERED',
    priority_level VARCHAR(20),
    queue_number INT,
    room       VARCHAR(100),
    registered_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    triaged_at DATETIME NULL,
    attended_at DATETIME NULL
)
""")

# --- Ensure new columns exist on patients for state tracking ---
cursor.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='patients'", (db_name,))
cols = [r[0] for r in cursor.fetchall()]

def add_col(name, definition):
    if name not in cols:
        cursor.execute(f"ALTER TABLE patients ADD COLUMN {name} {definition}")

add_col('status', "VARCHAR(20) DEFAULT 'REGISTERED'")
add_col('priority_level', "VARCHAR(20)")
add_col('queue_number', "INT")
add_col('room', "VARCHAR(100)")
add_col('registered_at', "DATETIME NULL DEFAULT CURRENT_TIMESTAMP")
add_col('triaged_at', "DATETIME NULL")
add_col('attended_at', "DATETIME NULL")

cursor.execute(
    "UPDATE patients SET registered_at = COALESCE(registered_at, triaged_at, attended_at, NOW()) WHERE registered_at IS NULL"
)

# --- TRIAGE ---
cursor.execute("""
CREATE TABLE IF NOT EXISTS triage (
    triage_id      INT AUTO_INCREMENT PRIMARY KEY,
    admission_id   INT NOT NULL,
    priority_level VARCHAR(20),
    notes          TEXT,
    triaged_at     DATETIME NULL,
    FOREIGN KEY (admission_id) REFERENCES patients(patient_id)
)
""")

# Add triaged_at column if missing
cursor.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='triage'", (db_name,))
triage_cols = [r[0] for r in cursor.fetchall()]
if 'triaged_at' not in triage_cols:
    cursor.execute("ALTER TABLE triage ADD COLUMN triaged_at DATETIME NULL")

# --- QUEUE ---
cursor.execute("""
CREATE TABLE IF NOT EXISTS queue (
    queue_id     INT AUTO_INCREMENT PRIMARY KEY,
    admission_id INT NOT NULL,
    position     INT,
    status       VARCHAR(50) DEFAULT 'Waiting',
    FOREIGN KEY (admission_id) REFERENCES triage(triage_id)
)
""")

# --- AUDIT LOGS ---
cursor.execute("""
CREATE TABLE IF NOT EXISTS audit_logs (
    log_id        INT AUTO_INCREMENT PRIMARY KEY,
    action        VARCHAR(50) NOT NULL,
    patient_id    INT NULL,
    performed_by  VARCHAR(255) NULL,
    details       TEXT,
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
)
""")

# Note: existing queue table references triage(triage_id) in some older setups.
# We will primarily use patients.status and related columns for flow enforcement.

# --- DEFAULT ADMIN USER ---
cursor.execute("SELECT * FROM users WHERE username='admin'")
if not cursor.fetchone():
    hashed = generate_password_hash("Admin@123")
    cursor.execute(
        "INSERT INTO users (username, password, role) VALUES (%s, %s, %s)",
        ("admin", hashed, "Admin")
    )
    print("Admin user created -- username: admin | password: Admin@123")
else:
    print("Admin user already exists.")

conn.commit()
conn.close()
print("Database initialized successfully.")
