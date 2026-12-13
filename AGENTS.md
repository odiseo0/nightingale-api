# Nightingale API

- Stack: Python 3.15, FastAPI, Pydantic v2, SQLAlchemy async, PostgreSQL.
- Structure tests: `uv run python -m unittest discover -s tests -p "test_*structure*.py" -v`
- Unit tests: `uv run python -m unittest <test_module>`
- Contracts check: `uv run python scripts/export_contracts.py --check`
