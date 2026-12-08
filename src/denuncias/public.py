"""Datos públicos de la web (no requieren sesión): disponibilidad, límites y textos informativos."""

from __future__ import annotations

import html
import json
import re
import time
from typing import Any

from . import BASE_URL
from . import catalog
from .client import Client, unwrap
from .session import config_dir

I18N_TTL = 24 * 3600


def availability(c: Client) -> dict:
    body = c.get("/public/complaint-availability", raw=True)
    return {"no_disponibles": body.get("unavailable", []), "solo_firma_en_comisaria": body.get("officeSignOnly", [])}


def config(c: Client) -> dict:
    return unwrap(c.get("/config/ovd"))


def i18n(c: Client, lang: str = "es", refresh: bool = False) -> dict:
    cache = config_dir() / "cache" / f"i18n-{lang}.json"
    if not refresh and cache.exists() and time.time() - cache.stat().st_mtime < I18N_TTL:
        return json.loads(cache.read_text())
    r = c._http.get(f"{BASE_URL}/assets/i18n/{lang}.json")
    r.raise_for_status()
    data = r.json()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False))
    return data


_TAG = re.compile(r"<[^>]+>")


def html_to_lines(fragment: str) -> list[str]:
    """Convierte el HTML de la web en una lista de líneas legibles (las <li> anidadas, con sangría)."""
    s = fragment.replace("<br>", "\n").replace("<br/>", "\n")
    out: list[str] = []
    depth = 0
    for tok in re.split(r"(<\/?(?:ul|li|p)[^>]*>)", s):
        low = tok.lower()
        if low.startswith("<ul"):
            depth += 1
        elif low.startswith("</ul"):
            depth = max(0, depth - 1)
        elif low.startswith("<li"):
            out.append("  " * max(0, depth - 1) + "- ")
        elif low.startswith("</li") or low.startswith("<p") or low.startswith("</p"):
            out.append("")
        else:
            text = html.unescape(_TAG.sub("", tok))
            text = re.sub(r"[ \t]+", " ", text)
            if out and out[-1].strip() in ("-",) or (out and out[-1].endswith("- ")):
                out[-1] += text.strip()
            elif text.strip():
                out.append(text.strip())
    return [l.rstrip() for l in out if l.strip() and l.strip() != "-"]


def info(c: Client, tipo: catalog.Tipo) -> dict[str, Any]:
    data = i18n(c)
    key = tipo.id_logic.upper()
    block = data.get("INFO", {}).get(key)
    if not block:
        return {"tipo": tipo.id, "info": None, "nota": "La web no publica información previa para este tipo."}
    names = {"DEFINITION": "definicion", "EXAMPLES": "ejemplos", "WARNINGS": "advertencias",
             "ADVICES": "consejos", "REQUIREMENTS": "que_necesita"}
    out: dict[str, Any] = {"tipo": tipo.id, "titulo": block.get("TITLE")}
    for k, name in names.items():
        if k in block:
            out[name] = html_to_lines(block[k])
    instr = data.get("INFO", {}).get("INSTRUCTIONS", {}).get("CONTENT")
    if instr:
        out["instrucciones"] = html_to_lines(instr)
    return out
