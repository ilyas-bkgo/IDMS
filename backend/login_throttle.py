"""Count failed logins in PostgreSQL so app workers share the same limits."""

from datetime import timedelta
from hashlib import sha256

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from models import LoginThrottle

FAILURE_LIMIT = 5
WINDOW = timedelta(minutes=15)


def email_bucket_key(email):
    return sha256(f"email:{email}".encode()).hexdigest()


def lock_buckets(db, email, ip):
    # Separate email and IP limits, and acquire locks in a consistent order.
    keys = [email_bucket_key(email)]
    if ip is not None:
        keys.append(sha256(f"ip:{ip}".encode()).hexdigest())
    keys.sort()
    db.execute(insert(LoginThrottle).values([
        {"key": key, "failures": 0, "expires_at": func.now()} for key in keys
    ]).on_conflict_do_nothing(index_elements=[LoginThrottle.key]))
    buckets = list(db.scalars(select(LoginThrottle).where(
        LoginThrottle.key.in_(keys),
    ).order_by(LoginThrottle.key).with_for_update()))
    now = db.scalar(select(func.clock_timestamp()))
    for bucket in buckets:
        if bucket.expires_at <= now:
            bucket.failures = 0
    return buckets, now


def record_failure(buckets, now):
    for bucket in buckets:
        bucket.failures += 1
        if bucket.failures in (1, FAILURE_LIMIT):
            bucket.expires_at = now + WINDOW
