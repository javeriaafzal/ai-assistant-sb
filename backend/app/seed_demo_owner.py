"""Operator-only binding of a verified local account to the fictional reference tenants."""
import argparse
from uuid import UUID

from .db import engine, execute

DEMO_TENANTS = ("little-bakery", "cedar-cloth")


def bind(tenant, subject):
    if tenant not in DEMO_TENANTS:
        raise ValueError("Only existing fictional demo tenants are eligible")
    with engine().begin() as db:
        execute(db, "INSERT INTO owner_identities (subject) VALUES (:subject) ON CONFLICT DO NOTHING",
                subject=subject)
        execute(db, """INSERT INTO business_memberships (tenant, subject, role)
            VALUES (:tenant, :subject, 'owner') ON CONFLICT (tenant, subject) DO NOTHING""",
            tenant=tenant, subject=subject)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant", choices=DEMO_TENANTS)
    parser.add_argument("subject", type=UUID)
    args = parser.parse_args()
    bind(args.tenant, args.subject)
    print("Demo owner membership recorded.")
