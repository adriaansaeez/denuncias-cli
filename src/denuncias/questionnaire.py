"""Cuestionario del relato ("Assistext", /a7t): se lee en vivo de la web con la sesión del usuario.

La web guarda las preguntas de cada tipo en el servidor y pueden cambiar. Por eso el CLI no las
copia: las descarga y devuelve tanto la plantilla original (`raw`) como una lista normalizada de
preguntas detectadas (`preguntas`), para que el agente sepa qué datos pedir a la persona.
"""

from __future__ import annotations

from typing import Any

from . import catalog
from .client import Client, unwrap
from .errors import NotFound, Unavailable

TEXT_KEYS = ("question", "pregunta", "title", "titulo", "text", "texto", "label", "name")
OPTION_KEYS = ("answers", "respuestas", "options", "opciones", "responses", "choices")


def templates(c: Client, lang: str = "es") -> list[dict]:
    body = c.get(f"/a7t/templates/{lang}", auth=True, raw=True)
    return body.get("allTitles", []) if isinstance(body, dict) else []


def template_id_for(c: Client, tipo: catalog.Tipo, lang: str = "es") -> str:
    for t in templates(c, lang):
        if t.get("id_logic") == tipo.id_logic:
            if not t.get("available", True):
                raise Unavailable(f"La web tiene desactivado ahora el tipo '{tipo.id}'.")
            return t["id"]
    if tipo.template_id:
        return tipo.template_id
    raise NotFound(f"La web no tiene plantilla de cuestionario para '{tipo.id}'.")


def _text(node: dict) -> str | None:
    for k in TEXT_KEYS:
        v = node.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _options(node: dict) -> list | None:
    for k in OPTION_KEYS:
        v = node.get(k)
        if isinstance(v, list) and v:
            return v
    return None


def extract_questions(tpl: Any) -> list[dict]:
    """Recorre la plantilla y saca los nodos que parecen preguntas (texto + opciones o tipo de campo)."""
    found: list[dict] = []
    seen: set[int] = set()

    def walk(node: Any, path: str) -> None:
        if isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{path}[{i}]")
            return
        if not isinstance(node, dict) or id(node) in seen:
            return
        seen.add(id(node))
        text = _text(node)
        opts = _options(node)
        kind = node.get("type") or node.get("tipo") or node.get("inputType")
        if text and (opts or kind):
            q: dict[str, Any] = {"path": path, "texto": text}
            for k in ("id", "_id", "key", "idSection", "idQuestion"):
                if k in node:
                    q["id"] = node[k]
                    break
            if kind:
                q["tipo"] = kind
            if node.get("required") is not None:
                q["obligatoria"] = bool(node.get("required"))
            if opts:
                q["opciones"] = [
                    {"texto": _text(o) or str(o.get("value", "")), **({"id": o.get("id") or o.get("_id")} if (o.get("id") or o.get("_id")) else {})}
                    if isinstance(o, dict) else {"texto": str(o)}
                    for o in opts
                ]
            found.append(q)
        for k, v in node.items():
            if k in OPTION_KEYS:
                for i, o in enumerate(v if isinstance(v, list) else []):
                    if isinstance(o, dict):
                        for kk, vv in o.items():
                            if isinstance(vv, (dict, list)):
                                walk(vv, f"{path}.{k}[{i}].{kk}")
                continue
            if isinstance(v, (dict, list)):
                walk(v, f"{path}.{k}")

    walk(tpl, "$")
    return found


def questionnaire(c: Client, tipo: catalog.Tipo, lang: str = "es", include_raw: bool = True) -> dict:
    tid = template_id_for(c, tipo, lang)
    tpl = unwrap(c.get(f"/a7t/templates/{lang}/{tid}", auth=True, raw=True))
    out: dict[str, Any] = {
        "tipo": tipo.id,
        "template_id": tid,
        "preguntas": extract_questions(tpl),
        "nota": "`preguntas` es una lectura automática de la plantilla; ante dudas, usa `raw`.",
    }
    if include_raw:
        out["raw"] = tpl
    return out


def options(c: Client, list_name: str, params: str | None = None) -> dict:
    q = {"listName": list_name}
    if params:
        q["params"] = params
    body = c.get("/a7t/options", params=q, auth=True, raw=True)
    data = body.get("data", []) if isinstance(body, dict) else []
    return {"lista": list_name, "opciones": [{"clave": d.get("key"), "valor": d.get("value")} for d in data]}
