#!/usr/bin/env bash
set -euo pipefail

mkdir -p /var/run/mysqld
chown mysql:mysql /var/run/mysqld || true
if ! mysqladmin ping -h 127.0.0.1 --silent >/dev/null 2>&1; then
  service mariadb start
fi

mkdir -p instance/uploads
.venv/bin/flask --app app.py db upgrade || .venv/bin/python -c "from app import create_app; from smarthire.extensions import db; app=create_app(); app.app_context().push(); db.create_all()"

exec .venv/bin/python app.py
