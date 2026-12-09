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

Otros tipos de respuesta (vistos en robo con fuerza):

- Fecha y hora (`type` empieza por `date-time`): `texto` con "YYYY-MM-DD HH:MM". Si falta, se usa la
  fecha del expediente (`hecho.fecha_inicio`/`hora_inicio` para la de inicio, `fecha_fin`/`hora_fin`
  para la de descubrimiento).
- Campo de escribir sin opciones (respuesta con `text` vacío y no `radio`, p. ej. "¿Cuántas personas
  autoras llegó a ver?"): `texto` con lo que se escribiría (un número, una descripción...).
- Selección múltiple ("Seleccione todas las opciones que correspondan"): `respuesta` puede ser una
  lista de ids, p. ej. `["a0", "a2"]`.
- Fecha sola (`type: date`): `texto` "YYYY-MM-DD". Importe (`currencyValue`): `texto` con el número.
- Lista para marcar de la web (`genericModal`, p. ej. quién tiene llaves del vehículo): `texto` con lo
  marcado.

- Relación de daños (`dannosSidenpol`, en daños): no lleva `texto`; el CLI escribe la lista igual que la
  web a partir de `dannos` del expediente ([{objeto, tipo_danno, ubicacion, valoracion_eur}]).

- Tarjeta de pago y móvil (`objectSidenpol` bankCard / phoneWithoutNumeration, sección
  objetos-interes-policial): no llevan `texto`; salen de `objetos` del expediente con tipo 'tarjeta' (una
  respuesta para todas) o 'movil' (un móvil por respuesta, en orden). Con número de tarjeta, IMEI o documentos
  de identidad todavía no está comprobado.

- Cargos bancarios (`bank: true`, en estafa): no lleva `texto`; la web pone una frase fija y la lista sale de
  `cargos` del expediente (sección oculta `resumen-cargos`, que el CLI rellena solo). Número de tarjeta o IBAN
  (`type` con máscara, p. ej. "0000-0000-0000-0000"): `texto` con el número; se guarda sin guiones ni espacios.

Algunas respuestas escriben en la diligencia (`updateDiligencia`, p. ej. si la documentación del
vehículo estaba dentro → `vehiculo.documentos = "V"`); salen en `actualizaciones` y `preparar` las aplica.

Este módulo comprueba las respuestas contra la plantilla en vivo y las convierte al formato que la
web guarda (`assistext_answers_backup`) y envía a `/a7t/templates/generate-text` (`answersPicked`).
"""

from __future__ import annotations

import re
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


def _es_fecha(a: dict) -> bool:
    return str(a.get("type") or "").startswith("date-time")


def _es_dia(a: dict) -> bool:
    return str(a.get("type") or "") == "date"


def _es_fin(a: dict) -> bool:
    # `date-time-start-end-complaint` (recuperación de vehículo) es una fecha de inicio que la web copia también al fin.
    t = str(a.get("type") or "")
    return "end-complaint" in t and "start-end" not in t


def _de_hecho(a: dict) -> bool:
    """Fechas del propio hecho (inicio o descubrimiento): se pueden sacar de `hecho`."""
    t = str(a.get("type") or "")
    return t.endswith("start-complaint") or t.endswith("end-complaint")


def _euros(v: str) -> str | None:
    try:
        n = float(str(v).replace(",", "."))
    except ValueError:
        return None
    entero = f"{n:,.2f}".rstrip("0").rstrip(".").replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{entero} euros (EUR)"


def _miles(v: Any) -> str:
    """Formato de la web para euros: 1.234 o 1.234,50."""
    n = float(v)
    if n.is_integer():
        return f"{int(n):,}".replace(",", ".")
    ent, dec = f"{n:.2f}".split(".")
    return f"{int(ent):,}".replace(",", ".") + "," + dec


def _primera_mayus(t: str) -> str:
    return t[:1].upper() + t[1:] if t else t


def dannos_html(dannos: list[dict]) -> str:
    """Lista de daños tal como la escribe la web (servicio `dannos-listado`, textos de es.json)."""
    out = '<article id="listado-dannos" class="listado-dannos"><ul class="hover-modal">'
    total = 0.0
    for d in dannos:
        li = (f"<li>Objeto afectado: <strong>{_primera_mayus(str(d.get('objeto', '')))}</strong>. "
              f"Tipo de daño: <strong>{d.get('tipo_danno', '')}</strong>")
        if str(d.get("ubicacion") or "").strip():
            li += f", Ubicación: <strong>{_primera_mayus(str(d['ubicacion']))}</strong>"
        v = d.get("valoracion_eur")
        if v not in (None, "", 0):
            li += f", con una valoración económica aproximada de: <strong>{_miles(v)} euros</strong>."
            total += float(v)
        else:
            li += ", no pudiendo determinar su valoración económica en este momento."
        out += li + "</li>"
    out += "</ul>"
    if total:
        out += ('<div id="listado-dannos-valor-total">-- La estimación de los daños valorados económicamente asciende '
                f"en su conjunto a un <u>TOTAL DE {_miles(total)} EUROS</u>, sin perjuicio de la valoración técnica o "
                "pericial que, en su caso, pudiera realizarse.</div>")
    else:
        out += ('<div id="listado-dannos-valor-total">-- En estos momentos no puede aportar una valoración económica '
                "total de los daños, por lo que se le informa de que deberá recabar dicho dato a la mayor brevedad "
                "posible, para el caso de que resulte necesario y le fuera requerido por la Policía o por la "
                "Autoridad Judicial que conozca de los hechos.</div>")
    return out + "</article>"


def _dannos_records(dannos: list[dict]) -> list[dict]:
    import secrets
    return [{"objeto": str(d.get("objeto", "")).lower(), "tipoDanno": d.get("tipo_danno", ""),
             "ubicacion": d.get("ubicacion", "") or "",
             "aportaValoracion": "Sí" if d.get("valoracion_eur") not in (None, "", 0) else "No",
             **({"valoracion": d["valoracion_eur"]} if d.get("valoracion_eur") not in (None, "", 0) else {}),
             "id": secrets.token_hex(6)} for d in dannos]


FRASE_CARGOS = "-- Se relacionan los cargos bancarios no autorizados en el resumen final del atestado."


def _importe(v: Any) -> str:
    """`importeFormatted` de la web: 49,90 · 50 · 1.234,50 (solo un punto de miles)."""
    n = float(v)
    ent, dec = f"{n:.2f}".split(".")
    out = ent if dec == "00" else f"{ent},{dec}"
    if len(ent) > 3:
        out = ent[:-3] + "." + ent[-3:] + ("" if dec == "00" else f",{dec}")
    return out


def cargos_html(cargos: list[dict]) -> str:
    """`cargosToString` de la web para cargos sin numeración (los del cuestionario de estafa)."""
    out = '<article id="cargos-bancarios" class="cargos-bancarios"><ul class="hover-modal">'
    total = 0.0
    for c in cargos:
        li = f"<li>En fecha:  <strong>{c['fecha']}</strong>"
        li += f", un importe de <strong>{_importe(c['importe'])}</strong>"
        li += "<strong> euros (EUR)</strong>"
        if c.get("conceptoOperacion"):
            li += f', concepto de la operación <strong>"{c["conceptoOperacion"]}"</strong>'
        if c.get("comercio"):
            li += f", comercio de la operación o cajero {_primera_mayus(c['comercio'])}"
        if c.get("pais"):
            li += f",  ({_primera_mayus(c['pais'])})"
        if c.get("localidad"):
            li += f", en la localidad de {_primera_mayus(c['localidad'])}"
        li += "." if c.get("charged", "").endswith("true") else \
            ", significando que, este cargo, en el momento de presentar la denuncia, aún no se ha hecho efectivo."
        out += li + "</li>"
        total += int(c["importe"]) if isinstance(c["importe"], str) else c["importe"]
    out += ('</ul><div id="cargos-bancarios-valor-total">-- El <strong>IMPORTE TOTAL</strong> de los cargos no '
            f"autorizados asciende a <u>{_importe(total)} euros (EUR)</u></div></article>")
    return out


def _es_campo(a: dict) -> bool:
    """Respuesta sin opción que elegir: la web muestra un campo para escribir."""
    return (not a.get("radio") and not str(a.get("text") or "").strip() and a.get("redaction") is None
            and not a.get("list") and not _es_fecha(a) and not _es_dia(a) and not a.get("objectSidenpol")
            and not a.get("calidadDenunciante") and not a.get("filiation") and not a.get("currencyValue")
            and not a.get("genericModal") and not a.get("dannosSidenpol") and not a.get("bank"))


def _fecha_texto(a: dict, valor: str, hecho: dict) -> tuple[str, dict | None, str | None]:
    """→ (texto, dateParts, error)."""
    v = valor.strip()
    if not v and _de_hecho(a):
        f, h = ((hecho.get("fecha_fin"), hecho.get("hora_fin")) if _es_fin(a)
                else (hecho.get("fecha_inicio"), hecho.get("hora_inicio")))
        v = f"{f or ''} {h or ''}".strip()
    m = _FECHA.match(v)
    if not m:
        return "", None, ("Fecha y hora: pon `texto` como 'YYYY-MM-DD HH:MM'"
                          + (" (o rellena las fechas de `hecho`)." if _de_hecho(a) else "."))
    y, mo, d, hh, mi = m.groups()
    fecha, hora = f"{d}/{mo}/{y}", f"{hh}:{mi or '00'}"
    if _es_fin(a):
        txt = f"a las {hora} horas del día {fecha}"
    else:
        txt = f"el día {fecha} a las {hora} horas"
    return txt, {"date": fecha, "time": hora}, None


NUMERICOS = {"number", "car-kilometers"}
_FECHA = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):?(\d{2})?$")


def tarjeta_texto(t: dict) -> str:
    """Frase de la web para una tarjeta sin numeración (es.json GENERIC_MODAL.TARJETA_BANCARIA, visto en real)."""
    baja = ("ha procedido a su cancelación" if t.get("cancelada")
            else "no ha procedido a su cancelación hasta la fecha")
    return (f"TARJETA DE PAGO, de la marca {t.get('marca', '')}, emitida por la entidad {t.get('entidad', '')}, "
            f"de tipo {t.get('tipo_tarjeta', '')}, de la que no puede aportar la numeración. En relación con esta "
            f"tarjeta, la persona denunciante manifiesta que {baja}")


def movil_texto(m: dict) -> str:
    """Frase de la web para un móvil sin IMEI (es.json GENERIC_MODAL.TELEFONO_MOVIL.NO_NUMERATION)."""
    partes = [f"TELEFONO MÓVIL, de la marca {m.get('marca', '')}"]
    if m.get("modelo"):
        partes.append(f"modelo {m['modelo']}")
    if m.get("color_texto"):
        partes.append(f"color {m['color_texto']}")
    if m.get("valor") is not None:
        partes.append(f"con una valoración de {_miles(m['valor'])} euros")
    else:
        partes.append("cuyo valor económico no puede determinar en este momento")
    return ", ".join(partes)


def movil_respuesta(m: dict) -> str:
    """Lo que la web pone como respuesta a "Aporte los datos del teléfono"."""
    return f"de la marca {m.get('marca', '')}" + (f", modelo {m['modelo']}" if m.get("modelo") else "")


def resolve(tpl: dict, respuestas: list[dict], *, lang: str = "es", hecho: dict | None = None,
            dannos: list[dict] | None = None, cargos: list[dict] | None = None,
            modales: list[dict] | None = None) -> dict:
    """Valida las respuestas y devuelve {secciones: [...], errores: [...], avisos: [...]}."""
    sections = _sections(tpl, lang)
    errores: list[dict] = []
    avisos: list[dict] = []
    por_seccion: dict[int, dict[str, Any]] = {}
    actualizaciones: list[dict] = []
    tarjeta: dict[str, str] = {}
    now = int(time.time() * 1000)
    tarjetas = [m for m in modales or [] if m.get("tipo") == "tarjeta"]
    moviles = [m for m in modales or [] if m.get("tipo") == "movil"]
    moviles_usados = 0

    if not isinstance(respuestas, list):
        return {"secciones": [], "avisos": [], "actualizaciones": [], "errores": [{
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
        pedidas = r.get("respuesta")
        multi = isinstance(pedidas, list)
        ids = [str(x) for x in pedidas] if multi else [str(pedidas)]
        if multi and not ids:
            errores.append({"campo": campo, "mensaje": "La lista de respuestas está vacía (mínimo 1)."})
            continue
        pos = [next((i for i, a in enumerate(answers) if a.get("id") == x), None) for x in ids]
        if None in pos:
            malo = ids[pos.index(None)]
            errores.append({"campo": campo, "mensaje": f"Respuesta '{malo}' no es válida para '{qnode.get('id')}'.",
                            "validas": [{"id": a.get("id"), "texto": a.get("text") or a.get("list") or ""} for a in answers]})
            continue
        ai = pos[0]
        a = answers[ai]
        texto_libre = str(r.get("texto", "")).strip()
        date_parts = None
        exchange = None
        if multi and len(ids) > 1 and not qnode.get("multiSelect") and any(not answers[i].get("radio") for i in pos):
            errores.append({"campo": campo, "mensaje": "Solo las preguntas de opciones admiten varias respuestas."})
            continue
        ms = qnode.get("multiSelect") or {}
        if ms and len(ids) < int(ms.get("min") or 1):
            errores.append({"campo": campo, "mensaje": f"Elige al menos {ms.get('min')} opción(es)."})
        if multi and len(ids) > 1 or ms:
            text = ", ".join(answers[i].get("value") or answers[i].get("text") or "" for i in pos)
        elif _es_dia(a):
            m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", texto_libre)
            if not m:
                errores.append({"campo": f"{campo}.texto", "mensaje": "Fecha: pon `texto` como 'YYYY-MM-DD'."})
                text = ""
            else:
                text = f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
        elif a.get("dannosSidenpol"):
            dn = [d for d in dannos or [] if str((d or {}).get("objeto", "")).strip()]
            if not dn:
                errores.append({"campo": "dannos", "mensaje": "Esta pregunta usa la relación de daños: rellena `dannos` "
                                                              "del expediente (objeto, tipo_danno, valoracion_eur)."})
            text = dannos_html(dn)
            exchange = {"provider": "dannos-listado", "data": text, "dataPrimaryLang": text,
                        "dannosListado": {"records": _dannos_records(dn)}}
        elif (a.get("objectSidenpol") or {}).get("type") in ("bankCard", "phoneWithoutNumeration",
                                                               "phoneWithNumeration", "docExps"):
            tipo_m = a["objectSidenpol"]["type"]
            meta = {"sourceAnswerId": a.get("id"), "sourceQuestionId": qnode.get("id"), "sourceSectionId": sec.get("id"),
                    "sourceSectionIndex": si, "createdAt": now + n}
            text = ""
            if tipo_m == "bankCard":
                if not tarjetas:
                    errores.append({"campo": "objetos", "mensaje": "Esta respuesta abre el formulario de tarjetas: añade "
                                                                 "en `objetos` una con tipo 'tarjeta'."})
                else:
                    if len(tarjetas) > 1:
                        avisos.append({"campo": campo, "mensaje": "Varias tarjetas en una respuesta: forma no comprobada "
                                                                 "en real (se comprobó con una)."})
                    t0 = tarjetas[0]
                    text = ". ".join(tarjeta_texto(t) for t in tarjetas)
                    exchange = {"provider": "bankCardWithoutNumeration", "data": text, "dataPrimaryLang": text,
                                "hasDannoRecuperado": False, "idTempData": t0.get("idTempData", ""),
                                "_modalMetadata": meta | {"objectType": "bankCardWithoutNumeration"}}
            elif tipo_m == "phoneWithoutNumeration":
                if moviles_usados >= len(moviles):
                    errores.append({"campo": "objetos", "mensaje": "Esta respuesta abre el formulario de un móvil sin IMEI: "
                                                                 "añade en `objetos` uno con tipo 'movil' (uno por respuesta)."})
                else:
                    m = moviles[moviles_usados]
                    moviles_usados += 1
                    text = movil_respuesta(m)
                    data = movil_texto(m)
                    exchange = {"provider": "phoneWithoutNumeration", "data": data, "dataPrimaryLang": data,
                                "phone": {"marca": m.get("marca", ""), "modelo": m.get("modelo", ""),
                                          "color": m.get("color", ""), "valor": m.get("valor"),
                                          "valoracion": m.get("valor"), "valorationCheck": False},
                                "idTempData": m.get("idTempData", ""),
                                "_modalMetadata": meta | {"objectType": "phone"}}
                    if m.get("valor") is not None:
                        exchange["valorationEuros"] = m["valor"]
            else:
                errores.append({"campo": campo, "mensaje": ("Móvil con IMEI" if tipo_m == "phoneWithNumeration" else
                                                           "Documentos de identidad") + " aún no está comprobado en real: "
                                                           "contesta 'no' (o la opción sin IMEI) y añádelo en comisaría."})
        elif (a.get("objectSidenpol") or {}).get("type") == "ovdTableRecovered":
            recs = [m for m in modales or [] if m.get("tipo") == "recuperado"]
            if not recs:
                errores.append({"campo": "objetos", "mensaje": "Esta respuesta abre la tabla de objetos recuperados: añade "
                                                             "en `objetos` lo recuperado (categoría y marca)."})
                text = ""
            else:
                if len(recs) > 1:
                    errores.append({"campo": "objetos", "mensaje": "Varios objetos recuperados: aún no comprobado en real "
                                                                 "(se comprobó con uno)."})
                r0 = recs[0]
                text = r0.get("descripcion", "")
                prov = f"{r0.get('clave', '')}WithoutNumerationRecovered"
                meta = {"sourceAnswerId": a.get("id"), "sourceQuestionId": qnode.get("id"),
                        "sourceSectionId": sec.get("id"), "sourceSectionIndex": si, "createdAt": now + n}
                exchange = {"provider": prov, "data": text, "dataPrimaryLang": text, "hasDannoRecuperado": False,
                            "idTempData": r0.get("idTempData", ""), "_modalMetadata": meta | {"objectType": prov}}
        elif a.get("genericModal") == "datosAtestadoAnterior":
            errores.append({"campo": campo, "mensaje": "Datos del atestado anterior: aún no comprobado en real; contesta "
                                                       "que no los conoce y apórtalos en comisaría."})
            text = ""
        elif (a.get("objectSidenpol") or {}).get("type") == "ovdExteriorVehiculoTable":
            piezas = [m for m in modales or [] if m.get("tipo") == "pieza"]
            if not piezas:
                errores.append({"campo": "objetos", "mensaje": "Esta respuesta abre el formulario de piezas exteriores: "
                                                             "añade en `objetos` las piezas con tipo 'pieza'."})
            text = "<ul>" + "".join(f"<li>{m.get('descripcion', '')}</li>" for m in piezas) + "</ul>" if piezas else ""
        elif a.get("bank"):
            if not cargos:
                errores.append({"campo": "cargos", "mensaje": "Esta pregunta usa la lista de cargos: rellena `cargos` del "
                                                              "expediente (fecha, importe_eur, concepto, comercio)."})
            text = FRASE_CARGOS
        elif a.get("currencyValue"):
            text = _euros(texto_libre) if texto_libre else None
            if not text:
                errores.append({"campo": f"{campo}.texto", "mensaje": "Importe en euros: pon `texto` con el número (p. ej. '5000')."})
                text = ""
        elif a.get("genericModal"):
            if not texto_libre:
                errores.append({"campo": f"{campo}.texto",
                                "mensaje": f"'{qnode.get('questions', '')}' abre una lista para marcar en la web: pon en "
                                           "`texto` lo que se marcaría (p. ej. 'la propia persona denunciante')."})
            text = texto_libre
        elif _es_fecha(a):
            text, date_parts, e = _fecha_texto(a, texto_libre, hecho or {})
            if e:
                errores.append({"campo": f"{campo}.texto", "mensaje": e})
        elif a.get("redaction") is not None:
            if not texto_libre:
                errores.append({"campo": f"{campo}.texto", "mensaje": "Esta respuesta es de texto libre: falta `texto`."})
            text = (a.get("beforeText") or "") + texto_libre
        elif a.get("list"):
            if not texto_libre:
                errores.append({"campo": f"{campo}.texto", "mensaje": f"Elige una clave de `denuncias opciones {a['list']}`."})
            text = texto_libre
        elif _es_campo(a):
            if not texto_libre:
                errores.append({"campo": f"{campo}.texto",
                                "mensaje": f"'{qnode.get('questions', '')}' se contesta escribiendo: falta `texto`."})
            tipo_a = str(a.get("type") or "")
            if "0000" in tipo_a:  # máscara de tarjeta o IBAN
                texto_libre = re.sub(r"[\s-]", "", texto_libre).upper()
            text = int(texto_libre) if texto_libre.isdigit() and tipo_a in NUMERICOS else texto_libre
        else:
            text = a.get("value") or a.get("text") or ""
        for i in pos:
            ub = answers[i].get("updateBankCard") or {}
            if ub.get("property"):
                tarjeta[ub["property"]] = ub.get("value") or (text if isinstance(text, str) else str(text))
            for u in answers[i].get("updateDiligencia") or []:
                valor = u.get("value", "")
                if valor == "" and a.get("list"):
                    valor = texto_libre
                actualizaciones.append({"formulario": u.get("formName"), "campo": u.get("property"), "valor": valor})
        if (a.get("objectSidenpol") and not exchange
                and a["objectSidenpol"].get("type") != "ovdExteriorVehiculoTable") or a.get("calidadDenunciante") or a.get("filiation"):
            avisos.append({"campo": campo, "mensaje": "Esta respuesta abre un formulario de la web (objetos o "
                                                     "personas); sus datos salen del expediente."})
        st = por_seccion.setdefault(si, {"sectionId": sec.get("id"), "sectionIndex": si,
                                         "sectionTitle": sec.get("title", ""), "id_logico": sec.get("id_logico"),
                                         "answers": [], "hints": [], "review": [], "_picked": set()})
        ans = {
            "sectionIndex": si, "sectionId": sec.get("id"), "questionId": qnode.get("id"),
            "indexArray": path + [ai], "levelTree": level, "answerId": a.get("id"),
            "text": text, "textPrimaryLang": text, "isRadio": bool(a.get("radio")),
            "requirementsSet": [], "varsSet": [], "timestamp": now + n,
        }
        if multi:
            ans["multiOptions"] = [{"answerId": answers[i].get("id"),
                                    "text": answers[i].get("value") or answers[i].get("text") or "",
                                    "textPrimaryLang": answers[i].get("value") or answers[i].get("text") or "",
                                    "requirementsSet": []} for i in pos]
        if date_parts:
            ans["dateParts"] = date_parts
        if exchange:
            ans["exchangeData"] = exchange
        st["answers"].append(ans)
        st["hints"].append(a.get("hint", ""))
        st["review"].append({"question": qnode.get("questions", ""), "answer": a.get("text") or text,
                             "questionId": qnode.get("id")})
        st["_picked"].update(answers[i].get("id") for i in pos)
        for i in pos:
            for td in answers[i].get("textDump") or []:
                if td.get("varId") and td not in st.setdefault("textDump", []):
                    st["textDump"].append(td)

    # Preguntas hijas sin contestar de una respuesta elegida.
    for si, st in por_seccion.items():
        idx = _index(sections[si])
        answered = {x["questionId"] for x in st["answers"]}
        for x in st["answers"]:
            qnode = idx[x["questionId"]][0]
            elegidas = [m["answerId"] for m in x.get("multiOptions") or []] or [x["answerId"]]
            subs = [sub for a in qnode.get("answers") or [] if a.get("id") in elegidas for sub in a.get("questions") or []]
            for sub in subs:
                if sub.get("id") not in answered:
                    errores.append({"campo": "relato.respuestas_cuestionario",
                                    "mensaje": f"Falta contestar '{sub.get('id')}' ({sub.get('questions', '')}) "
                                               f"en '{st['id_logico']}'."})
        st["isFinished"] = True
        st["isPartiallyAnswered"] = False
        del st["_picked"]

    if cargos:
        found = _find_section(sections, "resumen-cargos")
        if found and found[0] not in por_seccion:
            si, sec = found
            q0 = (sec.get("questions") or [{}])[0]
            html_c = cargos_html(cargos)
            por_seccion[si] = {"sectionId": sec.get("id"), "sectionIndex": si, "sectionTitle": sec.get("title", ""),
                               "id_logico": sec.get("id_logico"), "isFinished": True, "isPartiallyAnswered": False,
                               "hints": [""], "review": [],
                               "answers": [{"sectionIndex": si, "sectionId": sec.get("id"), "questionId": q0.get("id", "a"),
                                            "indexArray": [0, 0], "levelTree": 0, "answerId": "a0", "text": html_c,
                                            "textPrimaryLang": html_c, "isRadio": False, "requirementsSet": [],
                                            "varsSet": [], "timestamp": now + len(respuestas)}]}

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
    return {"secciones": [por_seccion[k] for k in sorted(por_seccion)], "errores": errores, "avisos": avisos,
            "actualizaciones": actualizaciones, "tarjeta_bancaria": tarjeta}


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
