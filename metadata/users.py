# metadata/users.py

from typing import Optional
from .db import _conn  

def init_user_table():
    """
    Creates users table for authentication.
    """
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                name TEXT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT DEFAULT 'technician',
                created_at TIMESTAMP DEFAULT NOW()
            );
            """)
            
            # Alter table to add role if it doesn't exist (for existing DBs)
            cur.execute("""
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='users' AND column_name='role') THEN
                    ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'technician';
                END IF;
            END$$;
            """)
        conn.commit()


def create_user(name: str, email: str, password_hash: str, role: str = "technician"):
    """Insert a user and return its id."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (name, email, password_hash, role)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (name, email, password_hash, role),
            )
            user_id = cur.fetchone()[0]
        conn.commit()
        return user_id


def get_user_by_email(email: str):
    """Fetch a user row by email."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, email, password_hash, role
                FROM users
                WHERE email=%s
                """,
                (email,),
            )
            return cur.fetchone()


def get_user_by_id(user_id: int):
    """Fetch a user row by id."""
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, email, role
                FROM users
                WHERE id=%s
                """,
                (user_id,),
            )
            return cur.fetchone()
