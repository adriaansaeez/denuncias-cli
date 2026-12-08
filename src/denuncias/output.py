"""Toda la salida útil va a stdout como JSON; los errores, a stderr como JSON."""

from __future__ import annotations

import json
import sys
from typing import Any

from .errors import CLIError


def emit(data: Any) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n")


def emit_error(err: CLIError) -> None:
    sys.stderr.write(json.dumps(err.to_dict(), ensure_ascii=False, default=str) + "\n")
