"""Tests de la librería de avisos operativos (grokbot.avisos)."""

from __future__ import annotations

import json
from io import StringIO

import pytest

from grokbot import avisos


class _Respuesta:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_Respuesta":
        return self

    def __exit__(self, *args: object) -> None:
        return None


@pytest.fixture()
def entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok-secreto")
    monkeypatch.setenv("ALLOWED_TELEGRAM_IDS", "111,222")
    monkeypatch.delenv("COLAB_NOTIFICAR_TOKEN", raising=False)
    monkeypatch.delenv("COLAB_NOTIFICAR_CHAT_IDS", raising=False)
    monkeypatch.setenv("AVISOS_ENV_FILE", str(tmp_path / "nope.env"))
    monkeypatch.setenv("AVISOS_LOG", str(tmp_path / "avisos.jsonl"))
    return tmp_path


def test_componer_agrega_origen_e_icono():
    assert avisos.componer("el deploy terminó", "ok", "autodeploy") == (
        "✅ [autodeploy] el deploy terminó"
    )


def test_componer_respeta_icono_y_origen_existentes():
    original = "🔴 [autodeploy] falló el deploy"
    assert avisos.componer(original, "error", "autodeploy") == original


def test_componer_rechaza_vacios_y_categorias_invalidas():
    with pytest.raises(ValueError):
        avisos.componer("   ")
    with pytest.raises(ValueError):
        avisos.componer("hola", "urgente")


def test_dividir_respeta_el_limite():
    texto = "\n".join(f"linea {i} " + "x" * 50 for i in range(200))
    partes = avisos.dividir(texto, maximo=500)
    assert len(partes) > 1
    assert all(len(p) <= 500 for p in partes)
    assert "".join(partes).replace("\n", "").replace(" ", "") == texto.replace("\n", "").replace(" ", "")


def test_resolver_credenciales_prioriza_entorno():
    token, chats = avisos.resolver_credenciales(
        {"TELEGRAM_BOT_TOKEN": "t1"},
        {"TELEGRAM_BOT_TOKEN": "t2", "ALLOWED_TELEGRAM_IDS": "1, 2;3"},
    )
    assert token == "t1"
    assert chats == ["1", "2", "3"]


def test_resolver_credenciales_entorno_gana_aunque_sea_otra_clave():
    token, chats = avisos.resolver_credenciales(
        {"TELEGRAM_BOT_TOKEN": "de-entorno", "ALLOWED_TELEGRAM_IDS": "9"},
        {"COLAB_NOTIFICAR_TOKEN": "de-archivo", "COLAB_NOTIFICAR_CHAT_IDS": "1"},
    )
    assert token == "de-entorno"
    assert chats == ["9"]


def test_avisar_envia_a_todos_y_registra(entorno, monkeypatch):
    llamadas: list[dict] = []

    def falso_urlopen(peticion, timeout):
        llamadas.append(json.loads(peticion.data.decode("utf-8")))
        return _Respuesta(b'{"ok": true}')

    monkeypatch.setattr("urllib.request.urlopen", falso_urlopen)
    enviados = avisos.avisar("listo", "info", "dsh-web")

    assert enviados == 2
    assert {c["chat_id"] for c in llamadas} == {"111", "222"}
    assert llamadas[0]["text"] == "ℹ️ [dsh-web] listo"
    registro = json.loads((entorno / "avisos.jsonl").read_text(encoding="utf-8").strip())
    assert registro["ok"] is True and registro["enviados"] == 2
    assert registro["origen"] == "dsh-web"
    assert "tok-secreto" not in (entorno / "avisos.jsonl").read_text(encoding="utf-8")


def test_avisar_sin_credenciales_devuelve_cero(entorno, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("ALLOWED_TELEGRAM_IDS", raising=False)
    assert avisos.avisar("hola", "info", "test") == 0


def test_avisar_reintenta_y_sanea_el_error(entorno, monkeypatch):
    intentos = {"n": 0}

    def falla(peticion, timeout):
        intentos["n"] += 1
        raise RuntimeError("timeout con tok-secreto")

    monkeypatch.setattr("urllib.request.urlopen", falla)
    monkeypatch.setattr(avisos.time, "sleep", lambda _s: None)
    assert avisos.avisar("hola", "error", "deploy", espera=0) == 0
    assert intentos["n"] == 6  # 2 chats x 3 intentos
    texto_log = (entorno / "avisos.jsonl").read_text(encoding="utf-8")
    registro = json.loads(texto_log.strip())
    assert registro["ok"] is False and "tok-secreto" not in texto_log


def test_cli_exit_code_y_texto_por_stdin(entorno, monkeypatch, capsys):
    capturado: list[dict] = []

    def falso_urlopen(peticion, timeout):
        capturado.append(json.loads(peticion.data.decode("utf-8")))
        return _Respuesta(b'{"ok": true}')

    monkeypatch.setattr("urllib.request.urlopen", falso_urlopen)
    monkeypatch.setattr("sys.stdin", StringIO("hola desde stdin\n"))
    assert avisos.main(["--categoria", "aviso", "--origen", "cron"]) == 0
    assert capturado[0]["text"] == "⚠️ [cron] hola desde stdin"
    assert "enviados=2" in capsys.readouterr().out
