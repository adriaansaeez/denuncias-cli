"""Expediente: el JSON que el agente rellena con lo que cuenta la persona, y su validación local.

Flujo: `denuncias plantilla <tipo> > exp.json` → el agente rellena → `denuncias validar exp.json`.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from . import catalog
from .errors import UsageError

DIRECCION = {"pais": "ES", "provincia": "", "municipio": "", "tipo_via": "", "nombre_via": "", "numero": "",
             "escalera_piso": "", "resto_direccion": ""}

DENUNCIANTE = {
    "documento_tipo": "D", "documento": "", "nombre": "", "apellido1": "", "apellido2": "", "sexo": "",
    "fecha_nacimiento": "", "nacionalidad": "ES", "pais_nacimiento": "ES", "provincia_nacimiento": "",
    "municipio_nacimiento": "", "nombre_padres": "", "domicilio": dict(DIRECCION), "email": "", "telefono": "",
}

HECHO = {
    "fecha_inicio": "", "hora_inicio": "", "fecha_fin": "", "hora_fin": "", "lugar": dict(DIRECCION),
    "naturaleza_lugar": "", "localizacion": "", "lugar_percatado": "",
}
# Solo robo con fuerza: banderas que la web pide en el cuestionario (ver diligencia.INDICADORES).
INDICADORES = {"inspeccion_ocular": True, "camaras_vigilancia": False, "testigos": False,
               "testigos_aportan_datos": False}

OBJETO = {"tipo": "", "categoria": "", "cantidad": 1, "descripcion": "", "marca": "", "modelo": "", "numero_serie": "", "imei": "",
          "documento_numero": "", "color": "", "material": "", "peso": "", "inscripcion": "", "valor_eur": None, "asegurado": None,
          "aseguradora": "", "entidad": "", "tipo_tarjeta": "", "cancelada": None}
# `tipo` de objeto: "" u "otro" (lista `otros-objetos`), "joya", "tarjeta" (tarjeta de pago: entidad, tipo_tarjeta,
# marca, cancelada) o "movil" (teléfono móvil: marca, modelo, color, valor_eur). Con número de tarjeta o IMEI la web
# usa otro formulario que aún no está comprobado. "pieza" = pieza exterior del vehículo (hurto en exterior):
# `categoria` antena, retrovisor, tapacubos, llantas, baca, alerón, catalizador, escape o emblema de marca.
TIPOS_OBJETO = {"", "otro", "otros", "joya", "joyas", "tarjeta", "movil", "móvil", "telefono", "teléfono", "pieza",
                "pieza_exterior"}

VEHICULO = {"tipo": "", "matricula": "", "pais": "ES", "marca": "", "modelo": "", "color": "", "num_bastidor": "",
            "combustible": "", "aseguradora": "", "modalidad_seguro": "", "llaves_sustraidas": None,
            "documentos_sustraidos": None, "placas_sustraidas": None, "caracteristicas": "", "observaciones": "",
            # Solo bicicleta/VMP: `tipo` = patinete (bicicleta, scooter, monociclo, segway, hoverboard aún sin comprobar).
            "num_serie_bateria": "", "potencia_w": None}

# Un registro por daño, como la lista de la web ("Relación de daños apreciados").
DANNO = {"objeto": "", "tipo_danno": "", "ubicacion": "", "valoracion_eur": None}
# Un cargo no autorizado, como el formulario "Cargos bancarios" de la web. La entidad, si es tarjeta o
# cuenta y su número se contestan en el cuestionario (sección datos-bancarios-estafa).
CARGO = {"fecha": "", "importe_eur": None, "concepto": "", "comercio": "", "localidad": "", "pais": "ESPAÑA",
         "cobrado": True}
AUTOR = {"descripcion": "", "conocido": False, "nombre": ""}

BLOQUES = {
    "objetos": [OBJETO], "vehiculo": VEHICULO, "dannos": [DANNO], "cargos": [CARGO], "autores": [AUTOR],
    "menor": {"nombre": "", "apellido1": "", "apellido2": "", "documento": "", "fecha_nacimiento": ""},
    "viaje": {"fecha_salida": "", "fecha_regreso": "", "paises": [], "lugar": ""},
    "acompanantes": [{"nombre": "", "apellido1": "", "documento": ""}],
}

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME = re.compile(r"^\d{2}:\d{2}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def tipo_objeto(o: dict) -> str:
    """Normaliza `tipo`: "joya", "tarjeta", "movil" u "otro"."""
    t = str((o or {}).get("tipo", "")).strip().lower()
    if t in ("joya", "joyas"):
        return "joya"
    if t == "tarjeta":
        return "tarjeta"
    if t in ("movil", "móvil", "telefono", "teléfono"):
        return "movil"
    if t in ("pieza", "pieza_exterior"):
        return "pieza"
    return "otro"


def objeto_vacio(o: dict) -> bool:
    """Un objeto de la plantilla sin tocar (`cantidad` y `tipo` no cuentan)."""
    return not any(str(v).strip() for k, v in (o or {}).items()
                   if v is not None and k not in ("cantidad", "tipo", "cancelada"))


# Tipos donde los objetos son opcionales (p. ej. solo si había algo dentro del vehículo).
OBJETOS_OPCIONALES = {"robo-de-vehiculo", "vehiculo-apropiacion-indebida",
                      "robo-vehiculo-interior", "vehiculo-robo-movilidad-personal"}



def skeleton(tipo: catalog.Tipo) -> dict:
    exp: dict[str, Any] = {
        "tipo": tipo.id,
        "denunciante": json.loads(json.dumps(DENUNCIANTE)),
        "hecho": json.loads(json.dumps(HECHO)),
    }
    if tipo.id.startswith("robo-con-fuerza"):
        exp["hecho"]["indicadores"] = dict(INDICADORES)
    for b in tipo.bloques:
        exp[b] = json.loads(json.dumps(BLOQUES[b]))
    exp["relato"] = {"texto": "", "respuestas_cuestionario": []}
    exp["adjuntos"] = []
    exp["firma"] = "comisaria"
    exp["declaraciones"] = {
        "hechos_veraces": False,
        "sin_violencia_ni_intimidacion": False,
        "denunciante_mayor_de_edad": False,
        "revisado_por_la_persona": False,
    }
    return exp


def load(path: str) -> dict:
    p = Path(path)
    if path == "-":
        import sys
        return json.load(sys.stdin)
    if not p.exists():
        raise UsageError(f"No existe el fichero {path}")
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise UsageError(f"{path} no es JSON válido: {e}") from e


def _valid_dni(doc: str) -> bool:
    doc = doc.upper().replace("-", "").replace(" ", "")
    if re.fullmatch(r"\d{8}[A-Z]", doc):
        return DNI_LETTERS[int(doc[:8]) % 23] == doc[8]
    if re.fullmatch(r"[XYZ]\d{7}[A-Z]", doc):
        n = "XYZ".index(doc[0])
        return DNI_LETTERS[int(str(n) + doc[1:8]) % 23] == doc[8]
    return False


def _age(born: dt.date, today: dt.date) -> int:
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def check_denunciante(d: dict, *, prefix: str = "denunciante", today: dt.date | None = None) -> tuple[list, list]:
    """Valida los datos del denunciante (los usa `validar` y `perfil guardar`)."""
    today = today or dt.date.today()
    errores: list[dict] = []
    avisos: list[dict] = []

    def err(campo: str, msg: str) -> None:
        errores.append({"campo": f"{prefix}.{campo}", "mensaje": msg})

    def warn(campo: str, msg: str) -> None:
        avisos.append({"campo": f"{prefix}.{campo}", "mensaje": msg})

    for f in ("documento", "nombre", "apellido1", "sexo", "fecha_nacimiento", "email", "telefono"):
        if not str(d.get(f, "")).strip():
            err(f, "Obligatorio.")
    if d.get("sexo") and d["sexo"] not in ("m", "f"):
        err("sexo", "Usa 'm' o 'f' (lista `sexos` de la web).")
    if d.get("documento_tipo") in ("D", "R") and d.get("documento") and not _valid_dni(str(d["documento"])):
        err("documento", "DNI/NIE con letra de control incorrecta.")
    if d.get("email") and not EMAIL.match(str(d["email"])):
        err("email", "Email no válido.")
    fn = str(d.get("fecha_nacimiento", ""))
    if fn:
        if not DATE.match(fn):
            err("fecha_nacimiento", "Formato YYYY-MM-DD.")
        elif _age(dt.date.fromisoformat(fn), today) < catalog.LIMITES["edad_minima"]:
            err("fecha_nacimiento", "Solo pueden denunciar por esta vía mayores de edad.")
    dom = d.get("domicilio") or {}
    for f in ("provincia", "municipio", "nombre_via"):
        if not str(dom.get(f, "")).strip():
            warn(f"domicilio.{f}", "Recomendado: la web lo pedirá.")
    return errores, avisos


def validate(exp: dict, *, for_submit: bool = False, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    errores: list[dict] = []
    avisos: list[dict] = []

    def err(campo: str, msg: str) -> None:
        errores.append({"campo": campo, "mensaje": msg})

    def warn(campo: str, msg: str) -> None:
        avisos.append({"campo": campo, "mensaje": msg})

    try:
        tipo = catalog.get(str(exp.get("tipo", "")))
    except Exception:
        err("tipo", "Tipo de denuncia ausente o desconocido.")
        return {"valido": False, "errores": errores, "avisos": avisos}
    if tipo.planificado:
        err("tipo", "Este tipo aún no está habilitado en la Oficina Virtual.")

    e2, a2 = check_denunciante(exp.get("denunciante") or {}, today=today)
    errores += e2
    avisos += a2

    h = exp.get("hecho") or {}
    fi = str(h.get("fecha_inicio", ""))
    if tipo.id == "estafa-bancaria" and not fi:
        pass  # la web toma las fechas de los cargos (el primero y el último)
    elif not fi:
        err("hecho.fecha_inicio", "Obligatorio (si no se sabe, la fecha más aproximada).")
    elif not DATE.match(fi):
        err("hecho.fecha_inicio", "Formato YYYY-MM-DD.")
    elif dt.date.fromisoformat(fi) > today:
        err("hecho.fecha_inicio", "No puede ser futura.")
    for f in ("hora_inicio", "hora_fin"):
        if h.get(f) and not TIME.match(str(h[f])):
            err(f"hecho.{f}", "Formato HH:MM.")
    if h.get("fecha_fin") and DATE.match(str(h["fecha_fin"])) and fi and DATE.match(fi) and h["fecha_fin"] < fi:
        err("hecho.fecha_fin", "Anterior a la fecha de inicio.")
    lugar = h.get("lugar") or {}
    # Cargos por internet: la web pone como lugar el domicilio del denunciante.
    if tipo.id != "estafa-bancaria" or h.get("cargos_presenciales"):
        for f in ("provincia", "municipio"):
            if not str(lugar.get(f, "")).strip():
                err(f"hecho.lugar.{f}", "Obligatorio.")

    if "objetos" in tipo.bloques:
        objs = [o for o in exp.get("objetos") or [] if not objeto_vacio(o)]
        if not objs and tipo.id == "recuperacion-vehiculo":
            err("objetos", "La web exige al menos un objeto recuperado además del vehículo (si no, no deja seguir).")
        elif not objs and tipo.id not in OBJETOS_OPCIONALES:
            err("objetos", "Indica al menos un objeto o documento.")
        for i, o in enumerate(objs):
            t = tipo_objeto(o)
            if str(o.get("tipo", "")).strip().lower() not in TIPOS_OBJETO:
                err(f"objetos[{i}].tipo", "Usa '', 'joya', 'tarjeta' o 'movil'.")
            elif t == "tarjeta":
                for f in ("entidad", "tipo_tarjeta", "marca"):
                    if not str(o.get(f, "")).strip():
                        err(f"objetos[{i}].{f}", "Obligatorio en una tarjeta de pago.")
                if o.get("cancelada") is None:
                    err(f"objetos[{i}].cancelada", "Obligatorio: true si ya la ha cancelado, false si no.")
                if str(o.get("numero_serie", "")).strip():
                    err(f"objetos[{i}].numero_serie", "Tarjeta con número: aún no comprobado en real; déjalo vacío.")
            elif t == "movil":
                if not str(o.get("marca", "")).strip():
                    err(f"objetos[{i}].marca", "Obligatorio en un móvil.")
                if str(o.get("imei", "")).strip():
                    err(f"objetos[{i}].imei", "Móvil con IMEI: aún no comprobado en real; déjalo vacío.")
            elif not str(o.get("descripcion", "")).strip() and not str(o.get("categoria", "")).strip():
                err(f"objetos[{i}]", "Falta categoría o descripción.")
            if t != "tarjeta" and o.get("valor_eur") is None and tipo.id != "recuperacion-vehiculo":
                warn(f"objetos[{i}].valor_eur", "La web pide el valor (o una estimación).")
    if "vehiculo" in tipo.bloques:
        v = exp.get("vehiculo") or {}
        need = ("marca", "modelo") if tipo.id == "vehiculo-robo-movilidad-personal" else ("matricula", "marca", "modelo")
        for f in need:
            if not str(v.get(f, "")).strip():
                err(f"vehiculo.{f}", "Obligatorio.")
        if tipo.id == "vehiculo-robo-movilidad-personal":
            if not str(v.get("tipo", "")).strip():
                err("vehiculo.tipo", "Obligatorio: patinete (bicicleta, scooter, monociclo, segway y hoverboard aún sin comprobar).")
            if not str(v.get("num_bastidor", "")).strip() and not str(v.get("num_serie_bateria", "")).strip():
                err("vehiculo.num_bastidor", "La web pide el número de serie/bastidor o el de la batería (al menos uno).")
    if "dannos" in tipo.bloques:
        dn = exp.get("dannos")
        if not isinstance(dn, list):
            err("dannos", "Debe ser una lista de {objeto, tipo_danno, ubicacion, valoracion_eur}.")
            dn = []
        dn = [d for d in dn if any(str(v).strip() for v in (d or {}).values() if v is not None)]
        if not dn:
            err("dannos", "Indica al menos un daño (objeto afectado y tipo de daño).")
        for i, d in enumerate(dn):
            for f in ("objeto", "tipo_danno"):
                if not str(d.get(f, "")).strip():
                    err(f"dannos[{i}].{f}", "Obligatorio.")
            if d.get("valoracion_eur") is None:
                warn(f"dannos[{i}].valoracion_eur", "Sin valoración la web dice que no puede determinarla ahora.")
    if "cargos" in tipo.bloques:
        cs = [c for c in exp.get("cargos") or [] if c.get("importe_eur") is not None or str(c.get("fecha", "")).strip()]
        if not cs:
            err("cargos", "Indica al menos un cargo no autorizado con su importe.")
        for i, c in enumerate(cs):
            if c.get("importe_eur") is None:
                err(f"cargos[{i}].importe_eur", "Obligatorio (en euros).")
            if not DATE.match(str(c.get("fecha", ""))):
                err(f"cargos[{i}].fecha", "Formato YYYY-MM-DD.")
            if not str(c.get("concepto", "")).strip():
                err(f"cargos[{i}].concepto", "Obligatorio: concepto de la operación como sale en el banco.")

    relato = (exp.get("relato") or {}).get("texto", "")
    if len(str(relato).strip()) < 30:
        err("relato.texto", "Relato demasiado corto: describe qué pasó, cómo y cuándo se dio cuenta.")

    adj = exp.get("adjuntos") or []
    if len(adj) > catalog.LIMITES["adjuntos_max"]:
        err("adjuntos", f"Máximo {catalog.LIMITES['adjuntos_max']} ficheros.")
    total = 0
    for i, a in enumerate(adj):
        p = Path(str(a))
        if p.suffix.lower().lstrip(".") not in catalog.LIMITES["adjuntos_formatos"]:
            err(f"adjuntos[{i}]", "Solo PDF, PNG o JPG.")
        if not p.exists():
            err(f"adjuntos[{i}]", f"No existe {p}.")
        else:
            total += p.stat().st_size
    if total > catalog.LIMITES["adjuntos_total_bytes"]:
        warn("adjuntos", "Más de 6 MB en total: la web reduce las imágenes, pero los PDF pueden no caber.")

    if exp.get("firma") not in ("comisaria", "digital"):
        err("firma", "Usa 'comisaria' (ratificar en persona) o 'digital' (Cl@ve/DNIe).")

    if for_submit:
        decl = exp.get("declaraciones") or {}
        for k in ("hechos_veraces", "sin_violencia_ni_intimidacion", "denunciante_mayor_de_edad",
                  "revisado_por_la_persona"):
            if decl.get(k) is not True:
                err(f"declaraciones.{k}", "La persona denunciante debe confirmarlo expresamente.")

    return {"valido": not errores, "tipo": tipo.id, "errores": errores, "avisos": avisos}
