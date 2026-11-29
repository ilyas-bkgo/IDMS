"""Local administrative commands. Run after applying the database migrations."""

import argparse
from getpass import GetPassWarning, getpass
from warnings import catch_warnings, simplefilter

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from auth import hash_password, normalize_email
from models import User
from storage import database


def create_admin(email: str, name: str, password: str) -> None:
    email = normalize_email(email)
    name = name.strip()
    if email.count("@") != 1 or not all(email.split("@")) or any(char.isspace() for char in email):
        raise ValueError("Enter a valid email address.")
    if not name:
        raise ValueError("Enter an admin name.")
    encoded_password = hash_password(password)
    try:
        with database() as db:
            # Serialize bootstrap commands so only one can create the first admin.
            db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
            if db.scalar(select(User.id).where(User.role == "admin").limit(1)) is not None:
                raise ValueError("An admin account already exists.")
            db.add(User(email=email, name=name, password_hash=encoded_password, role="admin"))
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) == "23505":
            raise ValueError("That email address is already registered.") from error
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Create the first admin account")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    args = parser.parse_args()

    try:
        with catch_warnings():
            # Refuse getpass's fallback if input would be echoed to the terminal.
            simplefilter("error", GetPassWarning)
            password = getpass("Password: ")
            confirmation = getpass("Confirm password: ")
        if password != confirmation:
            raise ValueError("Passwords do not match.")
        create_admin(args.email, args.name, password)
    except (ValueError, GetPassWarning, EOFError) as error:
        parser.exit(1, f"Could not create admin: {error}\n")
    print("Admin account created.")


if __name__ == "__main__":
    main()
