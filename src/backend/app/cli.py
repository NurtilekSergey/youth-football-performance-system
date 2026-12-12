"""Small admin commands.

    python -m app.cli create-admin --email admin@example.com --password <password>
    python -m app.cli seed-demo        # synthetic demo data (never real players)
"""
import argparse
import getpass
import random
from datetime import date, timedelta

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Player, Role, Team, TestResult, User


def create_admin(email: str, password: str) -> None:
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email.lower())):
            print(f"User {email} already exists")
            return
        db.add(User(email=email.lower(), role=Role.ADMIN.value, password_hash=hash_password(password)))
        db.commit()
        print(f"Admin {email} created")


def seed_demo(seed: int = 42) -> None:
    """Create one U14 team with 18 synthetic players and three test rounds."""
    rng = random.Random(seed)
    with SessionLocal() as db:
        if db.scalar(select(Team).where(Team.name == "Demo U14")):
            print("Demo data already present")
            return
        team = Team(name="Demo U14", age_group="U14", season="2026")
        db.add(team)
        norms = {"K-SPR10": (2.05, 0.10), "K-SPR30": (4.90, 0.25), "K-AGI": (10.6, 0.6), "K-CMJ": (31.0, 4.0)}
        start = date(2026, 9, 1)
        for i in range(1, 19):
            player = Player(
                team=team,
                pseudonym=f"P-{i:03d}",
                birth_date=date(2012, rng.randint(1, 12), rng.randint(1, 28)),
                position=rng.choice(["GK", "DF", "MF", "FW"]),
                consent=True,
            )
            db.add(player)
            for round_ in range(3):
                for kpi_id, (m, sd) in norms.items():
                    db.add(
                        TestResult(
                            player=player,
                            kpi_id=kpi_id,
                            value=round(rng.gauss(m, sd), 2),
                            tested_on=start + timedelta(weeks=6 * round_),
                            method="synthetic",
                        )
                    )
        db.commit()
        print("Demo team 'Demo U14' with 18 synthetic players created")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p_admin = sub.add_parser("create-admin")
    p_admin.add_argument("--email", required=True)
    p_admin.add_argument("--password")
    sub.add_parser("seed-demo")
    args = parser.parse_args()
    if args.command == "create-admin":
        create_admin(args.email, args.password or getpass.getpass("Password: "))
    elif args.command == "seed-demo":
        seed_demo()


if __name__ == "__main__":
    main()
