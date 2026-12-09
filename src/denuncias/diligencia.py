"""Traduce el expediente del CLI al objeto `diligencia` que construye la web en el navegador.

La estructura y los formatos salen de una sesión real recorrida con datos de prueba (ver
docs/reconocimiento-ovd.md, secciones 8 y 9). Los códigos (países, provincias, municipios, vías,
tipo de lugar, objetos) se resuelven en vivo con las listas `/a7t/options` de la web.

Estado: la forma está comprobada para dos familias:
- `comparecenciaEspecificaExtravioOSubstraccion` (extravío, hurto, recuperación de efectos).
- `comparecenciaEspecificaSubstraccion` (robo con fuerza): igual, más `autores` y unas banderas
  en la raíz de la diligencia (`hasInspOcular`, `hasSurveillanceCameras`, testigos, autor).
Objetos comprobados: `otros` (lista `otros-objetos`) y `joyas` (listas `joyas` y `materiales`).
Para los demás tipos el CLI no adivina: lanza NotCalibrated.
"""

from __future__ import annotations

import datetime as dt
import re
import secrets
import unicodedata
from typing import Any, Callable

from . import catalog
from .expediente import objeto_vacio, tipo_objeto
from .errors import NotCalibrated, ValidationFailed

# Tipo (id_logic) → atributo específico de la diligencia (tabla `ye` del bundle de la web).
ESPECIFICA = {
    "extravio": "comparecenciaEspecificaExtravioOSubstraccion",
    "recuperacion-efectos": "comparecenciaEspecificaExtravioOSubstraccion",
    "hurto": "comparecenciaEspecificaExtravioOSubstraccion",
    "robo-con-fuerza-domicilio": "comparecenciaEspecificaSubstraccion",
    "robo-con-fuerza-domicilio-habitado": "comparecenciaEspecificaSubstraccion",
    "robo-con-fuerza-garaje": "comparecenciaEspecificaSubstraccion",
    "robo-con-fuerza-establecimiento": "comparecenciaEspecificaSubstraccion",
    "robo-con-fuerza-hotel": "comparecenciaEspecificaSubstraccion",
    "robo-con-fuerza-hotel-habitado": "comparecenciaEspecificaSubstraccion",
    "dannos-inmueble": "comparecenciaEspecificaDannos",
    "dannos-vehiculo": "comparecenciaEspecificaDannos",
    "recuperacion-vehiculo": "comparecenciaEspecificaVehiculo",
    "robo-de-vehiculo": "comparecenciaEspecificaVehiculo",
    "robo-vehiculo-interior": "comparecenciaEspecificaVehiculo",
    "vehiculo-robo-movilidad-personal": "comparecenciaEspecificaVehiculo",
    "robo-vehiculo-exterior": "comparecenciaEspecificaVehiculo",
    "vehiculo-apropiacion-indebida": "comparecenciaEspecificaVehiculo",
    "estafa-bancaria": "comparecenciaEspecificaFraudeInformatico",
    "permiso-menores": "autorizacionMenor",
}
# `asunto` que pone la web cuando no coincide con el nombre del catálogo (visto en real).
ASUNTO = {"robo-con-fuerza-domicilio": "Robo con fuerza en domicilio",
          "robo-de-vehiculo": "Robo/Hurto de uso de vehículo",
          "dannos-inmueble": "Daños en inmuebles",
          "estafa-bancaria": "Cargos bancarios no autorizados",
          "dannos-vehiculo": "Daños intencionados en vehículo",
          "robo-vehiculo-interior": "Robo en interior de vehículo",
          "robo-vehiculo-exterior": "Hurto en exterior de vehículo",
          "vehiculo-robo-movilidad-personal": "Robo/Hurto de uso de vehículo",
          "recuperacion-vehiculo": "Recuperación de vehículo"}
# Familias cuya forma se ha comprobado en real.
CALIBRADAS = {"comparecenciaEspecificaExtravioOSubstraccion", "comparecenciaEspecificaSubstraccion",
              "comparecenciaEspecificaVehiculo", "comparecenciaEspecificaDannos",
              "comparecenciaEspecificaFraudeInformatico"}
# Familias donde solo algunos tipos están comprobados (los demás de la familia pueden cambiar).
SOLO_TIPOS = {"comparecenciaEspecificaVehiculo": {"robo-de-vehiculo", "robo-vehiculo-interior", "robo-vehiculo-exterior",
                                                     "vehiculo-robo-movilidad-personal", "recuperacion-vehiculo"},
              "comparecenciaEspecificaDannos": {"dannos-inmueble", "dannos-vehiculo"}}
# Combustible: la web guarda un código (0 gasolina, 1 gasóleo, 2 otros) y el detalle.
COMBUSTIBLES = {"gasolina": "0", "gasoil": "1", "gasoleo": "1", "diesel": "1", "hibrido": "2",
                "hibridoenchufable": "2", "electrico": "2", "gnc": "2", "gnl": "2", "glp": "2", "hidrogeno": "2"}
# Banderas que la web pone en la raíz de la diligencia en robo con fuerza (vistas en real).
INDICADORES = {
    "inspeccion_ocular": ("hasInspOcular", True),
    "camaras_vigilancia": ("hasSurveillanceCameras", False),
    "testigos": ("hasWitnessData", False),
    "testigos_aportan_datos": ("witnessProvidesInfo", False),
}

ESPANA = "109"
# VMP (visto en real 2026-12-09 con un patinete): `tipo` de la lista `vehiculos-movilidad-personal`
# (09V100 bicicleta, 09V110 el resto) y `tipoVmpDetalle` con el tipo elegido. Solo el patinete está comprobado;
# la bicicleta pide más campos (tipo, modalidad, eléctrica...) que aún no se han visto en real.
VMP_TIPO = {"patinete": "09V110"}
VMP_SIN_COMPROBAR = {"bicicleta", "scooter", "monociclo", "segway", "hoverboard"}
VMP_CAMPOS_VACIOS = ("numSerieBateria", "tipoBicicleta", "modalidadBicicleta", "esElectrico", "tallaCuadro",
                     "tamanoNeumatico", "transmision", "tipoFrenos", "tipoManillar", "tipoPedales", "tipoSillin",
                     "sistemaElectrico", "ubicacionMotor", "potenciaMotor", "capacidadBateria", "capacidadBateriaUnidad")
# Códigos de objeto que pone la web en `otros` para tarjeta de pago y teléfono móvil (vistos en real).
CODIGO_TARJETA = "1016"
CODIGO_MOVIL = "1330"
# Piezas exteriores del vehículo (formulario `ovdExteriorVehiculoTable`): todas con el código 1999.
CODIGO_PIEZA_EXTERIOR = "1999"
PIEZAS_EXTERIORES = ["antena", "retrovisor", "tapacubos", "llantas", "baca", "alerón", "catalizador", "escape",
                     "emblema de marca"]
# La web añade este sufijo fijo a la hora (copiado tal cual de la web, aunque no sea la zona real).
SUFIJO_HORA = ":00.000+02:00"
CALIDAD_TITULAR = {"sujetoPasivo": "1", "enCalidadDe": "2"}

Lookup = Callable[[str, str | None], list[dict]]  # (lista, params) → [{"clave", "valor"}]


def _norm(s: Any) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace(".", " ").split())


class Codigos:
    """Resuelve nombres legibles a los códigos de las listas de la web (con caché por lista)."""

    def __init__(self, lookup: Lookup):
        self._lookup = lookup
        self._cache: dict[tuple[str, str | None], list[dict]] = {}
        self.errores: list[dict] = []

    def opciones(self, lista: str, params: str | None = None) -> list[dict]:
        k = (lista, params)
        if k not in self._cache:
            self._cache[k] = self._lookup(lista, params)
        return self._cache[k]

    def codigo(self, campo: str, lista: str, valor: Any, params: str | None = None, *,
               obligatorio: bool = True) -> str:
        v = str(valor or "").strip()
        if not v:
            if obligatorio:
                self.errores.append({"campo": campo, "mensaje": "Obligatorio."})
            return ""
        ops = self.opciones(lista, params)
        for o in ops:
            if str(o.get("clave")) == v:
                return v
        n = _norm(v)
        hits = [o for o in ops if _norm(o.get("valor")) == n]
        if not hits:
            hits = [o for o in ops if n and n in _norm(o.get("valor"))]
        if len(hits) == 1:
            return str(hits[0]["clave"])
        self.errores.append({
            "campo": campo,
            "mensaje": f"No encuentro '{v}' en la lista `{lista}`" + (" (ambiguo)" if hits else "") + ".",
            "sugerencia": f"denuncias opciones {lista}" + (f" --params {params}" if params else ""),
            "candidatos": [{"clave": o["clave"], "valor": o["valor"]} for o in (hits or [])[:8]],
        })
        return ""

    def literal(self, lista: str, clave: str, params: str | None = None) -> str:
        for o in self.opciones(lista, params):
            if str(o.get("clave")) == str(clave):
                return str(o.get("valor") or "")
        return ""

    def pais(self, campo: str, valor: Any) -> str:
        v = str(valor or "").strip()
        if v.upper() in ("ES", "ESP", "ESPAÑA", "ESPANA", ESPANA):
            return ESPANA
        return self.codigo(campo, "paises", v)


def _ddmmyyyy(iso: str) -> str:
    try:
        return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")
    except ValueError:
        return iso


def _fecha_hora(fecha: str, hora: str) -> str:
    if not fecha:
        return ""
    return f"{fecha}T{hora or '00:00'}{SUFIJO_HORA}"


def denunciante(d: dict, cod: Codigos) -> dict:
    dom = d.get("domicilio") or {}
    pais_dom = cod.pais("denunciante.domicilio.pais", dom.get("pais") or "ES")
    en_es = pais_dom == ESPANA
    prov = cod.codigo("denunciante.domicilio.provincia", "provincias", dom.get("provincia"), obligatorio=en_es) if en_es else ""
    mun = cod.codigo("denunciante.domicilio.municipio", "municipios-por-provincia", dom.get("municipio"), prov,
                     obligatorio=en_es) if prov else ""
    via = cod.codigo("denunciante.domicilio.tipo_via", "vias", dom.get("tipo_via"), obligatorio=False) if en_es else ""
    pais_nac = cod.pais("denunciante.pais_nacimiento", d.get("pais_nacimiento") or "ES")
    prov_nac = mun_nac = ""
    if pais_nac == ESPANA and d.get("provincia_nacimiento"):
        prov_nac = cod.codigo("denunciante.provincia_nacimiento", "provincias", d.get("provincia_nacimiento"))
        if prov_nac:
            mun_nac = cod.codigo("denunciante.municipio_nacimiento", "municipios-por-provincia",
                                 d.get("municipio_nacimiento"), prov_nac, obligatorio=False)
    via_txt = cod.literal("vias", via) if via else ""
    domicilio_txt = ", ".join(x for x in [
        " ".join(x for x in [via_txt, str(dom.get("nombre_via", "")).strip()] if x),
        str(dom.get("numero", "")).strip(), str(dom.get("escalera_piso", "")).strip()] if x).upper()
    ap = " ".join(x for x in [d.get("apellido1", ""), d.get("apellido2", "")] if x)
    return {
        "nacionalidad": cod.pais("denunciante.nacionalidad", d.get("nacionalidad") or "ES"),
        "nombre": str(d.get("nombre", "")).upper(), "apellido1": str(d.get("apellido1", "")).upper(),
        "apellido2": str(d.get("apellido2", "")).upper(), "apellidos": ap.upper(),
        "sexo": d.get("sexo", ""), "fechaNacimiento": _ddmmyyyy(str(d.get("fecha_nacimiento", ""))),
        "paisNacimiento": pais_nac, "provinciaNacimiento": prov_nac, "municipioNacimiento": mun_nac,
        "nombrePadres": str(d.get("nombre_padres", "")).upper(), "domicilio": domicilio_txt,
        "paisDomicilio": pais_dom, "provinciaDomicilio": prov, "municipioDomicilio": mun,
        "tipoViaDomicilio": via, "nombreViaDomicilio": str(dom.get("nombre_via", "")).upper(),
        "numeroDomicilio": str(dom.get("numero", "")), "escaleraPisoDomicilio": str(dom.get("escalera_piso", "")).upper(),
        "email": d.get("email", ""), "telefono": d.get("telefono", ""), "telefono1": "",
        "documento": {"tipoDocumento": d.get("documento_tipo", "D"), "numeroDocumento": str(d.get("documento", "")).upper()},
        **CALIDAD_TITULAR,
    }


def hecho(h: dict, cod: Codigos) -> dict:
    lugar = h.get("lugar") or {}
    pais = cod.pais("hecho.lugar.pais", lugar.get("pais") or "ES")
    prov = mun = via = ""
    if pais == ESPANA:
        prov = cod.codigo("hecho.lugar.provincia", "provincias", lugar.get("provincia"))
        mun = cod.codigo("hecho.lugar.municipio", "municipios-por-provincia", lugar.get("municipio"), prov) if prov else ""
        via = cod.codigo("hecho.lugar.tipo_via", "vias", lugar.get("tipo_via"), obligatorio=False)
    nat = h.get("_naturaleza_codigo") or cod.codigo("hecho.naturaleza_lugar", "naturaleza-lugar", h.get("naturaleza_lugar"),
                                                    obligatorio=False)
    return {
        "paisComision": pais,
        "lugarPercatado": bool(h.get("lugar_percatado")),
        "naturalezaLugar": nat,
        "direccion": {"provincia": prov, "municipio": mun, "tipoVia": via,
                      "nombreVia": str(lugar.get("nombre_via", "")).upper(), "numero": str(lugar.get("numero", "")),
                      "escaleraPiso": str(lugar.get("escalera_piso", "")).upper(),
                      "restoDireccion": str(lugar.get("resto_direccion", ""))},
        "fechaHoraInicio": _fecha_hora(h.get("fecha_inicio", ""), h.get("hora_inicio", "")),
        "horaInicio": h.get("hora_inicio", ""),
        "fechaHoraFin": _fecha_hora(h.get("fecha_fin", ""), h.get("hora_fin", "")),
        "horaFin": h.get("hora_fin", ""),
    }


def _descripcion(nombre: str, o: dict) -> str:
    partes = [nombre.upper()]
    if o.get("marca"):
        partes.append(f"de la marca {o['marca']}")
    if o.get("modelo"):
        partes.append(f"modelo {o['modelo']}")
    if o.get("descripcion"):
        partes.append(str(o["descripcion"]))
    if o.get("valor_eur") is None:
        partes.append("cuyo valor económico no puede determinar en este momento")
    else:
        partes.append(f"valorado en {o['valor_eur']} euros")
    return ", ".join(partes)


def _titulo(t: Any) -> str:
    """La web guarda la marca de las piezas con la primera letra de cada palabra en mayúscula (SEAT → Seat)."""
    return " ".join(w[:1].upper() + w[1:].lower() for w in str(t or "").split())


def pieza_exterior(nombre: Any) -> str:
    n = _norm(nombre)
    for p in PIEZAS_EXTERIORES:
        if _norm(p) == n or (n and _norm(p).startswith(n)):
            return p
    return ""


def descripcion_pieza(nombre: str, o: dict, color_texto: str = "") -> str:
    """Frase de la web para una pieza exterior (es.json GENERIC_MODAL.OTRO_OBJETO; visto en real con una unidad)."""
    partes = [nombre.upper()]
    if o.get("marca"):
        partes.append(f"de la marca {_titulo(o['marca'])}")
    if o.get("modelo"):
        partes.append(f"modelo {o['modelo']}")
    if color_texto:
        partes.append(f"de color {color_texto}")
    varias = int(o.get("cantidad") or 1) > 1
    v = o.get("valor_eur")
    if v is None:
        txt = ", ".join(partes) + ", cuyo valor económico no puede determinar en este momento"
    else:
        n = int(v) if float(v).is_integer() else v
        txt = ", ".join(partes) + (", con un valor económico en su conjunto estimado de " if varias
                                   else ", con un valor económico estimado de ") + f"{n} euros"
    if o.get("ubicacion"):
        txt += (" y que se encontraban en el siguiente lugar: " if varias
                else " y que se encontraba en el siguiente lugar: ") + f'"{o["ubicacion"]}"'
    return txt


def _clave_objeto(nombre: str) -> str:
    """'OTROS EFECTOS PERSONALES' → 'otrosEfectosPersonales' (clave del proveedor de la web; solo 'herramientas' visto)."""
    palabras = [w for w in re.split(r"[^a-z0-9]+", _norm(nombre)) if w]
    return (palabras[0] + "".join(w.capitalize() for w in palabras[1:])) if palabras else ""


def objeto_recuperado(i: int, o: dict, cod: Codigos) -> dict | None:
    """Objeto de la tabla "Objetos recuperados" (`ovdTableRecovered`), visto en real 2026-12-09 con unas herramientas."""
    for f in ("modelo", "color", "descripcion"):
        if str(o.get(f) or "").strip():
            cod.errores.append({"campo": f"objetos[{i}].{f}", "mensaje": "Objeto recuperado: solo se ha comprobado en real "
                                                                         "con categoría y marca; deja este campo vacío."})
    if o.get("valor_eur") is not None or int(o.get("cantidad") or 1) != 1:
        cod.errores.append({"campo": f"objetos[{i}]", "mensaje": "Objeto recuperado: valoración y varias unidades aún no "
                                                                 "comprobadas en real (la web no ofrecía la opción)."})
    codigo = cod.codigo(f"objetos[{i}].categoria", "otros-objetos", o.get("categoria"))
    nombre = cod.literal("otros-objetos", codigo) or str(o.get("categoria", ""))
    marca = str(o.get("marca", "")).strip()
    desc = nombre.upper() + (f" de la marca {marca}" if marca else "")
    return {"cantidad": "1", "codigoObjeto": codigo, "color": "", "descripcion": desc,
            "idTempData": secrets.token_hex(6), "marca": marca, "modelo": "", "tipoDanno": "", "ubicacion": "",
            "valoracion": "", "_cli": {"tipo": "recuperado", "clave": _clave_objeto(nombre)}}


def objetos(objs: list[dict], cod: Codigos, recuperados: bool = False) -> dict:
    out: dict[str, Any] = {"valorObjetoUnsigned": "", "armas": [], "drogas": [], "artes": [], "docExps": [],
                           "joyas": [], "objNums": [], "otros": []}
    total = 0.0
    for i, o in enumerate(objs):
        if objeto_vacio(o):
            continue
        if recuperados:
            if tipo_objeto(o) not in ("", "otro"):
                cod.errores.append({"campo": f"objetos[{i}].tipo", "mensaje": "En la recuperación de vehículo solo está "
                                                                              "comprobado un objeto normal (tipo '')."})
                continue
            out["otros"].append(objeto_recuperado(i, o, cod))
            continue
        valor = o.get("valor_eur")
        t = tipo_objeto(o)
        if t == "tarjeta":
            # Visto en real (2026-12-09), tarjeta "sin numeración": va en `otros` con el código de tarjeta de pago.
            tt = cod.codigo(f"objetos[{i}].tipo_tarjeta", "tipos-tarjetas-bancarias", o.get("tipo_tarjeta"))
            mt = cod.codigo(f"objetos[{i}].marca", "marcas-tarjetas-bancarias", o.get("marca"))
            ent = str(o.get("entidad", "")).strip()
            out["otros"].append({"codigoObjeto": CODIGO_TARJETA,
                                 "descripcion": f"emitida por la entidad {ent}, de tipo {tt}, de la marca {mt}",
                                 "cantidad": "1", "modelo": ent, "tipo": tt, "marca": mt,
                                 "baja": "Sí" if o.get("cancelada") else "No", "idTempData": secrets.token_hex(6),
                                 "_cli": {"tipo": "tarjeta", "entidad": ent, "tipo_tarjeta": tt, "marca": mt,
                                          "cancelada": bool(o.get("cancelada"))}})
            continue
        if t == "movil":
            # Visto en real (2026-12-09), móvil sin IMEI: en `otros`; el valor no suma a `valorObjetoUnsigned`.
            color = cod.codigo(f"objetos[{i}].color", "colores", o.get("color"), obligatorio=False)
            partes = [f"de la marca {o.get('marca', '')}"]
            if o.get("modelo"):
                partes.append(f"modelo {o['modelo']}")
            if color:
                partes.append(f"color {cod.literal('colores', color) or color}")
            item = {"codigoObjeto": CODIGO_MOVIL, "descripcion": ", ".join(partes), "cantidad": "1"}
            if valor is not None:
                item["valoracion"] = valor
            item.update({"ubicacion": "", "aportaValoracion": "NO" if valor is None else "SI",
                         "marca": o.get("marca", ""), "modelo": o.get("modelo", ""), "color": color,
                         "idTempData": "temp_" + secrets.token_hex(6),
                         "_cli": {"tipo": "movil", "marca": o.get("marca", ""), "modelo": o.get("modelo", ""),
                                  "color": color, "color_texto": cod.literal("colores", color) if color else "",
                                  "valor": valor}})
            out["otros"].append(item)
            continue
        if t == "pieza":
            nombre = pieza_exterior(o.get("categoria"))
            if not nombre:
                cod.errores.append({"campo": f"objetos[{i}].categoria", "mensaje": "Pieza exterior no válida.",
                                    "validas": PIEZAS_EXTERIORES})
                continue
            color = cod.codigo(f"objetos[{i}].color", "colores", o.get("color"), obligatorio=False)
            item = {"codigoObjeto": CODIGO_PIEZA_EXTERIOR,
                    "descripcion": descripcion_pieza(nombre, o, cod.literal("colores", color) if color else ""),
                    "cantidad": str(o.get("cantidad") or 1)}
            if valor is not None:
                item["valoracion"] = valor
            item.update({"ubicacion": str(o.get("ubicacion", "")), "aportaValoracion": "NO" if valor is None else "SI",
                         "marca": _titulo(o.get("marca", "")), "modelo": str(o.get("modelo", "")), "color": color,
                         "idTempData": secrets.token_hex(6), "_cli": {"tipo": "pieza"}})
            out["otros"].append(item)
            continue
        if t == "joya":
            tj = cod.codigo(f"objetos[{i}].categoria", "joyas", o.get("categoria"))
            joya = {"tipoJoya": tj, "marca": o.get("marca", ""), "modelo": o.get("modelo", ""),
                    "valor": valor if valor is not None else "", "inscripcion1": o.get("inscripcion", ""),
                    "inscripcion2": "",
                    "material": cod.codigo(f"objetos[{i}].material", "materiales", o.get("material"), obligatorio=False),
                    "color": cod.codigo(f"objetos[{i}].color", "colores", o.get("color"), obligatorio=False),
                    "peso": str(o.get("peso", "") or ""), "descripcion": o.get("descripcion", ""), "ubicacion": "",
                    "aportaValoracion": "NO" if valor is None else "SI"}
            if valor is not None:
                total += float(valor)
            out["joyas"].append(joya)
            continue
        codigo = cod.codigo(f"objetos[{i}].categoria", "otros-objetos", o.get("categoria"))
        nombre = cod.literal("otros-objetos", codigo) or str(o.get("categoria", ""))
        color = cod.codigo(f"objetos[{i}].color", "colores", o.get("color"), obligatorio=False)
        item = {"codigoObjeto": codigo, "cantidad": str(o.get("cantidad") or 1), "marca": o.get("marca", ""),
                "modelo": o.get("modelo", ""), "color": color, "ubicacion": "",
                "aportaValoracion": "NO" if valor is None else "SI", "descripcion": _descripcion(nombre, o)}
        if valor is not None:
            item["valoracion"] = str(valor)
            total += float(valor)
        out["otros"].append(item)
    out["valorObjetoUnsigned"] = f"{total:g}" if total else ""
    return out


def build(exp: dict, lookup: Lookup) -> dict:
    """Devuelve la `diligencia` (sin numAtestado/numDiligencia/plantilla, que pone el servidor)."""
    tipo = catalog.get(exp["tipo"])
    attr = ESPECIFICA.get(tipo.id_logic)
    if attr not in CALIBRADAS or (attr in SOLO_TIPOS and tipo.id not in SOLO_TIPOS[attr]):
        raise NotCalibrated(
            f"La forma de la diligencia para '{tipo.id}' ({attr or 'desconocida'}) aún no está comprobada en real.",
            hint="Presenta este tipo en la web con `denuncias abrir` usando `denuncias resumen`.",
            details={"tipo": tipo.id, "atributo": attr, "calibradas": sorted(CALIBRADAS)},
        )
    cod = Codigos(lookup)
    h = exp.get("hecho") or {}
    if attr == "comparecenciaEspecificaFraudeInformatico":
        h = hecho_estafa(exp)
    elif tipo.id == "recuperacion-vehiculo":
        # Visto en real: la fecha de la recuperación (`date-time-start-end-complaint`) va a inicio y a fin.
        h = dict(h, fecha_fin=h.get("fecha_inicio", ""), hora_fin=h.get("hora_inicio", ""))
    esp = {"denunciante": denunciante(exp.get("denunciante") or {}, cod),
           "hecho": hecho(h, cod),
           "objetos": objetos(exp.get("objetos") or [], cod, recuperados=tipo.id == "recuperacion-vehiculo"),
           "autores": []}
    if attr == "comparecenciaEspecificaVehiculo":
        vmp = tipo.id == "vehiculo-robo-movilidad-personal"
        v = vehiculo_vmp(exp.get("vehiculo") or {}, cod) if vmp else vehiculo(exp.get("vehiculo") or {}, cod)
        if tipo.id == "recuperacion-vehiculo":
            # Visto en real: mismo vehículo, pero la web empieza con placas "0" (el cuestionario lo cambia).
            v["placas"] = "0"
        if tipo.id == "robo-vehiculo-interior":
            # Visto en real: sin llaves ni placas; `documentos` lo pone el cuestionario ("V" o "").
            v = {k: x for k, x in v.items() if k not in ("llaves", "placas")}
        elif tipo.id == "robo-vehiculo-exterior":
            # Visto en real: ni documentos, ni llaves, ni placas.
            v = {k: x for k, x in v.items() if k not in ("documentos", "llaves", "placas")}
        esp = {"denunciante": esp["denunciante"], "hecho": esp["hecho"],
               "vehiculo": v, "objetos": esp["objetos"], "autores": []}
    elif attr == "comparecenciaEspecificaFraudeInformatico":
        esp["internet"] = {"cargosNoAutorizados": []}  # lo rellena `aplicar_cargos` con el cuestionario
    elif attr == "comparecenciaEspecificaDannos":
        # Visto en real: `dannos` queda vacío (la lista va en el relato) y la clave es `autor`, en singular.
        esp = {"denunciante": esp["denunciante"], "hecho": esp["hecho"], "dannos": {}, "autor": []}
    if cod.errores:
        raise ValidationFailed("Hay datos que no casan con las listas de la web.", details={"errores": cod.errores})
    asunto = ASUNTO.get(tipo.id, tipo.asunto)
    dil = {"asunto": asunto, "asuntoSecondaryLang": asunto, "tipoDiligencia": tipo.tipo_diligencia,
           "idLogic": tipo.id_logic, attr: esp}
    if attr == "comparecenciaEspecificaSubstraccion":
        dil.update(indicadores(exp))
    elif attr in ("comparecenciaEspecificaVehiculo", "comparecenciaEspecificaDannos"):
        ind = indicadores(exp)
        if tipo.id == "recuperacion-vehiculo":
            # Visto en real: solo cámaras (sin testigos ni autores; la inspección ocular no pone bandera).
            dil["hasSurveillanceCameras"] = ind["hasSurveillanceCameras"]
        elif tipo.id == "vehiculo-robo-movilidad-personal":
            # Visto en real: sin sección de autores, así que la web no pone hasKnownAuthor/hasSuspectData.
            dil.update({k: ind[k] for k in ("hasWitnessData", "hasSurveillanceCameras")})
        else:
            dil.update({k: ind[k] for k in ("hasKnownAuthor", "hasSuspectData", "hasWitnessData",
                                            "hasSurveillanceCameras")})
        if tipo.id == "dannos-vehiculo":
            # Visto en real: en daños el vehículo va en la raíz como `vehiculoOvd`, sin documentos/llaves/placas.
            v = vehiculo(exp.get("vehiculo") or {}, cod)
            if cod.errores:
                raise ValidationFailed("Hay datos que no casan con las listas de la web.", details={"errores": cod.errores})
            dil["vehiculoOvd"] = {k: v[k] for k in ("color", "combustible", "combustibleDetalle", "marca", "matricula",
                                                    "modelo", "numBastidor", "pais", "tipo")}
    return dil


# Cargos bancarios (visto en real 2026-12-09 y en el bundle: servicio CargoBancarioService).
MONEDA_EUR = "12"  # clave de "euros (EUR)" en la lista `monedas`
CARGADO = {True: "assistext.modal.cargo_bancario.charged.true", False: "assistext.modal.cargo_bancario.charged.false"}
NATURALEZA_INTERNET = "599"  # lo que pone la web cuando los cargos no fueron en un sitio físico


def _ddmm(iso: str) -> str:
    y, m, d = str(iso).split("-")
    return f"{d}/{m}/{y}"


def hecho_estafa(exp: dict) -> dict:
    """Cargos por internet: lugar = domicilio del denunciante; fechas = primer y último cargo a las 00:01."""
    h = dict(exp.get("hecho") or {})
    if not h.get("cargos_presenciales"):
        h["lugar"] = dict((exp.get("denunciante") or {}).get("domicilio") or {})
        h["naturaleza_lugar"] = h.get("naturaleza_lugar") or ""
        h["_naturaleza_codigo"] = NATURALEZA_INTERNET
    fechas = sorted(str(c.get("fecha")) for c in exp.get("cargos") or [] if c.get("fecha"))
    if fechas:
        h.update(fecha_inicio=fechas[0], hora_inicio="00:01", fecha_fin=fechas[-1], hora_fin="00:01")
    return h


def cargos_web(cargos: list[dict]) -> list[dict]:
    """Cargos como los guarda la web (sessionStorage `cargosBancarios`, y `cargosBancarios` del borrador)."""
    import secrets
    out = []
    for c in cargos:
        if c.get("importe_eur") is None:
            continue
        out.append({"fecha": _ddmm(c.get("fecha", "")), "importe": float(c["importe_eur"]), "moneda": MONEDA_EUR,
                    "conceptoOperacion": str(c.get("concepto", "")), "comercio": str(c.get("comercio", "")),
                    "pais": str(c.get("pais") or "ESPAÑA").upper(), "localidad": str(c.get("localidad", "")),
                    "charged": CARGADO[c.get("cobrado") is not False], "id": secrets.token_hex(6)})
    return out


def aplicar_cargos(dil: dict, cargos: list[dict], tarjeta: dict) -> dict:
    """`internet.cargosNoAutorizados`: cada cargo con la entidad, tarjeta/cuenta y número del cuestionario."""
    esp = dil.get("comparecenciaEspecificaFraudeInformatico")
    if esp is None:
        return dil
    esp["internet"] = {"cargosNoAutorizados": [{
        "id": c["id"], "tipoOrigen": tarjeta.get("chargeType", "tarjeta"),
        "entidadBancaria": tarjeta.get("bank") or "Entidad bancaria sin especificar",
        "numeroOrigenPago": tarjeta.get("numeration", ""), "cuentaAsociada": tarjeta.get("linkedBankAccount", ""),
        "fechaCargo": c["fecha"], "comercioCargo": c["comercio"], "conceptoCargo": c["conceptoOperacion"],
        "importeCargos": c["importe"]} for c in cargos]}
    return dil


def vehiculo(v: dict, cod: Codigos) -> dict:
    comb = _norm(v.get("combustible")).replace(" ", "")
    if comb and comb not in COMBUSTIBLES:
        cod.errores.append({"campo": "vehiculo.combustible", "mensaje": f"Combustible '{v.get('combustible')}' no válido.",
                            "validos": sorted(COMBUSTIBLES)})
    pais = cod.pais("vehiculo.pais", v.get("pais") or "ES")
    doc = v.get("documentos_sustraidos")
    return {
        "color": cod.codigo("vehiculo.color", "colores", v.get("color")),
        "combustible": COMBUSTIBLES.get(comb, ""),
        "combustibleDetalle": {"gasoleo": "gasoil", "diesel": "gasoil", "hibridoenchufable": "hibridoEnchufable"}.get(comb, comb),
        # Valores por defecto de la web; el cuestionario los cambia (ver `aplicar`).
        "documentos": "V" if doc is True else ("" if doc is False else "0"),
        "llaves": "0", "placas": "1",
        "marca": cod.codigo("vehiculo.marca", "marcas-vehiculo", v.get("marca")),
        "matricula": str(v.get("matricula", "")).upper().replace(" ", "").replace("-", ""),
        "modelo": str(v.get("modelo", "")),
        "numBastidor": str(v.get("num_bastidor", "")).upper(),
        "pais": pais,
        "tipo": cod.codigo("vehiculo.tipo", "vehiculos", v.get("tipo")),
    }


def vehiculo_vmp(v: dict, cod: Codigos) -> dict:
    """Bicicleta o VMP como lo guarda la web (`/complaint/fill/personal-mobility-vehicle`)."""
    t = _norm(v.get("tipo")).replace(" electrico", "").replace(" ", "")
    if t in VMP_SIN_COMPROBAR or t not in VMP_TIPO:
        raise NotCalibrated(
            f"VMP de tipo '{v.get('tipo')}': aún no comprobado en real (solo 'patinete').",
            hint="Presenta este tipo en la web con `denuncias abrir`.",
            details={"tipo_vmp": v.get("tipo"), "comprobados": sorted(VMP_TIPO), "sin_comprobar": sorted(VMP_SIN_COMPROBAR)})
    marca = cod.codigo("vehiculo.marca", "marcas-vehiculo", v.get("marca"))
    nombre_marca = (cod.literal("marcas-vehiculo", marca) or str(v.get("marca", ""))).upper()
    modelo = str(v.get("modelo", "")).strip()
    out = {"color": cod.codigo("vehiculo.color", "colores", v.get("color"), obligatorio=False),
           "combustible": "2", "tipoVmpDetalle": t, "marca": marca,
           # La web antepone el nombre de la marca al modelo.
           "modelo": f"{nombre_marca} {modelo}".strip(),
           "numBastidor": str(v.get("num_bastidor", "")).upper(), "pais": ESPANA, "tipo": VMP_TIPO[t]}
    out.update({k: "" for k in VMP_CAMPOS_VACIOS})
    out["numSerieBateria"] = str(v.get("num_serie_bateria", "")).upper()
    pot = v.get("potencia_w")
    out["potenciaMotor"] = "" if pot in (None, "") else f"{float(pot):g}"
    return out


def formulario(dil: dict, nombre: str) -> dict | None:
    """Valores de un formulario de la diligencia (para `textDump` → /a7t/compositor)."""
    if nombre == "vehiculo" and isinstance(dil.get("vehiculoOvd"), dict):
        return dil["vehiculoOvd"]
    attr = next((k for k in dil if k.startswith("comparecencia")), None)
    val = (dil.get(attr) or {}).get(nombre) if attr else None
    return val if isinstance(val, dict) else None


def aplicar(dil: dict, actualizaciones: list[dict]) -> dict:
    """Aplica lo que el cuestionario escribe en la diligencia (`updateDiligencia` de la plantilla)."""
    attr = next((k for k in dil if k.startswith("comparecencia") or k == "autorizacionMenor"), None)
    if not attr:
        return dil
    for u in actualizaciones or []:
        form, campo = u.get("formulario"), u.get("campo")
        if form and campo and isinstance(dil[attr].get(form), dict):
            if campo not in dil[attr][form] and u.get("valor", "") == "":
                continue  # visto en real (recuperación): la web no añade un campo que no existe con valor vacío
            dil[attr][form][campo] = u.get("valor", "")
        elif form == "vehiculo" and campo and isinstance(dil.get("vehiculoOvd"), dict):
            dil["vehiculoOvd"][campo] = u.get("valor", "")
    return dil


def indicadores(exp: dict) -> dict:
    """Banderas de robo con fuerza. Salen de `hecho.indicadores` y de `autores` del expediente."""
    ind = (exp.get("hecho") or {}).get("indicadores") or {}
    autores = [a for a in exp.get("autores") or [] if any(str(v).strip() for v in a.values() if v not in (None, False))]
    out = {"hasKnownAuthor": any(a.get("conocido") for a in autores),
           "hasSuspectData": any(str(a.get("descripcion", "")).strip() or str(a.get("nombre", "")).strip() for a in autores)}
    for k, (campo, defecto) in INDICADORES.items():
        out[campo] = bool(ind.get(k, defecto))
    return out


def objetos_modales(dil: dict) -> list[dict]:
    """Saca de la diligencia los datos de tarjetas y móviles que el cuestionario necesita (y los quita de ella)."""
    attr = next((k for k in dil if k.startswith("comparecencia")), None)
    otros = (((dil.get(attr) or {}).get("objetos") or {}).get("otros") or []) if attr else []
    out = []
    for it in otros:
        extra = it.pop("_cli", None)
        if extra:
            out.append(extra | {"idTempData": it.get("idTempData", ""), "descripcion": it.get("descripcion", "")})
    return out
