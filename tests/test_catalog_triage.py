import pytest

from denuncias import catalog, triage
from denuncias.errors import NotFound, UsageError


def _leaves(node, acc):
    for o in node["opciones"]:
        if o["leaf"]:
            acc.add(o["leaf"])
        if o["next"]:
            _leaves(o["next"], acc)
    return acc


def test_every_triage_leaf_is_a_catalog_type():
    for leaf in _leaves(triage.ROOT, set()):
        assert catalog.by_leaf(leaf) is not None, leaf


def test_every_type_is_reachable_from_triage():
    leaves = _leaves(triage.ROOT, set())
    for t in catalog.TIPOS:
        assert t.triage_leaf in leaves, t.id


def test_ids_unique_and_aliases():
    ids = [t.id for t in catalog.TIPOS]
    assert len(ids) == len(set(ids))
    assert catalog.get("patinete").id == "vehiculo-robo-movilidad-personal"
    assert catalog.get("2").id == "hurto"
    with pytest.raises(NotFound):
        catalog.get("asesinato")


@pytest.mark.parametrize("answers,tipo", [
    (["denunciar", "perdido"], "extravio"),
    (["denunciar", "sustraido", "encima", "no"], "hurto"),
    (["denunciar", "sustraido", "recinto", "vivienda", "vacio"], "robo-con-fuerza-domicilio"),
    (["denunciar", "sustraido", "recinto", "vivienda", "ocupado", "no"], "robo-con-fuerza-domicilio-habitado"),
    (["denunciar", "sustraido", "recinto", "hotel", "vacio"], "robo-con-fuerza-hotel"),
    (["denunciar", "sustraido", "vehiculo", "completo", "si", "no", "matriculado"], "robo-de-vehiculo"),
    (["denunciar", "danos", "vehiculo", "no"], "dannos-vehiculo"),
    (["denunciar", "danos", "inmueble", "si", "garaje"], "robo-con-fuerza-garaje"),
    (["denunciar", "cargos"], "estafa-bancaria"),
    (["denunciar", "recuperado", "vehiculo"], "recuperacion-vehiculo"),
])
def test_triage_paths(answers, tipo):
    r = triage.advance(answers)
    assert r["estado"] == "tipo" and r["tipo"] == tipo


def test_triage_violence_is_dead_end():
    r = triage.advance(["denunciar", "sustraido", "recinto", "vivienda", "ocupado", "si"])
    assert r["estado"] == "no_denunciable"


def test_triage_bad_answer():
    with pytest.raises(UsageError):
        triage.advance(["denunciar", "x"])
