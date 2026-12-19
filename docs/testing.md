# Tests

## Python

```bash
python -m venv .venv
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
python -m ruff check app tests scripts
```

These tests use a temporary database and job directory. They cover auth, sessions, CSRF, ownership, uploads, quotas, retention, the queue, archive limits, format checks, phone upload, recipes and redaction.

`tests/test_install.py` checks the installer helpers without root.

## Browser

```bash
cd web
npm ci
npx playwright install --with-deps chromium
```

Use the disposable stack below, never a real install.

## Docker

```bash
bash scripts/test-stack.sh up
cd web && npm run test:e2e
cd .. && .venv/bin/python tests/docker_smoke.py
bash scripts/test-stack.sh down
```

The test stack listens on `http://127.0.0.1:8087` and uses its own volume.
