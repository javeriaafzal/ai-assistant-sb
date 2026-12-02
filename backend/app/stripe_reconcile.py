"""Bounded operator-run recovery for durable Stripe test attempts."""
from datetime import UTC, datetime

from fastapi import HTTPException

from . import commerce, stripe_checkout, stripe_test
from .db import engine, execute


def candidate(db, identifier):
    scope = stripe_checkout.event_scope(db, identifier)
    return (scope, stripe_checkout.attempt(db, scope, identifier)) if scope else None


def reconcile_pending():
    stripe_test.credentials()
    with engine().begin() as db:
        identifiers = list(execute(db, "SELECT public.stripe_test_pending()").scalars())
    processed = failures = 0
    for identifier in identifiers:
        try:
            with engine().begin() as db:
                result = candidate(db, identifier)
            if not result:
                continue
            scope, row = result
            if row["status"] == "reserved" and row["provider_id"] is None:
                if (row["expires_at"] - datetime.now(UTC)).total_seconds() <= 1800:
                    with engine().begin() as db:
                        stripe_checkout.event_scope(db, identifier)
                        commerce.lock_session(db, scope)
                        current = stripe_checkout.attempt(db, scope, identifier, lock=True)
                        if current["status"] == "reserved":
                            stripe_checkout.mark(db, scope, identifier, "reconciliation_required")
                else:
                    result = stripe_test.request("POST", "", row["parameters"], identifier)
                    with engine().begin() as db:
                        stripe_checkout.event_scope(db, identifier)
                        stripe_checkout.attach(db, scope, identifier, result)
            elif row["status"] == "payment_pending" and row["provider_id"]:
                provider = stripe_test.retrieve(row["provider_id"])
                with engine().begin() as db:
                    stripe_checkout.event_scope(db, identifier)
                    stripe_checkout.reconcile(db, scope, identifier, provider)
            processed += 1
        except HTTPException:
            failures += 1
    return processed, failures


if __name__ == "__main__":
    success, failed = reconcile_pending()
    print(f"Stripe test reconciliation processed {success}, provider errors {failed}")
    raise SystemExit(int(failed > 0))
