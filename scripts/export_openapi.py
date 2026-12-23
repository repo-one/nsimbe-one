r"""Write the live FastAPI OpenAPI document to docs/api/openapi.json.

Run from the repo root:  backend\.venv\Scripts\python scripts\export_openapi.py
The output is deterministic (sorted keys, 2-space indent, trailing newline), so it can be
committed and compared with the live app by backend/tests/test_docs_openapi.py.
It reads no database and makes no network call.
"""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
OUTPUT = REPO_ROOT / "docs" / "api" / "openapi.json"


def render_openapi() -> str:
    """The OpenAPI JSON text for a freshly created app."""
    sys.path.insert(0, str(BACKEND_DIR))
    from app.main import create_app

    return json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    text = render_openapi()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT.relative_to(REPO_ROOT)} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
