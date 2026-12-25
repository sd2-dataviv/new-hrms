# AI HR Management System — Backend (FastAPI)
FROM python:3.11-slim

# PIP_DEFAULT_TIMEOUT / PIP_RETRIES: survive a slow or flaky link to PyPI
# instead of failing (or hanging) on the first dropped connection.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=100 \
    PIP_RETRIES=10

WORKDIR /app

# 49 A1: the security fixes out since the base image was made
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*

# No build tools. Every pinned dependency (bcrypt, cryptography, psycopg2-binary,
# reportlab, Pillow, lxml, ...) ships a prebuilt manylinux wheel for Python 3.11,
# so no compiler is needed. The old `apt-get install build-essential ...` pulled
# ~84 MB (57 packages) from deb.debian.org on every uncached build, and on a slow
# link apt stalled in a "Tried to start delayed item" loop that never finished.
#
# --only-binary=:all: keeps it that way: if a future dependency has no wheel the
# build fails immediately with a clear pip error, rather than needing compilers.
COPY requirements.txt .
RUN pip install --only-binary=:all: -r requirements.txt && pip uninstall -y setuptools

# 35 B6: a non-root user; it owns only the folders the app writes to (the file volumes mount there)
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app

# App source.
COPY . .
RUN mkdir -p stored_documents employee_documents && chown -R app:app stored_documents employee_documents

USER 10001
EXPOSE 8020

# Run migrations, seed (idempotent — skips if already seeded), the database logins (§66 phase 6:
# app.db_roles, as the owner), then serve as the runtime login hrms_runtime when RUNTIME_DB_PASSWORD is set
# (it can't change audit rows; the owner's password is left out of uvicorn's environment).
# WEB_CONCURRENCY = uvicorn worker processes (default 1; production sets 2+ with
# RUN_SCHEDULER=false and a separate scheduler container: docker-compose.prod.yml).
# exec: uvicorn gets docker's stop signal directly and shuts down cleanly.
# The production `scheduler` container runs the same image with
#   python -m app.db_roles exec -- python -m app.scheduler_main
CMD ["sh", "-c", "alembic upgrade head && python seed.py && python -m app.db_roles setup && exec python -m app.db_roles exec -- uvicorn app.main:app --host 0.0.0.0 --port 8020 --workers ${WEB_CONCURRENCY:-1}"]
