"""Sandbox entry point: `python -I -m researchmate.core.ingestion.sandbox <max_pages>`.

Reads PDF bytes from stdin and writes one JSON object to stdout:
  {"ok": true, "document": {...}}  or  {"ok": false, "code": "...", "message": "..."}
Resource limits are applied by the parent (runner.py) before this process starts.
"""

from __future__ import annotations

import json
import sys


def main() -> int:
    max_pages = int(sys.argv[1])
    data = sys.stdin.buffer.read()
    from researchmate.core.ingestion.parser import ParseRejected, parse_pdf_bytes

    try:
        parsed = parse_pdf_bytes(data, max_pages=max_pages)
    except ParseRejected as exc:
        sys.stdout.write(json.dumps({"ok": False, "code": exc.code, "message": str(exc)}))
        return 0
    sys.stdout.write(json.dumps({"ok": True, "document": parsed.model_dump(mode="json")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
