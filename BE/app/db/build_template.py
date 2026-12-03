from __future__ import annotations

from app.db.bootstrap import build_template_db


def main() -> None:
    target = build_template_db()
    size_kb = target.stat().st_size / 1024
    print(f"[MugeStudio BE] Built template DB: {target} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
