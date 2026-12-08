"""Presentación de la denuncia.

Estado (v0.1): el CLI prepara y valida el expediente, y genera el resumen que la persona revisa.
El envío automático por API (`/a7t/compositor`, `/a7t/complaint-draft`, `/a7t/complaint-receipt`)
está pendiente de calibrar con una captura real: no se envían a la Policía cargas adivinadas.
"""

from __future__ import annotations

from typing import Any

from . import BASE_URL, catalog
from .errors import ConfirmationRequired, NotCalibrated, ValidationFailed
from .expediente import validate

FIRMA = {
    "comisaria": "Sin certificado: la denuncia se registra online y debe ratificarse en persona en una oficina de denuncias de la Policía Nacional.",
    "digital": "Firma con Cl@ve o DNIe al final del trámite.",
}


def resumen(exp: dict) -> dict[str, Any]:
    tipo = catalog.get(exp["tipo"])
    d = exp.get("denunciante", {})
    h = exp.get("hecho", {})
    lugar = h.get("lugar", {})
    lineas = [
        f"Tipo: {tipo.asunto}",
        f"Denunciante: {d.get('nombre', '')} {d.get('apellido1', '')} {d.get('apellido2', '')} ({d.get('documento', '')})".strip(),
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
            lineas.append(f"Cargo: {c.get('fecha', '')} {c.get('importe_eur')} € {c.get('concepto_o_comercio', '')}")
    lineas.append("Relato: " + (exp.get("relato") or {}).get("texto", ""))
    lineas.append("Firma: " + FIRMA.get(exp.get("firma", ""), "?"))
    return {"tipo": tipo.id, "texto": "\n".join(lineas), "adjuntos": exp.get("adjuntos", [])}


def enviar(exp: dict, *, confirmo: bool) -> dict:
    v = validate(exp, for_submit=True)
    if not v["valido"]:
        raise ValidationFailed("El expediente no es válido para presentarse.", details=v)
    if not confirmo:
        raise ConfirmationRequired(
            "Presentar una denuncia es irreversible y una denuncia falsa es delito (art. 456-457 CP).",
            hint="Enseña `denuncias resumen` a la persona; solo con su sí explícito, repite con --confirmo.",
            details=resumen(exp),
        )
    raise NotCalibrated(
        "El envío automático aún no está calibrado contra la web real (v0.1).",
        hint=f"Presenta la denuncia en {BASE_URL} con `denuncias abrir` usando el resumen, o ayuda a calibrar el envío (ver README).",
        details=resumen(exp),
    )
