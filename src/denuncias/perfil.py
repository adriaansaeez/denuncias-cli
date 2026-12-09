"""Perfil del denunciante: sus datos se guardan una vez en local y se reutilizan en cada expediente.

Se guarda en `<config>/perfil.json` con permisos 0600 (solo el usuario). Nunca se envía a ningún
sitio por sí mismo: `plantilla` y `enviar` lo copian en el bloque `denunciante` del expediente.
"""

from __future__ import annotations

import copy
import json
import os
from typing import Any

from .errors import UsageError, ValidationFailed
from .expediente import DENUNCIANTE, check_denunciante
from .session import config_dir


def perfil_path():
    return config_dir() / "perfil.json"


def load() -> dict | None:
    p = perfil_path()
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise UsageError(f"{p} está dañado: {e}. Bórralo con `denuncias perfil borrar`.") from e


def _normalize(d: dict) -> dict:
    """Se queda solo con las claves conocidas del denunciante (descarta lo que no sea del perfil)."""
    out = copy.deepcopy(DENUNCIANTE)
    for k, v in d.items():
        if k not in out:
            continue
        if isinstance(out[k], dict) and isinstance(v, dict):
            out[k].update({kk: vv for kk, vv in v.items() if kk in out[k]})
        else:
            out[k] = v
    return out


def save(d: dict) -> dict:
    if not isinstance(d, dict):
        raise UsageError("El perfil debe ser un objeto JSON con los campos de `denunciante`.")
    if "denunciante" in d and isinstance(d["denunciante"], dict):
        d = d["denunciante"]  # se acepta también un expediente completo
    perfil = _normalize(d)
    errores, avisos = check_denunciante(perfil, prefix="perfil")
    if errores:
        raise ValidationFailed("El perfil tiene errores; no se ha guardado.",
                               details={"errores": errores, "avisos": avisos})
    p = perfil_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(perfil, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    os.chmod(p, 0o600)
    return {"guardado": True, "ruta": str(p), "avisos": avisos}


def clear() -> dict:
    p = perfil_path()
    existed = p.exists()
    if existed:
        p.unlink()
    return {"borrado": existed}


def _fill(dst: dict, src: dict) -> list[str]:
    """Rellena en `dst` los campos vacíos con los de `src`. Devuelve los campos copiados."""
    copied: list[str] = []
    for k, v in src.items():
        if isinstance(v, dict):
            sub = dst.setdefault(k, {})
            if isinstance(sub, dict):
                copied += [f"{k}.{c}" for c in _fill(sub, v)]
        elif v not in ("", None) and dst.get(k) in ("", None):
            dst[k] = v
            copied.append(k)
    return copied


def apply(exp: dict, perfil: dict | None = None) -> tuple[dict, list[str]]:
    """Copia el perfil en los campos vacíos de `exp.denunciante`; lo que ya venga relleno se respeta."""
    perfil = perfil if perfil is not None else load()
    if not perfil:
        return exp, []
    d: dict[str, Any] = exp.setdefault("denunciante", copy.deepcopy(DENUNCIANTE))
    return exp, _fill(d, perfil)
