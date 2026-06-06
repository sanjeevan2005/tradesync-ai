import os
import bcrypt
import jwt
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import SimpleConnectionPool
from dotenv import load_dotenv

load_dotenv()

_pool = None

def get_db_pool():
    global _pool
    if _pool is None:
        url = os.environ.get("DATABASE_URL")
        _pool = SimpleConnectionPool(1, 5, url)
    return _pool

def execute_query(query: str, params: tuple = (), fetch_one=False, fetch_all=False):
    pool = get_db_pool()
    conn = pool.getconn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(query, params)
            conn.commit()
            if fetch_one:
                return cursor.fetchone()
            if fetch_all:
                return cursor.fetchall()
            return None
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        pool.putconn(conn)

def init_db():
    execute_query("""
    CREATE TABLE IF NOT EXISTS users (
        user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        display_name TEXT NOT NULL,
        role TEXT DEFAULT 'client',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    );
    """)

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))

def create_user(email: str, password: str, display_name: str, role: str = 'client'):
    hashed = hash_password(password)
    return execute_query(
        "INSERT INTO users (email, password_hash, display_name, role) VALUES (%s, %s, %s, %s) RETURNING *",
        (email.lower(), hashed, display_name, role),
        fetch_one=True
    )

def get_user_by_email(email: str):
    return execute_query("SELECT * FROM users WHERE email = %s", (email.lower(),), fetch_one=True)

def _get_jwt_secret() -> str:
    secret = os.environ.get("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET environment variable is not set")
    return secret

def create_access_token(data: dict, expires_delta: timedelta = timedelta(hours=24)):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + expires_delta
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, _get_jwt_secret(), algorithm="HS256")

def decode_access_token(token: str):
    return jwt.decode(token, _get_jwt_secret(), algorithms=["HS256"])
