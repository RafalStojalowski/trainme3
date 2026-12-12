"""Polecenia administracyjne uruchamiane z terminala.

    uv run python -m app.cli create-system-admin --email admin@example.com

Konto administratora systemu powstaje wyłącznie tutaj - nie da się go nadać z panelu ani przez API.
Hasło podajesz interaktywnie (nie trafia do historii powłoki ani do argumentów procesu).
"""

import argparse
import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete, func, select

from app.database import SessionLocal
from app.models import DemoAccount, User
from app.models import Session as SessionModel
from app.core.roles import SYSTEM_ADMIN
from app.core.security import hash_password

MIN_PASSWORD_LENGTH = 12


def _ask_password(allow_empty: bool) -> str | None:
    while True:
        password = getpass.getpass("Hasło" + (" (Enter = bez zmian): " if allow_empty else ": "))
        if not password and allow_empty:
            return None
        if len(password) < MIN_PASSWORD_LENGTH:
            print(f"Hasło musi mieć co najmniej {MIN_PASSWORD_LENGTH} znaków.")
            continue
        if password != getpass.getpass("Powtórz hasło: "):
            print("Hasła się różnią.")
            continue
        return password


def create_system_admin(email: str, full_name: str) -> int:
    try:
        email = TypeAdapter(EmailStr).validate_python(email.strip()).lower()
    except ValidationError:
        print("Niepoprawny adres e-mail.")
        return 1

    with SessionLocal() as db:
        if db.scalar(select(DemoAccount.id).where(func.lower(DemoAccount.email) == email)):
            print("Ten adres należy do konta pokazowego - wybierz inny.")
            return 1

        user = db.scalar(select(User).where(func.lower(User.email) == email))
        if user:
            print(f"Konto {email} już istnieje (rola: {user.role}).")
            if input("Nadać mu rolę administratora systemu? [t/N] ").strip().lower() != "t":
                print("Bez zmian.")
                return 1
            password = _ask_password(allow_empty=True)
            user.role = SYSTEM_ADMIN
            user.employer_id = None
            if password:
                user.hashed_password = hash_password(password)
            # Nowe uprawnienia obowiązują od następnego logowania.
            db.execute(delete(SessionModel).where(SessionModel.user_id == user.id))
        else:
            password = _ask_password(allow_empty=False)
            db.add(
                User(
                    email=email,
                    full_name=full_name.strip() or "Administrator systemu",
                    hashed_password=hash_password(password),
                    role=SYSTEM_ADMIN,
                )
            )
        db.commit()
    print(f"Gotowe: {email} jest administratorem systemu.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-system-admin", help="utwórz konto administratora systemu")
    create.add_argument("--email", required=True)
    create.add_argument("--name", default="Administrator systemu")
    args = parser.parse_args()

    if args.command == "create-system-admin":
        return create_system_admin(args.email, args.name)
    return 1


if __name__ == "__main__":
    sys.exit(main())
