.PHONY: check pr

check:
	uv lock --check
	uv sync --locked --managed-python
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	uv run --locked pyright
	uv run --locked pytest -q
	uv build

pr:
	bash scripts/pr.sh
