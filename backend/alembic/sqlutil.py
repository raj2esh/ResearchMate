"""Split a SQL script into statements, keeping $$-quoted bodies intact.

asyncpg executes one statement per call, so migrations run the script statement by statement.
"""

from __future__ import annotations

from pathlib import Path

SQL_DIR = Path(__file__).parent / "sql"


def split_sql(script: str) -> list[str]:
    statements, buf, in_dollar = [], [], False
    for line in script.splitlines():
        stripped = line.strip()
        if not in_dollar and (not stripped or stripped.startswith("--")):
            continue
        buf.append(line)
        if line.count("$$") % 2 == 1:
            in_dollar = not in_dollar
        if not in_dollar and stripped.endswith(";"):
            statements.append("\n".join(buf).rstrip().rstrip(";"))
            buf = []
    if buf and "\n".join(buf).strip():
        statements.append("\n".join(buf))
    return statements


def load(name: str) -> list[str]:
    return split_sql((SQL_DIR / name).read_text())
