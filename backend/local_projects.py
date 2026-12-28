"""Start the isolated loopback Supabase services for native development."""

import json
import os
import secrets
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
import psycopg
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import ec
from dotenv import dotenv_values
from psycopg import sql

from app.storage import Storage

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env.projects"
AUTH = "http://127.0.0.1:54321"


def initialize():
    if not ENV.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(key))
        jwk.update(alg="ES256", kid=str(uuid4()), use="sig", key_ops=["sign", "verify"])
        with ENV.open("x") as file:
            file.write(f"LOCAL_AUTH_SECRET={secrets.token_hex(32)}\n")
            file.write(f"LOCAL_AUTH_KEYS='{json.dumps([jwk])}'\n")
            file.write(f"LOCAL_PROJECT_PASSWORD={secrets.token_hex(24)}\n")
    config = dotenv_values(ENV)
    if not config.get("LOCAL_STORAGE_SECRET"):
        secret = secrets.token_hex(32)
        with ENV.open("a") as file:
            file.write(f"\nLOCAL_STORAGE_SECRET={secret}\n")
            for name, role in [("ANON", "anon"), ("SERVICE", "service_role")]:
                claims = {
                    "role": role,
                    "iss": "constructiq-local",
                    "exp": int(time.time()) + 315360000,
                }
                token = jwt.encode(claims, secret, algorithm="HS256")
                file.write(f"LOCAL_STORAGE_{name}={token}\n")


def google_enabled(config):
    client = (config.get("LOCAL_GOOGLE_CLIENT_ID") or "").strip()
    secret = (config.get("LOCAL_GOOGLE_CLIENT_SECRET") or "").strip()
    if not client and not secret:
        return False
    if not client.endswith(".apps.googleusercontent.com") or not secret:
        raise SystemExit(
            "Check LOCAL_GOOGLE_CLIENT_ID and LOCAL_GOOGLE_CLIENT_SECRET in .env.projects."
        )
    return True


def compose(*args):
    config = dotenv_values(ENV)
    enabled = google_enabled(config)
    subprocess.run(
        ["docker", "compose", "--env-file", str(ENV), "-f", "compose.projects.yml", *args],
        cwd=ROOT,
        env={
            **os.environ,
            "LOCAL_GOOGLE_ENABLED": str(enabled).lower(),
            "LOCAL_GOOGLE_CLIENT_ID": config.get("LOCAL_GOOGLE_CLIENT_ID") or "",
            "LOCAL_GOOGLE_CLIENT_SECRET": config.get("LOCAL_GOOGLE_CLIENT_SECRET") or "",
        },
        check=True,
    )


def start():
    initialize()
    compose("up", "-d", "--wait", "db")
    compose(
        "exec",
        "-T",
        "db",
        "psql",
        "-U",
        "supabase_admin",
        "-d",
        "postgres",
        "-c",
        "ALTER ROLE supabase_auth_admin PASSWORD 'postgres'; "
        "ALTER ROLE supabase_storage_admin PASSWORD 'postgres'",
    )
    compose("up", "-d", "auth")
    for _ in range(45):
        try:
            response = httpx.get(f"{AUTH}/.well-known/jwks.json", timeout=2, trust_env=False)
            if response.is_success and response.json().get("keys"):
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)
    else:
        raise SystemExit("Auth keys unavailable. Check docker compose logs for auth.")
    command.upgrade(Config(str(ROOT / "backend/alembic.ini")), "head")
    compose("up", "-d", "--wait", "storage")
    config = dotenv_values(ENV)
    with httpx.Client(trust_env=False, timeout=5) as client:
        providers = client.get(f"{AUTH}/settings").raise_for_status().json()["external"]
        if not providers["email"] or providers.get("google", False) != google_enabled(config):
            raise SystemExit("Unexpected sign-in providers. Check local Auth settings.")
    print("Local email enabled. Google " + ("enabled." if providers.get("google") else "disabled."))
    service_key = config["LOCAL_STORAGE_SERVICE"]
    Storage(service_key).initialize()
    password = config["LOCAL_PROJECT_PASSWORD"]
    if not password or not password.isalnum():
        raise SystemExit("Check LOCAL_PROJECT_PASSWORD in .env.projects")
    with psycopg.connect(
        "host=127.0.0.1 port=54322 dbname=postgres user=postgres password=postgres"
    ) as db:
        db.execute(sql.SQL("ALTER ROLE constructiq_api PASSWORD {}").format(sql.Literal(password)))
    Path(__file__).with_name(".env.projects").write_text(
        f"AUTH_ISSUER={AUTH}\n"
        f"LOCAL_STORAGE_SERVICE={service_key}\n"
        f"PROJECT_DATABASE_URL=postgresql+psycopg://constructiq_api:{password}@127.0.0.1:54322/postgres\n"
    )
    frontend = ROOT / "frontend/.env.development.local"
    if not frontend.exists():
        frontend.write_text(f"VITE_LOCAL_AUTH_URL={AUTH}\n")
    elif f"VITE_LOCAL_AUTH_URL={AUTH}" not in frontend.read_text():
        print(
            f"Existing frontend config preserved. Add VITE_LOCAL_AUTH_URL={AUTH} for local email."
        )
    print("Project services ready. Start or restart npm run dev.")


if __name__ == "__main__":
    start()
