import datetime as dt
import json

from denuncias import catalog, expediente

TODAY = dt.date(2026, 12, 8)


def filled(tipo="extravio"):
    e = expediente.skeleton(catalog.get(tipo))
    e["denunciante"].update(documento="12345678Z", nombre="Ana", apellido1="Pérez", sexo="f",
                            fecha_nacimiento="1990-01-01", email="ana@example.com", telefono="600000000")
    e["hecho"].update(fecha_inicio="2026-12-07", hora_inicio="10:00")
    e["hecho"]["lugar"].update(provincia="Madrid", municipio="Madrid")
    if "objetos" in e:
        e["objetos"][0].update(categoria="cartera", descripcion="Cartera negra de piel", valor_eur=40)
    e["relato"]["texto"] = "Perdí la cartera en el metro de Sol al salir del vagón sobre las diez."
    return e


def test_skeleton_has_type_blocks():
    assert "vehiculo" in expediente.skeleton(catalog.get("robo-de-vehiculo"))
    assert "cargos" in expediente.skeleton(catalog.get("estafa-bancaria"))
    json.dumps(expediente.skeleton(catalog.get("permiso-menores")))


def test_valid_expediente():
    r = expediente.validate(filled(), today=TODAY)
    assert r["valido"], r


def test_minor_rejected():
    e = filled()
    e["denunciante"]["fecha_nacimiento"] = "2010-01-01"
    r = expediente.validate(e, today=TODAY)
    assert any(x["campo"] == "denunciante.fecha_nacimiento" for x in r["errores"])


def test_bad_dni_and_future_date():
    e = filled()
    e["denunciante"]["documento"] = "12345678A"
    e["hecho"]["fecha_inicio"] = "2027-01-01"
    campos = {x["campo"] for x in expediente.validate(e, today=TODAY)["errores"]}
    assert {"denunciante.documento", "hecho.fecha_inicio"} <= campos


def test_submit_requires_declarations():
    e = filled()
    r = expediente.validate(e, for_submit=True, today=TODAY)
    assert not r["valido"]
    for k in e["declaraciones"]:
        e["declaraciones"][k] = True
    assert expediente.validate(e, for_submit=True, today=TODAY)["valido"]


def test_vehicle_requires_plate():
    e = filled("robo-de-vehiculo")
    campos = {x["campo"] for x in expediente.validate(e, today=TODAY)["errores"]}
    assert "vehiculo.matricula" in campos
