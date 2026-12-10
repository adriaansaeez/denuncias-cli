"""Cuestionario del relato ("Assistext", /a7t): se lee en vivo de la web con la sesión del usuario.

La web guarda las preguntas de cada tipo en el servidor y pueden cambiar. Por eso el CLI no las
copia: las descarga y devuelve tanto la plantilla original (`raw`) como una lista normalizada de
preguntas detectadas (`preguntas`), para que el agente sepa qué datos pedir a la persona.
"""

from __future__ import annotations

import re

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


def _clase_respuesta(a: dict) -> str:
    """Cómo se contesta una respuesta de la plantilla a7t (lo que el agente debe poner en `respuestas_cuestionario`)."""
    t = str(a.get("type") or "")
    if (a.get("objectSidenpol") or {}).get("type"):
        return "formulario:" + a["objectSidenpol"]["type"]  # sin `texto`: el CLI lo rellena desde el expediente
    if a.get("dannosSidenpol"):
        return "formulario:dannos"
    if a.get("bank"):
        return "formulario:cargos"
    if t.startswith("date-time"):
        return "fecha_hora"  # texto 'YYYY-MM-DD HH:MM'
    if t == "date":
        return "fecha"  # texto 'YYYY-MM-DD'
    if a.get("currencyValue"):
        return "importe"
    if a.get("redaction") is not None:
        return "texto_libre"
    if a.get("list"):
        return "lista:" + str(a["list"])
    if a.get("genericModal"):
        return "marcar"  # en la web es una lista para marcar; aquí basta `texto` con lo marcado
    if a.get("filiation"):
        return "filiacion"
    if a.get("radio") or str(a.get("text") or "").strip():
        return "opcion"
    return "escribir"


def secciones(tpl: Any) -> list[dict]:
    """Secciones → preguntas → respuestas de la plantilla, con los ids que usa `relato.respuestas_cuestionario`."""
    es = tpl.get("es", tpl) if isinstance(tpl, dict) else {}
    out = []

    def preguntas(qs: list, nivel: int) -> list[dict]:
        res = []
        for q in qs or []:
            if not isinstance(q, dict):
                continue
            resp = []
            for a in q.get("answers") or []:
                if not isinstance(a, dict):
                    continue
                r = {"id": a.get("id"), "texto": re.sub(r"<[^>]+>", "", str(a.get("text") or "")).strip(),
                     "como": _clase_respuesta(a)}
                if a.get("questions"):
                    r["siguientes"] = preguntas(a["questions"], nivel + 1)
                resp.append(r)
            res.append({"id": q.get("id"), "pregunta": re.sub(r"<[^>]+>", "", str(q.get("questions") or "")).strip(),
                        **({"varias": True} if q.get("multiSelect") else {}),
                        # Solo aparece si se cumplen condiciones de respuestas anteriores (p. ej. vehículo): si no
                        # aplica a tu caso, no la contestes.
                        **({"condicional": True} if q.get("requirementsToBeShown") else {}), "respuestas": resp})
        return res

    for sec in es.get("questionsTemplate") or []:
        if not isinstance(sec, dict):
            continue
        idl = sec.get("id_logico", "")
        oculta = bool(sec.get("isHidden")) or idl.startswith(("hide-", "resumen-")) or not sec.get("questions")
        out.append({"seccion": idl, "oculta": oculta,
                    "condicional": bool(sec.get("requirementsToBeShown")),
                    "preguntas": preguntas(sec.get("questions") or [], 0)})
    return out


def questionnaire(c: Client, tipo: catalog.Tipo, lang: str = "es", include_raw: bool = True) -> dict:
    tid = template_id_for(c, tipo, lang)
    tpl = unwrap(c.get(f"/a7t/templates/{lang}/{tid}", auth=True, raw=True))
    out: dict[str, Any] = {
        "tipo": tipo.id,
        "template_id": tid,
        "secciones": secciones(tpl),
        "nota": ("Contesta en `relato.respuestas_cuestionario` con {seccion, pregunta, respuesta} usando estos ids. "
                 "Salta las secciones `oculta` y las preguntas `condicional` que no apliquen. "
                 "`como`: opcion (solo el id), texto_libre/escribir/importe/lista:X/marcar (con `texto`), "
                 "fecha_hora ('YYYY-MM-DD HH:MM'), fecha ('YYYY-MM-DD'), formulario:X (sin `texto`, sale del "
                 "expediente). `siguientes` son preguntas que solo aparecen al elegir esa respuesta."),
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
    def par(d: Any) -> dict:
        if not isinstance(d, dict):
            return {"clave": d, "valor": d}
        # La mayoría de listas usan {key, value}; algunas (municipios) {id, cod, val}.
        clave = next((d[k] for k in ("key", "cod", "codigo", "id") if d.get(k) not in (None, "")), None)
        valor = next((d[k] for k in ("value", "val", "valor", "name") if d.get(k) not in (None, "")), None)
        return {"clave": clave, "valor": valor}

    return {"lista": list_name, "opciones": [par(d) for d in data]}
