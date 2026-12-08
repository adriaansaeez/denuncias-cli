"""Sesión de la Oficina Virtual guardada en disco (solo legible por el usuario)."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .errors import AuthRequired


def config_dir() -> Path:
    if d := os.environ.get("DENUNCIAS_CONFIG_DIR"):
        return Path(d)
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "denuncias-cli"


def session_path() -> Path:
    return config_dir() / "session.json"


@dataclass
class Session:
    access: str
    refresh: str | None
    expires_at: float  # epoch seconds
    user_id: str | None = None
    session_id: str | None = None

    @property
    def seconds_left(self) -> int:
        return max(0, int(self.expires_at - time.time()))

    @property
    def expired(self) -> bool:
        return self.seconds_left <= 0

    def public(self) -> dict:
        return {
            "autenticado": not self.expired,
            "expira_en_segundos": self.seconds_left,
            "expira": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.expires_at)),
            "session_id": self.session_id,
        }


def from_token(token: dict, *, user_id: str | None, session_id: str | None) -> Session:
    expires_in = token.get("sessionExpiresIn")
    # La web da sessionExpiresIn en segundos o milisegundos según versión; normalizamos.
    if isinstance(expires_in, (int, float)):
        secs = expires_in / 1000 if expires_in > 10 * 24 * 3600 else expires_in
    else:
        secs = 2 * 3600
    return Session(token["access"], token.get("refresh"), time.time() + secs, user_id, session_id)


def save(s: Session) -> Path:
    p = session_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(asdict(s), f)
    os.replace(tmp, p)
    return p


def load(required: bool = True) -> Session | None:
    p = session_path()
    if not p.exists():
        if required:
            raise AuthRequired(
                "No hay sesión iniciada en la Oficina Virtual de Denuncias.",
                hint="La persona denunciante debe ejecutar `denuncias auth login` y completar el CAPTCHA, el SMS y el email.",
            )
        return None
    s = Session(**json.loads(p.read_text()))
    if s.expired and required:
        raise AuthRequired(
            "La sesión ha caducado (máximo 2 horas).",
            hint="Ejecuta `denuncias auth login` de nuevo. La denuncia debe completarse en una única sesión.",
        )
    return s


def clear() -> bool:
    p = session_path()
    if p.exists():
        p.unlink()
        return True
    return False
