# Server Inventory

An async REST API that keeps a list of servers.

- FastAPI with CRUD and Swagger
- PostgreSQL
- Login with JWT, roles `admin` and `viewer`
- Logs, metrics and traces

## Run

Needs Python 3.12 and a running PostgreSQL.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env   # then fill in the values
.venv/bin/fastapi dev app/main.py
```

Open http://127.0.0.1:8000/docs

## Test

```bash
.venv/bin/python -m pytest
```

The tests start their own temporary PostgreSQL and never touch the real data.
