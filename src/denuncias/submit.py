"""Presentación de la denuncia por la vía de firma en comisaría.

Pasos (los mismos que hace la web, ver docs/reconocimiento-ovd.md §7 y §9):

1. `preparar`  (solo lectura) plantilla en vivo + listas → `diligencia` y respuestas del cuestionario.
2. `borrador`  generate-text por sección → POST /a7t/complaint-draft → espera los jobs → PDF del borrador.
               Crea un borrador en el servidor ligado a la sesión, pero NO registra la denuncia.
3. `cerrar`    POST /a7t/complaint-receipt con la comisaría elegida → resguardo PDF y número de atestado.
               Esto SÍ registra la denuncia (sube a SIDENPOL). No se puede anular online después.
4. `cancelar`  POST /a7t/cancel-complaint: anula un borrador que no se ha cerrado.

Estado: la recogida de datos, `cancel-complaint` y el borrador por la web están comprobados en real
con datos de prueba; las llamadas de borrador y cierre hechas por el CLI todavía NO se han validado
contra la web real. Por eso `borrador` y `cerrar` exigen `--experimental` además de `--confirmo`.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import BASE_URL, catalog, diligencia, relato
from .client import Client, unwrap
from .errors import ConfirmationRequired, NotCalibrated, NotFound, UpstreamError, UsageError, ValidationFailed
from .expediente import validate
from .questionnaire import options, template_id_for
from .session import config_dir

FIRMA = {
    "comisaria": "Sin certificado: la denuncia se registra online y debe ratificarse en persona en la comisaría "
                 "elegida en 72 horas; si no, la web la elimina.",
    "digital": "Firma con Cl@ve o DNIe al final del trámite (no soportada por el CLI).",
}
AVISO_EXPERIMENTAL = ("Envío por API aún no validado contra la web real. Úsalo solo con datos verdaderos, "
                      "con la persona delante, y revisa el PDF antes de cerrar.")
POLL_SEGUNDOS = 180


def resumen(exp: dict) -> dict[str, Any]:
    tipo = catalog.get(exp["tipo"])
    d = exp.get("denunciante", {})
    h = exp.get("hecho", {})
    lugar = h.get("lugar", {})
    lineas = [
        f"Tipo: {tipo.asunto}",
        "Denunciante: " + " ".join(str(d.get(k) or "").strip() for k in ("nombre", "apellido1", "apellido2") if str(d.get(k) or "").strip())
        + f" ({d.get('documento', '')})",
        f"Cuándo: {h.get('fecha_inicio', '')} {h.get('hora_inicio', '')}"
        + (f" – {h.get('fecha_fin', '')} {h.get('hora_fin', '')}" if h.get("fecha_fin") else ""),
        "Dónde: " + ", ".join(x for x in [lugar.get("tipo_via", ""), lugar.get("nombre_via", ""), lugar.get("numero", ""),
                                         lugar.get("municipio", ""), lugar.get("provincia", "")] if x),
    ]
    for i, o in enumerate(exp.get("objetos") or []):
        if any(o.values()):
            lineas.append(f"Objeto {i + 1}: {o.get('categoria', '')} {o.get('marca', '')} {o.get('modelo', '')} "
                          f"{o.get('descripcion', '')} · valor {o.get('valor_eur')} €".replace("  ", " "))
    if v := exp.get("vehiculo"):
        lineas.append(f"Vehículo: {v.get('marca', '')} {v.get('modelo', '')} {v.get('matricula', '')}".strip())
    for c in exp.get("cargos") or []:
        if c.get("importe_eur") is not None:
            lineas.append(f"Cargo: {c.get('fecha', '')} {c.get('importe_eur')} € {c.get('concepto', '')} {c.get('comercio', '')}".strip())
    lineas.append("Relato: " + (exp.get("relato") or {}).get("texto", ""))
    lineas.append("Firma: " + FIRMA.get(exp.get("firma", ""), "?"))
    return {"tipo": tipo.id, "texto": "\n".join(lineas), "adjuntos": exp.get("adjuntos", [])}


# --- estado del trámite en curso (borrador creado y aún no cerrado/cancelado) ---------------------

def tramite_path() -> Path:
    return config_dir() / "tramite.json"


def _save_tramite(data: dict) -> None:
    p = tramite_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, ensure_ascii=False)


def load_tramite(required: bool = True) -> dict | None:
    p = tramite_path()
    if not p.exists():
        if required:
            raise NotFound("No hay ningún borrador en curso.", hint="Primero `denuncias enviar exp.json --confirmo --experimental`.")
        return None
    return json.loads(p.read_text())


def _clear_tramite() -> None:
    tramite_path().unlink(missing_ok=True)


# --- utilidades -----------------------------------------------------------------------------------

def _lookup(c: Client):
    def f(lista: str, params: str | None) -> list[dict]:
        return options(c, lista, params)["opciones"]
    return f


def _find(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        if obj.get(key) not in (None, ""):
            return obj[key]
        for v in obj.values():
            if (r := _find(v, key)) not in (None, ""):
                return r
    elif isinstance(obj, list):
        for v in obj:
            if (r := _find(v, key)) not in (None, ""):
                return r
    return None


def _hash_headers(c: Client) -> dict:
    h = c.last_headers
    return {"x-hash-signature": h.get("x-hash-signature", ""), "x-hash-transaction": h.get("x-hash-transaction", "")}


def _poll(c: Client, poll_url: str, *, timeout: int = POLL_SEGUNDOS) -> dict:
    """Espera a que termine un job (`/job-status/{id}`). Prueba bajo /a7t y en la raíz de la API."""
    rutas = [f"/a7t{poll_url}", poll_url] if not poll_url.startswith("/a7t") else [poll_url]
    fin = time.time() + timeout
    ultimo: Any = None
    while time.time() < fin:
        for ruta in list(rutas):
            try:
                body = c.get(ruta, auth=True, raw=True)
            except NotFound:
                rutas.remove(ruta)
                continue
            ultimo = unwrap(body)
            estado = str(_find(ultimo, "status") or _find(ultimo, "state") or "").lower()
            if estado in ("completed", "done", "finished", "success", "ok"):
                return ultimo
            if estado in ("failed", "error"):
                raise UpstreamError("La Oficina Virtual informa de un fallo en el proceso.", details=ultimo)
            rutas = [ruta]
            break
        if not rutas:
            raise UpstreamError(f"No encuentro el estado del proceso ({poll_url}).")
        time.sleep(2)
    raise UpstreamError("El proceso de la Oficina Virtual no terminó a tiempo.", details={"ultimo": ultimo})


def _download_pdf(c: Client, token: str, dest: Path) -> dict:
    body = unwrap(c.get(f"/a7t/download-pdf/{token}", auth=True, raw=True))
    b64 = _find(body, "pdfData64")
    if not b64:
        raise UpstreamError("La descarga del PDF no trae contenido.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(base64.b64decode(b64))
    os.chmod(dest, 0o600)
    return {"pdf": str(dest), "reference": _find(body, "reference")}


# --- pasos ----------------------------------------------------------------------------------------

def preparar(c: Client, exp: dict) -> dict:
    """Solo lectura: plantilla en vivo + listas → lo que se enviaría (sin enviar nada)."""
    tipo = catalog.get(exp["tipo"])
    dil = diligencia.build(exp, _lookup(c))
    tid = template_id_for(c, tipo)
    tpl = unwrap(c.get(f"/a7t/templates/es/{tid}", auth=True, raw=True))
    resp = (exp.get("relato") or {}).get("respuestas_cuestionario") or []
    cargos = diligencia.cargos_web(exp.get("cargos") or []) if tipo.id == "estafa-bancaria" else []
    modales = diligencia.objetos_modales(dil)
    cuest = relato.resolve(tpl, resp, hecho=exp.get("hecho") or {},
                           dannos=exp.get("dannos") if isinstance(exp.get("dannos"), list) else None, cargos=cargos,
                           modales=modales)
    diligencia.aplicar(dil, cuest.get("actualizaciones") or [])
    if tipo.id == "estafa-bancaria":
        diligencia.aplicar_cargos(dil, cargos, cuest.get("tarjeta_bancaria") or {})
    return {"tipo": tipo.id, "template_id": tid, "diligencia": dil, "cuestionario": cuest,
            "cargos_bancarios": cargos, "listo": not cuest["errores"], "_tpl": tpl}


def _checks(exp: dict, confirmo: bool, experimental: bool) -> None:
    v = validate(exp, for_submit=True)
    if not v["valido"]:
        raise ValidationFailed("El expediente no es válido para presentarse.", details=v)
    if exp.get("firma") != "comisaria":
        raise NotCalibrated("El CLI solo presenta por la vía de firma en comisaría.",
                            hint="Pon `firma: comisaria` o firma con Cl@ve/DNIe en la web (`denuncias abrir`).")
    if not confirmo:
        raise ConfirmationRequired(
            "Presentar una denuncia es irreversible y una denuncia falsa es delito (art. 456-457 CP).",
            hint="Enseña `denuncias resumen` a la persona; solo con su sí explícito, repite con --confirmo.",
            details=resumen(exp),
        )
    if not experimental:
        raise NotCalibrated(
            "El envío por API todavía no se ha validado contra la web real.",
            hint=f"Presenta en {BASE_URL} con `denuncias abrir` usando el resumen, o, con la persona delante y "
                 "aceptando el riesgo, repite con --experimental.",
            details=resumen(exp),
        )


def borrador(c: Client, exp: dict, *, confirmo: bool, experimental: bool, salida: Path) -> dict:
    _checks(exp, confirmo, experimental)
    if load_tramite(required=False):
        raise UsageError("Ya hay un borrador en curso.", hint="Ciérralo (`denuncias cerrar`) o anúlalo (`denuncias cancelar`).")
    prep = preparar(c, exp)
    if not prep["listo"]:
        raise ValidationFailed("El cuestionario del relato no está completo.", details=prep["cuestionario"])
    tpl = prep.pop("_tpl")
    head: list[dict] = []
    foot: list[dict] = []
    secciones: list[tuple[str, str]] = []
    for s in prep["cuestionario"]["secciones"]:
        picked = list(s["answers"])
        # `textDump`: la web añade un resumen de un formulario (p. ej. el vehículo) compuesto por /a7t/compositor.
        for td in s.get("textDump") or []:
            valores = diligencia.formulario(prep["diligencia"], td.get("formName", ""))
            if td.get("source") == "diligenciaForm" and valores:
                comp = c.post(f"/a7t/compositor/es/{td['formName']}", valores, auth=True, raw=True)
                txt = (comp or {}).get("data") if isinstance(comp, dict) else None
                if isinstance(txt, str) and txt.strip():
                    picked.append({"id": td["varId"], "text": txt, "textPrimaryLang": txt})
        body = {"headerTemplate": relato.header(tpl), "activeSection": s["sectionIndex"],
                "idActiveSection": s["sectionId"], "answersPicked": picked, "globalVars": [],
                "externalData": {}, "language": "es"}
        g = c.post("/a7t/templates/generate-text", body, auth=True, raw=True)
        es = ((g or {}).get("generateTextsByLang") or {}).get("es") or {}
        head += es.get("headText") or []
        foot += es.get("finalText") or []
        secciones.append((s["sectionId"], es.get("dynamicText") or " ".join(a["text"] for a in s["answers"])))
    texto = relato.html(relato.legales(head), secciones, relato.legales(foot))
    dil = prep["diligencia"] | {"textoLibre": texto, "textoLibreTranslated": texto}
    lang = {"header": relato.legales(head), "footer": relato.legales(foot),
            "calidadDenuncianteCompound": {"complaintText": "", "rightsText": ""}}
    reference = secrets.token_hex(16)
    payload = {"primaryLang": lang, "secondaryLang": lang, "diligencia": dil, "reference": reference, "files": [],
               "complaintType": exp["tipo"], "cargosBancarios": prep.get("cargos_bancarios") or [], "rights": None, "rightsOptionsEnabled": False}
    r = unwrap(c.post("/a7t/complaint-draft", payload, auth=True, raw=True,
                      headers={"x-async-draft": "true", **_hash_headers(c)}))
    jobs = (r or {}).get("jobs") or {}
    resultados = {k: _poll(c, v["pollUrl"]) for k, v in jobs.items() if isinstance(v, dict) and v.get("pollUrl")}
    for k in ("numAtestado", "numDiligencia", "plantilla"):
        if val := _find(resultados, k):
            dil[k] = val
    pdf = {}
    if token := _find(resultados, "pdfToken"):
        pdf = _download_pdf(c, token, salida)
    _save_tramite({"tipo": exp["tipo"], "reference": reference, "payload": payload, "diligencia": dil,
                   "jobs": resultados, "email": (exp.get("denunciante") or {}).get("email", ""),
                   "creado": int(time.time())})
    return {"estado": "borrador", "no_validado_en_real": True, "aviso": AVISO_EXPERIMENTAL,
            "borrador_pdf": pdf.get("pdf"), "verificaciones": resultados.get("verifications"),
            "siguiente": "Enseña el PDF a la persona. Si lo aprueba: `denuncias comisarias <provincia>` y "
                         "`denuncias cerrar --comisaria <codigo> --confirmo --experimental`. Si no: `denuncias cancelar`."}


def cerrar(c: Client, *, comisaria: str, confirmo: bool, experimental: bool, salida: Path) -> dict:
    t = load_tramite()
    if not comisaria:
        raise UsageError("Falta la comisaría donde se ratificará.", hint="`denuncias comisarias <provincia>`.")
    if not confirmo:
        raise ConfirmationRequired("Cerrar registra la denuncia en el sistema policial y no se puede anular online.",
                                   hint="Solo con el sí explícito de la persona tras ver el borrador, repite con --confirmo.")
    if not experimental:
        raise NotCalibrated("El cierre por API todavía no se ha validado contra la web real.",
                            hint="Repite con --experimental solo si la persona acepta el riesgo; si no, `denuncias cancelar`.")
    dil = t["diligencia"] | {"plantilla": comisaria.strip()}
    p = t["payload"]
    body = {"primaryLang": p["primaryLang"], "secondaryLang": p["secondaryLang"], "reference": t["reference"],
            "diligencia": dil, "files": [], "rights": p.get("rights"), "rightsOptionsEnabled": p.get("rightsOptionsEnabled"),
            "email": t.get("email", ""), "complaintType": "receipt"}
    r = unwrap(c.post("/a7t/complaint-receipt", body, auth=True, raw=True,
                      headers={"x-async-receipt": "true", **_hash_headers(c)}))
    job = (r or {}).get("jobId") or _find(r, "jobId")
    res = _poll(c, f"/job-status/{job}", timeout=300) if job else r
    out: dict[str, Any] = {"estado": "registrada", "no_validado_en_real": True, "comisaria": comisaria}
    if token := _find(res, "pdfToken"):
        out |= _download_pdf(c, token, salida)
    out["numero_atestado"] = _find(res, "reference") or out.get("reference")
    out["siguiente"] = ("Ratifica y firma en persona en la comisaría elegida en 72 horas, con el resguardo y tu "
                        "documento de identidad; si no, la web elimina la denuncia.")
    _clear_tramite()
    return out


def cancelar(c: Client) -> dict:
    t = load_tramite()
    d = t.get("diligencia") or {}
    body = {"diligencia": {"plantilla": d.get("plantilla", ""), "numAtestado": d.get("numAtestado", ""),
                           "numDiligencia": d.get("numDiligencia", "")}}
    r = c.post("/a7t/cancel-complaint", body, auth=True, raw=True)
    _clear_tramite()
    return {"cancelado": True, "respuesta": r}


def comisarias(c: Client, provincia: str) -> dict:
    cod = diligencia.Codigos(_lookup(c))
    prov = cod.codigo("provincia", "provincias", provincia)
    if cod.errores:
        raise ValidationFailed("Provincia no reconocida.", details={"errores": cod.errores})
    body = c.get("/a7t/options", params={"listName": "comisaria-por-provincia", "params": prov}, auth=True, raw=True)
    data = _find(body, "primaryLang") or (body.get("data") if isinstance(body, dict) else body) or []
    return {"provincia": prov, "comisarias": data}
