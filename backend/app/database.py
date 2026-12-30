import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BASE_DIR / "agentflow.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    connection = get_connection()

    try:
        # =====================================
        # INVITATIONS TABLE
        # =====================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS invitations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id TEXT UNIQUE NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                token TEXT,
                status TEXT DEFAULT 'Link Generated',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        invitation_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(invitations)"
            ).fetchall()
        }

        if "token" not in invitation_columns:
            connection.execute(
                "ALTER TABLE invitations ADD COLUMN token TEXT"
            )

        if "status" not in invitation_columns:
            connection.execute(
                "ALTER TABLE invitations ADD COLUMN status TEXT DEFAULT 'Link Generated'"
            )

        if "expires_at" not in invitation_columns:
            connection.execute(
                "ALTER TABLE invitations ADD COLUMN expires_at TIMESTAMP"
            )

        if "revoked_at" not in invitation_columns:
            connection.execute(
                "ALTER TABLE invitations ADD COLUMN revoked_at TIMESTAMP"
            )

        if "agent_email" not in invitation_columns:
            connection.execute(
                "ALTER TABLE invitations ADD COLUMN agent_email TEXT"
            )

        if "agent_name" not in invitation_columns:
            connection.execute(
                "ALTER TABLE invitations ADD COLUMN agent_name TEXT"
            )

        # =====================================
        # AGENT SUBMISSIONS TABLE
        # =====================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS agent_submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id TEXT UNIQUE NOT NULL,
                owner_name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT NOT NULL,
                business_type TEXT NOT NULL,
                business_name TEXT NOT NULL,
                registered_address TEXT NOT NULL,
                submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (member_id)
                    REFERENCES invitations(member_id)
            )
        """)

        # =====================================
        # REVIEW HISTORY TABLE
        # =====================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS review_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id TEXT NOT NULL,
                action TEXT NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                employee_email TEXT,
                remarks TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (member_id)
                    REFERENCES invitations(member_id)
            )
        """)

        # =====================================
        # DOCUMENT REVIEW TABLE
        # =====================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS document_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id TEXT NOT NULL,
                document_type TEXT NOT NULL,
                verification_status TEXT DEFAULT 'Not Reviewed',
                remarks TEXT,
                reviewed_by TEXT,
                reviewed_at TIMESTAMP,
                FOREIGN KEY (member_id)
                    REFERENCES invitations(member_id)
            )
        """)

        # =====================================
        # DOCUMENTS TABLE
        # =====================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id TEXT NOT NULL,
                document_type TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                content_type TEXT,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                verification_status TEXT DEFAULT 'Not Reviewed',
                FOREIGN KEY (member_id)
                    REFERENCES invitations(member_id)
            )
        """)

        # =====================================
        # EMPLOYEES TABLE
        # =====================================

        connection.execute("""
            CREATE TABLE IF NOT EXISTS employees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'BD Executive',
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_login TIMESTAMP
            )
        """)

        employee_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(employees)"
            ).fetchall()
        }

        if "is_active" not in employee_columns:
            connection.execute(
                "ALTER TABLE employees ADD COLUMN is_active INTEGER DEFAULT 1"
            )

        if "last_login" not in employee_columns:
            connection.execute(
                "ALTER TABLE employees ADD COLUMN last_login TIMESTAMP"
            )

        if "name" not in employee_columns:
            connection.execute(
                "ALTER TABLE employees ADD COLUMN name TEXT"
            )

        connection.commit()

        print("AgentFlow database initialized successfully.")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()