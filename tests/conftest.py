import os

# Must be set before app modules are imported.
os.environ.setdefault("TOLLBIT_DEMO_PAYMENTS", "1")  # instant demo top-ups in tests
os.environ.setdefault("TOLLBIT_RATE_LIMIT", "0")     # tests register many users quickly
os.environ.setdefault("TOLLBIT_EARNINGS_HOLD_DAYS", "0")  # hold period tested explicitly in test_security.py
