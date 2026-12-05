"""Sample people created in DEMO_MODE.

Created by seed.py. The login page's "Test accounts" card lists the same
logins from frontend/src/services/demoAccounts.js — change both together.
None of this is created when DEMO_MODE=false.
"""

DEMO_ACCOUNTS = [
    {
        "name": "Admin User",
        "email": "admin@company.com",
        "password": "admin123",
        "department": "HR",
        "designation": "HR Manager",
        "monthly_salary": 12000.0,
        "role": "admin",
    },
    {
        "name": "Alice Johnson",
        "email": "alice@company.com",
        "password": "employee123",
        "department": "Engineering",
        "designation": "Software Engineer",
        "monthly_salary": 8000.0,
        "role": "employee",
    },
    {
        "name": "Bob Martinez",
        "email": "bob@company.com",
        "password": "employee123",
        "department": "Design",
        "designation": "UI/UX Designer",
        "monthly_salary": 7000.0,
        "role": "employee",
    },
    {
        # Carol is the manager: Alice and Bob report to her (wired up after
        # insert, once ids exist). Seeding a real reporting line means the
        # manager-scoped endpoints have something to be tested against.
        "name": "Carol Singh",
        "email": "carol@company.com",
        "password": "employee123",
        "department": "Engineering",
        "designation": "Engineering Manager",
        "monthly_salary": 9500.0,
        "role": "manager",
    },
]

# email -> email of their reporting manager
REPORTING_LINES = {
    "alice@company.com": "carol@company.com",
    "bob@company.com":   "carol@company.com",
}
