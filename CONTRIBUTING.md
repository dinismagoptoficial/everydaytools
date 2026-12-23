# Contributing

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q
cd web && npm ci && npm run build
```

Browser tests need the disposable stack in [docs/testing.md](docs/testing.md). Keep interface text in English and Portuguese. Security reports go through [SECURITY.md](SECURITY.md).
