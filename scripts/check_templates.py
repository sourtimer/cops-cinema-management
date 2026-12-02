"""Offline sanity checks: import the app and compile every Jinja template."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


def main() -> int:
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    failures = []
    with app.app_context():
        names = sorted(app.jinja_env.list_templates())
        for name in names:
            try:
                app.jinja_env.get_template(name)
            except Exception as exc:  # noqa: BLE001 - report every template failure
                failures.append((name, type(exc).__name__, str(exc)))
    print(f"{len(names)} templates checked, {len(failures)} failed")
    for name, kind, message in failures:
        print(f"FAIL {name}: {kind}: {message}")
    print(f"{len(list(app.url_map.iter_rules()))} routes registered")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
