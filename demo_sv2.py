"""Verified SV2 demo: durable reservations, idempotency and restart with the same DB."""
from demo_checks import run

if __name__ == '__main__':
    run(participant_only=True)
