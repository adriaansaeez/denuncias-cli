"""Catálogo de tipos de denuncia de la Oficina Virtual (extraído del bundle web, 2026-12-08).

`id` es el identificador del CLI (único). `id_logic` es el que usa la web y su API; dos tipos
de la web (vivienda vacacional con y sin moradores) comparten `id_logic`, por eso el CLI tiene
su propio `id`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .errors import NotFound

VEHICLE = ["vehiculo", "vehiculo-resumen"]
VMP = ["vehiculo-movilidad-personal"]
BASE = ["denunciante", "confirmar-identidad", "cuando-donde"]
STORY = ["relato"]


@dataclass(frozen=True)
class Tipo:
    id: str
    id_logic: str
    header_id: str | None
    asunto: str
    grupo: str
    tipo_diligencia: str
    template_id: str | None
    secciones: list[str]
    bloques: list[str]
    triage_leaf: str | None = None
    solo_profesionales: bool = False
    planificado: bool = False
    notas: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _t(id, id_logic, header_id, asunto, grupo, dil, tpl, secciones, bloques, leaf=None, **kw) -> Tipo:
    return Tipo(id, id_logic, header_id, asunto, grupo, dil, tpl, secciones, bloques, leaf, **kw)


TIPOS: list[Tipo] = [
    _t("extravio", "extravio", "1", "Extravío de documentos y/o efectos", "hurto-extravio", "C8",
       "639c78d40c12a187b2e1aac1", BASE + STORY, ["objetos"], "lost"),
    _t("hurto", "hurto", "2", "Hurto de documentos y/o efectos", "hurto-extravio", "C1",
       "6421d01ad5b4fe606a74ecee", BASE + STORY, ["objetos", "autores"], "theft"),
    _t("recuperacion-efectos", "recuperacion-efectos", "3", "Recuperación de efectos y/o documentos",
       "recuperacion", "C5", "63d67a6779c0bbf6527d774c", BASE + STORY, ["objetos"], "recoveredItems"),
    _t("vehiculo-apropiacion-indebida", "vehiculo-apropiacion-indebida", "4",
       "Apropiación indebida de vehículo (alquiler/renting/leasing no devuelto)", "vehiculos", "V0",
       "646dc88ec6df9b58f9cafb28", BASE + VEHICLE + STORY, ["vehiculo", "autores"], "rentalNotReturned",
       solo_profesionales=True),
    _t("robo-de-vehiculo", "robo-de-vehiculo", "5", "Robo/Hurto de uso de vehículo matriculado", "vehiculos",
       "V0", "6409dc766ab842a3d032455b", BASE + VEHICLE + STORY, ["vehiculo", "autores"], "vehicleTheft"),
    _t("vehiculo-robo-movilidad-personal", "vehiculo-robo-movilidad-personal", "6",
       "Robo de bicicleta o vehículo de movilidad personal (patinete, monociclo)", "vehiculos", "V0",
       "646dc8aec6df9b58f9cafb2d", BASE + VMP + STORY, ["vehiculo", "autores"], "vmpTheft"),
    _t("recuperacion-vehiculo", "recuperacion-vehiculo", "7", "Recuperación de vehículo", "recuperacion", "V1",
       "646dc82fc6df9b58f9cafb19", BASE + VEHICLE + STORY, ["vehiculo", "objetos"], "recoveredVehicle"),
    _t("robo-vehiculo-interior", "robo-vehiculo-interior", "8", "Robo en interior de vehículo", "vehiculos", "V2",
       "646dc872c6df9b58f9cafb23", BASE + VEHICLE + STORY, ["vehiculo", "objetos", "autores"], "vehicleInterior"),
    _t("robo-vehiculo-exterior", "robo-vehiculo-exterior", "9", "Hurto en exterior de vehículo", "vehiculos", "V2",
       "646df996c6df9b58f9cd247c", BASE + VEHICLE + STORY, ["vehiculo", "objetos", "autores"], "vehicleExterior"),
    _t("dannos-vehiculo", "dannos-vehiculo", "10", "Daños intencionados en vehículo", "vehiculos", "D0",
       "646dc819c6df9b58f9cafb14", BASE + VEHICLE + STORY, ["vehiculo", "dannos", "autores"], "vehicleDamage"),
    _t("dannos-inmueble", "dannos-inmueble", "11", "Daños en inmueble", "inmuebles", "D0",
       "647b61c0defc6279616f2f27", BASE + STORY, ["dannos", "autores"], "propertyDamage"),
    _t("robo-con-fuerza-domicilio", "robo-con-fuerza-domicilio", "12",
       "Robo con fuerza en domicilio sin moradores en su interior", "inmuebles", "C2",
       "640b3acfe85e3b08dbf58111", BASE + STORY, ["objetos", "autores"], "homeBurglary"),
    _t("robo-con-fuerza-domicilio-habitado", "robo-con-fuerza-domicilio-habitado", "13",
       "Robo con fuerza en domicilio con moradores (sin violencia ni intimidación)", "inmuebles", "C2",
       "6501ae596d230e6f7d79a201", BASE + STORY, ["objetos", "autores"], "homeBurglaryOccupied"),
    _t("robo-con-fuerza-garaje", "robo-con-fuerza-garaje", "14", "Robo con fuerza en garaje o trastero",
       "inmuebles", "C2", "6474ba09f655d724ad3e2885", BASE + STORY, ["objetos", "autores"], "garageBurglary"),
    _t("robo-con-fuerza-establecimiento", "robo-con-fuerza-establecimiento", "15",
       "Robo con fuerza en establecimiento, local u oficina", "inmuebles", "C2", "64749bf9f655d724ad3ca644",
       BASE + STORY, ["objetos", "autores"], "businessBurglary"),
    _t("robo-vivienda-vacacional", "robo-con-fuerza-domicilio", "16",
       "Robo con fuerza en apartamento turístico o casa rural sin moradores", "inmuebles", "C2",
       "640b3acfe85e3b08dbf58111", BASE + STORY, ["objetos", "autores"], "holidayRentalBurglary"),
    _t("robo-vivienda-vacacional-habitada", "robo-con-fuerza-domicilio", "17",
       "Robo con fuerza en apartamento turístico o casa rural con moradores", "inmuebles", "C2",
       "640b3acfe85e3b08dbf58111", BASE + STORY, ["objetos", "autores"], "holidayRentalBurglaryOccupied",
       notas=["La web usa la plantilla de domicilio para este caso."]),
    _t("robo-con-fuerza-hotel", "robo-con-fuerza-hotel", "18",
       "Robo con fuerza en habitación de hotel sin huéspedes en su interior", "inmuebles", "C2",
       "6473d955f655d724ad395108", BASE + STORY, ["objetos", "autores"], "hotelBurglary"),
    _t("robo-con-fuerza-hotel-habitado", "robo-con-fuerza-hotel-habitado", "19",
       "Robo con fuerza en habitación de hotel con huéspedes (sin violencia ni intimidación)", "inmuebles", "C2",
       "6501bf456d230e6f7d79a2e5", BASE + STORY, ["objetos", "autores"], "hotelBurglaryOccupied"),
    _t("estafa-bancaria", "estafa-bancaria", "20", "Cargos bancarios no autorizados", "cargos-bancarios", "T0",
       "63d6a0864388617bbdf5ee2e", BASE + STORY, ["cargos", "autores"], "bankFraud"),
    _t("permiso-menores", "permiso-menores", None, "Autorización de viaje de menores al extranjero", "menores", "B0",
       "6641e2f9f9277bba940bcbaf", ["compareciente", "confirmar-identidad"] + STORY,
       ["menor", "viaje", "acompanantes"], "minorTravelPermit"),
    _t("hurto-establecimiento", "hurto-establecimiento", None, "Hurto en establecimiento (representantes de marca)",
       "profesionales", "", None, BASE + STORY, ["objetos", "autores"], "establishmentTheft",
       solo_profesionales=True, planificado=True),
    _t("dannos-comunidad-propietarios", "dannos-comunidad-propietarios", None,
       "Daños en comunidad de propietarios (administradores de fincas)", "profesionales", "", None,
       BASE + STORY, ["dannos", "autores"], "communityPropertyDamage", solo_profesionales=True, planificado=True),
]

_BY_ID = {t.id: t for t in TIPOS}
_BY_LEAF = {t.triage_leaf: t for t in TIPOS if t.triage_leaf}

ALIASES = {
    "perdida": "extravio", "perdido": "extravio", "robo-vehiculo": "robo-de-vehiculo",
    "patinete": "vehiculo-robo-movilidad-personal", "bicicleta": "vehiculo-robo-movilidad-personal",
    "vmp": "vehiculo-robo-movilidad-personal", "cargos": "estafa-bancaria", "estafa": "estafa-bancaria",
}

# Hechos que la web no admite: el agente debe derivar a comisaría.
NO_DENUNCIABLES = [
    "Hechos con violencia o intimidación contra las personas.",
    "Violencia de género, violencia doméstica o violencia sexual.",
    "Denunciante menor de edad (solo mayores de edad).",
    "Accidentes y daños involuntarios de tráfico (vía civil/administrativa).",
    "Asuntos civiles: contratos, deudas entre particulares, conflictos de propiedad.",
    "Hechos de especial complejidad o delitos no incluidos en los tipos habilitados.",
]

LIMITES = {
    "adjuntos_max": 10,
    "adjuntos_total_bytes": 6_000_000,
    "adjuntos_formatos": ["pdf", "png", "jpg", "jpeg"],
    "sesion_max_horas": 2,
    "edad_minima": 18,
}


def get(tipo_id: str) -> Tipo:
    key = ALIASES.get(tipo_id.strip().lower(), tipo_id.strip().lower())
    if key in _BY_ID:
        return _BY_ID[key]
    for t in TIPOS:
        if t.header_id == key or t.id_logic == key:
            return t
    raise NotFound(f"Tipo de denuncia desconocido: {tipo_id}", hint="Usa `denuncias tipos` para ver la lista.")


def by_leaf(leaf: str) -> Tipo | None:
    return _BY_LEAF.get(leaf)
