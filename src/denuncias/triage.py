"""Árbol de triage oficial de la web ("Cuéntenos qué ha pasado"), con sus textos.

El agente lo recorre con `denuncias triage --respuesta <opcion> ...`: cada llamada devuelve la
siguiente pregunta o el tipo de denuncia resultante. Así no tiene que adivinar el tipo.
"""

from __future__ import annotations

from typing import Any

from . import catalog
from .errors import UsageError

Q = {
    "intent": "¿Qué necesita hacer?",
    "what": "¿Qué ha pasado?",
    "takenFrom": "¿Dónde se encontraba el objeto cuando se lo sustrajeron?",
    "violence": "Cuando se lo quitaron, ¿hubo forcejeo, empujones o amenazas contra usted u otra persona?",
    "violenceAnyone": "¿Durante los hechos hubo forcejeo, empujones o amenazas contra alguna de las personas que se encontraban en el interior?",
    "violenceVehicle": "¿Durante la sustracción, la huida o al intentar impedirla o recuperar el vehículo hubo violencia o intimidación contra alguna persona?",
    "premisesType": "¿En qué tipo de lugar entraron?",
    "occupancy": "¿Había alguna persona en el interior cuando se produjo el acceso?",
    "wholeVehicleOccupancy": "¿Había alguna persona en el interior o junto al vehículo cuando se lo quitaron?",
    "vehicleTaken": "¿Qué se llevaron?",
    "vehicleKind": "¿Qué tipo de vehículo es?",
    "damagedWhat": "¿Qué han dañado?",
    "damageTheft": "¿Se llevaron algún objeto o bien además de causar los daños?",
    "recoveredWhat": "¿Qué ha recuperado?",
    "professionalWhat": "¿Qué desea denunciar?",
}

VIOLENCE_DEAD_END = {
    "dead_end": "violencia",
    "mensaje": "Con violencia o intimidación no se puede denunciar en la Oficina Virtual: hay que acudir a una comisaría o llamar al 091 si es una emergencia.",
}


def _opt(id: str, label: str, *, hint: str | None = None, leaf: str | None = None, next: dict | None = None,
         dead_end: dict | None = None) -> dict:
    return {"id": id, "label": label, "hint": hint, "leaf": leaf, "next": next, "dead_end": dead_end}


def _q(id: str, options: list[dict], text_key: str | None = None) -> dict:
    return {"id": id, "pregunta": Q[text_key or id], "opciones": options}


def _violence(qid: str, text_key: str, no: dict) -> dict:
    return _q(qid, [
        {**no, "id": "no", "label": "No", "hint": "No hubo golpes, empujones, forcejeos, amenazas ni otros actos de violencia o intimidación."},
        _opt("si", "Sí", hint="Hubo violencia física, amenazas o intimidación (tirón, forcejeo, amenazas, mostrar un arma...).",
             dead_end=VIOLENCE_DEAD_END),
    ], text_key)


def _occupancy(qid: str, empty_leaf: str, occupied_leaf: str) -> dict:
    return _q(qid, [
        _opt("vacio", "No había ninguna persona en el interior", leaf=empty_leaf),
        _opt("ocupado", "Había una o más personas en el interior",
             next=_violence(qid + "Violence", "violenceAnyone", _opt("no", "No", leaf=occupied_leaf))),
    ], "occupancy")


VEHICLE_KIND = _q("vehicleKind", [
    _opt("matriculado", "Un vehículo a motor con matrícula", hint="Coche, moto, ciclomotor, furgoneta, etc.", leaf="vehicleTheft"),
    _opt("vmp", "Bicicleta o VMP (patinete eléctrico, monociclo)", leaf="vmpTheft"),
])

PREMISES = _q("premisesType", [
    _opt("vivienda", "Vivienda", next=_occupancy("homeOccupancy", "homeBurglary", "homeBurglaryOccupied")),
    _opt("garaje", "Garaje o trastero", leaf="garageBurglary"),
    _opt("negocio", "Negocio, local u oficina", leaf="businessBurglary"),
    _opt("vacacional", "Apartamento turístico o casa rural",
         next=_occupancy("holidayRentalOccupancy", "holidayRentalBurglary", "holidayRentalBurglaryOccupied")),
    _opt("hotel", "Habitación de hotel o similar (hostal, parador, pensión o albergue)",
         next=_occupancy("hotelOccupancy", "hotelBurglary", "hotelBurglaryOccupied")),
])

VEHICLE_TAKEN = _q("vehicleTaken", [
    _opt("completo", "El vehículo completo", next=_q("wholeVehicleOccupancy", [
        _opt("no", "No", next=VEHICLE_KIND),
        _opt("si", "Sí", next=_violence("wholeVehicleViolence", "violenceVehicle", _opt("no", "No", next=VEHICLE_KIND))),
    ])),
    _opt("interior", "Objetos que estaban en el interior", hint="Bolsos, equipaje, documentación, dispositivos...", leaf="vehicleInterior"),
    _opt("exterior", "Piezas o elementos exteriores del vehículo", hint="Retrovisores, ruedas, catalizador, matrícula...", leaf="vehicleExterior"),
])

WHAT = _q("what", [
    _opt("perdido", "He perdido algún objeto", hint="Sin motivos para pensar que alguien me lo haya sustraído.", leaf="lost"),
    _opt("sustraido", "Me han quitado algo", next=_q("takenFrom", [
        _opt("encima", "Lo llevaba conmigo o estaba a mi alcance",
             hint="Bolsillo, bolso, mochila, mesa... sin forzar puertas, ventanas ni cerraduras.",
             next=_violence("violence", "violence", _opt("no", "No", leaf="theft"))),
        _opt("recinto", "Entraron en un inmueble forzando o manipulando elementos de acceso",
             hint="Forzaron puerta, ventana o cerradura; escalaron; usaron una llave indebida; inutilizaron una alarma.",
             next=PREMISES),
        _opt("vehiculo", "Vehículo, patinete, VMP o bicicleta", next=VEHICLE_TAKEN),
    ])),
    _opt("danos", "Me han causado daños en algún bien", next=_q("damagedWhat", [
        _opt("inmueble", "Un inmueble", next=_q("propertyDamageTheft", [
            _opt("no", "No", leaf="propertyDamage"), _opt("si", "Sí", next=PREMISES)], "damageTheft")),
        _opt("vehiculo", "Un vehículo a motor", next=_q("vehicleDamageTheft", [
            _opt("no", "No", leaf="vehicleDamage"), _opt("si", "Sí", next=VEHICLE_TAKEN)], "damageTheft")),
    ])),
    _opt("cargos", "Han realizado operaciones o cargos que no autoricé", leaf="bankFraud"),
    _opt("recuperado", "He recuperado algún objeto que había denunciado", next=_q("recoveredWhat", [
        _opt("objetos", "Objetos o documentos", leaf="recoveredItems"),
        _opt("vehiculo", "Un vehículo", leaf="recoveredVehicle"),
    ])),
])

ROOT = _q("intent", [
    _opt("denunciar", "Denunciar algo que ha pasado", next=WHAT),
    _opt("profesional", "Denuncias para profesionales (representantes legales, administradores de fincas)",
         next=_q("professionalWhat", [
             _opt("hurto-establecimiento", "Hurto en un establecimiento de la marca que representa", leaf="establishmentTheft"),
             _opt("vehiculo-no-devuelto", "No han devuelto un vehículo entregado en alquiler, renting o leasing", leaf="rentalNotReturned"),
             _opt("comunidad", "Daños en una comunidad de propietarios", leaf="communityPropertyDamage"),
         ])),
    _opt("menor", "Autorizar el viaje de un menor", leaf="minorTravelPermit"),
])


def _public(q: dict) -> dict:
    return {
        "id": q["id"],
        "pregunta": q["pregunta"],
        "opciones": [{"id": o["id"], "label": o["label"], **({"hint": o["hint"]} if o["hint"] else {})} for o in q["opciones"]],
    }


def advance(respuestas: list[str]) -> dict[str, Any]:
    """Recorre el árbol con las respuestas dadas y devuelve la siguiente pregunta o el resultado."""
    node = ROOT
    camino: list[dict] = []
    for r in respuestas:
        match = next((o for o in node["opciones"] if o["id"] == r.strip().lower()), None)
        if match is None:
            raise UsageError(
                f"Respuesta '{r}' no válida para la pregunta '{node['id']}'.",
                details={"pregunta": _public(node)},
            )
        camino.append({"pregunta": node["pregunta"], "respuesta": match["label"]})
        if match["dead_end"]:
            return {"estado": "no_denunciable", "camino": camino, **match["dead_end"]}
        if match["leaf"]:
            tipo = catalog.by_leaf(match["leaf"])
            assert tipo is not None
            return {"estado": "tipo", "camino": camino, "tipo": tipo.id, "asunto": tipo.asunto}
        node = match["next"]
    return {"estado": "pregunta", "camino": camino, "siguiente": _public(node)}


def tree() -> dict:
    return ROOT
