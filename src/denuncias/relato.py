"""Respuestas al cuestionario del relato (motor Assistext de la web).

El agente contesta las preguntas de `denuncias cuestionario <tipo>` y las guarda en
`relato.respuestas_cuestionario` como una lista, en el orden en que se contestan:

    [{"seccion": "datos-hecho-extravio", "pregunta": "a", "respuesta": "a1"},
     {"seccion": "datos-hecho-extravio", "pregunta": "a1a", "respuesta": "a1a2"},
     {"seccion": "datos-hecho-extravio", "pregunta": "a1a2a", "respuesta": "a1a2a0",
      "texto": "Al bajar del autobús me di cuenta de que no llevaba la mochila"}]

`seccion` es el `id_logico` (o el `id`) de la sección; `pregunta` y `respuesta` son los `id` de la
plantilla. Las respuestas de texto libre (`redaction`) llevan `texto`; las de lista (`list`), la
`clave` elegida de `denuncias opciones <lista>`.

Este módulo comprueba las respuestas contra la plantilla en vivo y las convierte al formato que la
web guarda (`assistext_answers_backup`) y envía a `/a7t/templates/generate-text` (`answersPicked`).
"""

from __future__ import annotations

import time
from typing import Any


def _sections(tpl: dict, lang: str = "es") -> list[dict]:
    body = tpl.get(lang, tpl) if isinstance(tpl, dict) else {}
    return list(body.get("questionsTemplate") or [])


def header(tpl: dict, lang: str = "es") -> dict:
    body = tpl.get(lang, tpl) if isinstance(tpl, dict) else {}
    return body.get("header") or {}


def _index(section: dict) -> dict[str, tuple[dict, list[int], int]]:
    """questionId → (pregunta, indexArray, nivel)."""
    idx: dict[str, tuple[dict, list[int], int]] = {}

    def walk(questions: list, path: list[int], level: int) -> None:
        for qi, q in enumerate(questions or []):
            qid = q.get("id")
            if qid:
                idx[qid] = (q, path + [qi], level)
            for ai, a in enumerate(q.get("answers") or []):
                walk(a.get("questions") or [], path + [qi, ai], level + 2)

    walk(section.get("questions") or [], [], 0)
    return idx


def _find_section(sections: list[dict], key: str) -> tuple[int, dict] | None:
    for i, s in enumerate(sections):
        if key in (s.get("id_logico"), s.get("id")):
            return i, s
    return None


def resolve(tpl: dict, respuestas: list[dict], *, lang: str = "es") -> dict:
    """Valida las respuestas y devuelve {secciones: [...], errores: [...], avisos: [...]}."""
    sections = _sections(tpl, lang)
    errores: list[dict] = []
    avisos: list[dict] = []
    por_seccion: dict[int, dict[str, Any]] = {}
    now = int(time.time() * 1000)

    if not isinstance(respuestas, list):
        return {"secciones": [], "avisos": [], "errores": [{
            "campo": "relato.respuestas_cuestionario",
            "mensaje": "Debe ser una lista de {seccion, pregunta, respuesta[, texto]} en orden."}]}

    for n, r in enumerate(respuestas):
        campo = f"relato.respuestas_cuestionario[{n}]"
        found = _find_section(sections, str(r.get("seccion", "")))
        if not found:
            errores.append({"campo": campo, "mensaje": f"Sección '{r.get('seccion')}' no existe en la plantilla.",
                            "validas": [s.get("id_logico") for s in sections]})
            continue
        si, sec = found
        q = _index(sec).get(str(r.get("pregunta", "")))
        if not q:
            errores.append({"campo": campo, "mensaje": f"Pregunta '{r.get('pregunta')}' no existe en '{sec.get('id_logico')}'."})
            continue
        qnode, path, level = q
        answers = qnode.get("answers") or []
        ai = next((i for i, a in enumerate(answers) if a.get("id") == r.get("respuesta")), None)
        if ai is None:
            errores.append({"campo": campo, "mensaje": f"Respuesta '{r.get('respuesta')}' no es válida para '{qnode.get('id')}'.",
                            "validas": [{"id": a.get("id"), "texto": a.get("text") or a.get("list") or ""} for a in answers]})
            continue
        a = answers[ai]
        texto_libre = str(r.get("texto", "")).strip()
        if a.get("redaction") is not None:
            if not texto_libre:
                errores.append({"campo": f"{campo}.texto", "mensaje": "Esta respuesta es de texto libre: falta `texto`."})
            text = (a.get("beforeText") or "") + texto_libre
        elif a.get("list"):
            if not texto_libre:
                errores.append({"campo": f"{campo}.texto", "mensaje": f"Elige una clave de `denuncias opciones {a['list']}`."})
            text = texto_libre
        else:
            text = a.get("value") or a.get("text") or ""
        if a.get("objectSidenpol") or a.get("calidadDenunciante"):
            avisos.append({"campo": campo, "mensaje": "Esta respuesta abre un formulario de la web (objetos o "
                                                     "personas); sus datos salen del expediente."})
        st = por_seccion.setdefault(si, {"sectionId": sec.get("id"), "sectionIndex": si,
                                         "sectionTitle": sec.get("title", ""), "id_logico": sec.get("id_logico"),
                                         "answers": [], "hints": [], "review": [], "_picked": set()})
        st["answers"].append({
            "sectionIndex": si, "sectionId": sec.get("id"), "questionId": qnode.get("id"),
            "indexArray": path + [ai], "levelTree": level, "answerId": a.get("id"),
            "text": text, "textPrimaryLang": text, "isRadio": bool(a.get("radio")),
            "requirementsSet": [], "varsSet": [], "timestamp": now + n,
        })
        st["hints"].append(a.get("hint", ""))
        st["review"].append({"question": qnode.get("questions", ""), "answer": a.get("text") or text,
                             "questionId": qnode.get("id")})
        st["_picked"].add(a.get("id"))

    # Preguntas hijas sin contestar de una respuesta elegida.
    for si, st in por_seccion.items():
        idx = _index(sections[si])
        answered = {x["questionId"] for x in st["answers"]}
        for x in st["answers"]:
            qnode = idx[x["questionId"]][0]
            a = next(a for a in qnode.get("answers") or [] if a.get("id") == x["answerId"])
            for sub in a.get("questions") or []:
                if sub.get("id") not in answered:
                    errores.append({"campo": "relato.respuestas_cuestionario",
                                    "mensaje": f"Falta contestar '{sub.get('id')}' ({sub.get('questions', '')}) "
                                               f"en '{st['id_logico']}'."})
        st["isFinished"] = True
        st["isPartiallyAnswered"] = False
        del st["_picked"]

    obligatorias = [s.get("id_logico") for i, s in enumerate(sections)
                    if not s.get("isOptional") and not s.get("isHidden") and not s.get("requirementsToBeShown")
                    and i not in por_seccion]
    for o in obligatorias:
        errores.append({"campo": "relato.respuestas_cuestionario", "mensaje": f"Falta la sección obligatoria '{o}'."})
    secciones_cond = [s.get("id_logico") for i, s in enumerate(sections)
                      if s.get("requirementsToBeShown") and i not in por_seccion]
    if secciones_cond:
        avisos.append({"campo": "relato.respuestas_cuestionario",
                       "mensaje": "Secciones condicionales sin contestar (la web solo las muestra según el tipo y "
                                  "respuestas anteriores); revisa si aplican.", "secciones": secciones_cond})
    return {"secciones": [por_seccion[k] for k in sorted(por_seccion)], "errores": errores, "avisos": avisos}


def legales(textos: list[dict] | None) -> str:
    """Une textos legales como la web: sin duplicados por _id, ordenados por rank, separados por '</br> '."""
    vistos: set = set()
    uniq = []
    for t in textos or []:
        if t.get("_id") in vistos:
            continue
        vistos.add(t.get("_id"))
        uniq.append(t)
    uniq.sort(key=lambda t: t.get("rank", 0))
    return "</br> ".join(t.get("text", "") for t in uniq)


def html(header_html: str, secciones: list[tuple[str, str]], footer_html: str) -> str:
    """Compone el HTML del relato (`textoLibre`) con las etiquetas que usa la web."""
    body = "".join(f'<section class="wig-section" id="{sid}">{txt}</section>' for sid, txt in secciones)
    return f'<header class="wig-header">{header_html}</header>{body}<footer class="wig-footer">{footer_html}</footer>'
