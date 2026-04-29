import os
from pathlib import Path

from werkzeug.security import generate_password_hash
import mysql.connector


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

db = mysql.connector.connect(
    host=os.getenv('DB_HOST', 'localhost'),
    user=os.getenv('DB_USER', 'root'),
    password=os.getenv('DB_PASSWORD', ''),
    database=os.getenv('DB_NAME', 'emergency_system'),
    port=int(os.getenv('DB_PORT', '3306')),
)

cursor = db.cursor()

# Create hashed password
hashed_password = generate_password_hash("Admin@123")

# Insert admin user
cursor.execute("DELETE FROM users")
cursor.execute(
    "INSERT INTO users (username, password, role) VALUES (%s, %s, %s)",
    ("admin", hashed_password, "Admin")
)

db.commit()

print("Admin user created successfully")