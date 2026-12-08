import json

from typer.testing import CliRunner

from denuncias.cli import app
from tests.test_expediente import filled

runner = CliRunner()


def test_plantilla_and_validar(tmp_path):
    r = runner.invoke(app, ["plantilla", "hurto"])
    assert r.exit_code == 0
    p = tmp_path / "e.json"
    p.write_text(r.stdout)
    r = runner.invoke(app, ["validar", str(p)])
    assert r.exit_code == 6
    assert json.loads(r.stdout)["valido"] is False


def test_enviar_requires_confirmation(tmp_path):
    e = filled()
    for k in e["declaraciones"]:
        e["declaraciones"][k] = True
    p = tmp_path / "e.json"
    p.write_text(json.dumps(e))
    r = runner.invoke(app, ["enviar", str(p)])
    assert r.exit_code == 8
    r = runner.invoke(app, ["enviar", str(p), "--confirmo"])
    assert r.exit_code == 9  # no calibrado: nunca envía cargas adivinadas


def test_auth_status_without_session():
    r = runner.invoke(app, ["auth", "status"])
    assert r.exit_code == 0 and json.loads(r.stdout) == {"autenticado": False}


def test_cuestionario_needs_login():
    r = runner.invoke(app, ["cuestionario", "hurto"])
    assert r.exit_code == 3
