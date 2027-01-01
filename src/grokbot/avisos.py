#!/usr/bin/env python3
"""Avisos operativos por Telegram con el bot de grokV2 (sin servicios ni dependencias).

API pensada para llamarse desde cualquier script del host o del bot con dos o
tres datos:

    from grokbot.avisos import avisar

    avisar("el deploy terminó", categoria="ok", origen="autodeploy")

- ``categoria``: ``info`` (defecto) | ``ok`` | ``aviso`` | ``error``. Añade el
  icono si el texto no empieza ya con uno.
- ``origen``: etiqueta corta (``dsh-web``, ``komodo``, ``autodeploy``…); se
  antepone como ``[origen]``. Opcional.
- Devuelve cuántos chats recibieron el aviso (0 si no se pudo enviar a ninguno).

Credenciales y destinatarios: variables de entorno
(``TELEGRAM_BOT_TOKEN``/``ALLOWED_TELEGRAM_IDS`` o
``COLAB_NOTIFICAR_TOKEN``/``COLAB_NOTIFICAR_CHAT_IDS``) y, si faltan, el ``.env``
de grokV2 (``AVISOS_ENV_FILE``; por defecto ``/home/ubuntu/repos/grokV2/.env``).
El token nunca se imprime ni se escribe en el registro.

Los envíos se registran en un JSONL append-only (``AVISOS_LOG``; por defecto
``~/.local/state/avisos/avisos.jsonl``) con hora, origen, categoría, número de
chats alcanzados y el último error saneado. Los mensajes que superan el límite
de Telegram se trocean por saltos de línea/espacios.

CLI (``python3 -m grokbot.avisos`` o ``/home/ubuntu/bin/avisar``):

    avisar --categoria error --origen deploy "falló el deploy"
    echo "texto" | avisar
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence, TextIO

DEFAULT_ENV_FILE = "/home/ubuntu/repos/grokV2/.env"
DEFAULT_API_BASE = "https://api.telegram.org"
TOKEN_KEYS = ("COLAB_NOTIFICAR_TOKEN", "TELEGRAM_BOT_TOKEN")
CHAT_KEYS = ("COLAB_NOTIFICAR_CHAT_IDS", "ALLOWED_TELEGRAM_IDS")
CATEGORIAS = {"info": "ℹ️", "ok": "✅", "aviso": "⚠️", "error": "🔴"}
# 4096 es el máximo de Telegram; se deja margen para el sufijo «(i/n)».
MAX_LARGO = 3900
_ICONOS_INICIALES = set("ℹ✅⚠🔴🟠🟢🟡⚪⚫🔵🟣🟤❌❗❓‼️⁉️🔔📌📣🚨🛠🚀👀📝🔀🧪🔗🎉📊")


# ---------------------------------------------------------------- primitivas
def leer_env(path: Path) -> dict[str, str]:
    """Lee un archivo KEY=VALUE sin ejecutar shell ni interpretar nada."""
    datos: dict[str, str] = {}
    try:
        texto = path.read_text(encoding="utf-8")
    except OSError:
        return datos
    for cruda in texto.splitlines():
        linea = cruda.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        if linea.startswith("export "):
            linea = linea[len("export ") :].lstrip()
        clave, valor = linea.split("=", 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        datos[clave.strip()] = valor
    return datos


def _primero(env: dict[str, str], archivo: dict[str, str], claves: Iterable[str]) -> str:
    # El entorno tiene prioridad sobre el .env aunque la clave elegida difiera.
    claves = tuple(claves)
    for fuente in (env, archivo):
        for clave in claves:
            valor = fuente.get(clave)
            if valor:
                return valor.strip()
    return ""


def resolver_credenciales(
    env: dict[str, str], archivo: dict[str, str]
) -> tuple[str, list[str]]:
    """Devuelve (token, chat_ids) a partir del entorno y del archivo .env."""
    token = _primero(env, archivo, TOKEN_KEYS)
    crudos = _primero(env, archivo, CHAT_KEYS)
    ids: list[str] = []
    for trozo in crudos.replace(";", ",").split(","):
        trozo = trozo.strip()
        if not trozo:
            continue
        try:
            int(trozo)
        except ValueError as exc:
            raise ValueError(f"chat id inválido: {trozo!r}") from exc
        ids.append(trozo)
    return token, ids


def sanitizar(texto: str, token: str) -> str:
    """Quita el token de cualquier salida que pueda acabar en un log."""
    if token:
        texto = texto.replace(token, "<token>")
    return texto


def escribir_texto_atomico(path: Path, contenido: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporal = path.with_name(path.name + ".tmp")
    temporal.write_text(contenido, encoding="utf-8")
    temporal.replace(path)


def env_file_por_defecto() -> Path:
    return Path(
        os.environ.get("AVISOS_ENV_FILE")
        or os.environ.get("COLAB_NOTIFICAR_ENV_FILE")
        or DEFAULT_ENV_FILE
    )


def api_base_por_defecto() -> str:
    return os.environ.get("TELEGRAM_API_BASE", DEFAULT_API_BASE)


def enviar_mensaje(
    api_base: str,
    token: str,
    chat_id: str,
    texto: str,
    timeout: float,
) -> None:
    url = f"{api_base.rstrip('/')}/bot{token}/sendMessage"
    cuerpo = json.dumps(
        {"chat_id": chat_id, "text": texto, "disable_web_page_preview": True}
    ).encode("utf-8")
    peticion = urllib.request.Request(
        url,
        data=cuerpo,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
        datos = json.loads(respuesta.read().decode("utf-8"))
    if not datos.get("ok"):
        raise RuntimeError(str(datos.get("description") or "respuesta sin ok"))


def avisar_con_reintentos(
    api_base: str,
    token: str,
    chat_id: str,
    texto: str,
    intentos: int,
    espera: float,
    timeout: float,
    salida: TextIO | None = None,
) -> bool:
    destino = salida or sys.stderr
    for numero in range(1, intentos + 1):
        try:
            enviar_mensaje(api_base, token, chat_id, texto, timeout)
            return True
        except Exception as exc:  # noqa: BLE001 - el detalle se sanea abajo
            detalle = sanitizar(f"{type(exc).__name__}: {exc}", token)
            print(
                f"⚠️ Aviso a {chat_id}: intento {numero}/{intentos} falló ({detalle})",
                file=destino,
            )
            if numero < intentos:
                time.sleep(espera)
    return False


def enviar_a_todos(
    api_base: str,
    token: str,
    chat_ids: list[str],
    texto: str,
    intentos: int,
    espera: float,
    timeout: float,
) -> int:
    """Envía a cada destinatario y devuelve cuántos recibieron el aviso."""
    enviados = 0
    for chat_id in chat_ids:
        if avisar_con_reintentos(
            api_base, token, chat_id, texto, intentos, espera, timeout
        ):
            enviados += 1
    return enviados


# ---------------------------------------------------------------- composición
def _tiene_icono(texto: str) -> bool:
    if not texto:
        return False
    primero = texto[0]
    return primero in _ICONOS_INICIALES or ord(primero) >= 0x1F000


def componer(texto: str, categoria: str = "info", origen: str = "") -> str:
    """Arma el mensaje final: icono de categoría (si falta) y marca de origen."""
    cuerpo = (texto or "").strip()
    if not cuerpo:
        raise ValueError("el aviso no puede estar vacío")
    cat = (categoria or "info").strip().lower()
    if cat not in CATEGORIAS:
        raise ValueError(
            f"categoría inválida: {categoria!r} (usa {', '.join(CATEGORIAS)})"
        )
    etiqueta = (origen or "").strip()
    if etiqueta:
        marca = f"[{etiqueta}]"
        # Idempotente: si el texto ya trae la marca al principio (aunque haya un
        # icono delante), no se duplica.
        if marca not in cuerpo[: len(marca) + 24]:
            cuerpo = f"{marca} {cuerpo}"
    if not _tiene_icono(cuerpo):
        cuerpo = f"{CATEGORIAS[cat]} {cuerpo}"
    return cuerpo


def dividir(texto: str, maximo: int = MAX_LARGO) -> list[str]:
    """Trocea un texto largo respetando saltos de línea o espacios."""
    if len(texto) <= maximo:
        return [texto]
    partes: list[str] = []
    resto = texto
    while len(resto) > maximo:
        corte = resto.rfind("\n", 0, maximo)
        if corte < maximo // 2:
            corte = resto.rfind(" ", 0, maximo)
        if corte < maximo // 2:
            corte = maximo
        partes.append(resto[:corte].rstrip())
        resto = resto[corte:].lstrip("\n ")
    if resto:
        partes.append(resto)
    return partes


# ---------------------------------------------------------------- registro
def _registrar(registro: dict, log_path: Path | str | None = None) -> None:
    ruta = Path(
        log_path
        or os.environ.get("AVISOS_LOG")
        or (Path.home() / ".local/state/avisos/avisos.jsonl")
    )
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        linea = json.dumps(registro, ensure_ascii=False) + "\n"
        fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as archivo:
            archivo.write(linea)
    except OSError:
        pass


def avisar(
    texto: str,
    categoria: str = "info",
    origen: str = "",
    *,
    chat_ids: Sequence[str] | None = None,
    env_file: str | os.PathLike | None = None,
    api_base: str | None = None,
    intentos: int = 3,
    espera: float = 2.0,
    timeout: float = 15.0,
    registrar_log: bool = True,
) -> int:
    """Envía un aviso por Telegram y devuelve cuántos chats lo recibieron."""
    mensaje = componer(texto, categoria, origen)
    archivo = leer_env(Path(env_file) if env_file else env_file_por_defecto())
    token, chats = resolver_credenciales(dict(os.environ), archivo)
    if chat_ids is not None:
        chats = [str(c) for c in chat_ids]
    if not token or not chats:
        print("⚠️ avisos: sin token o destinatarios configurados", file=sys.stderr)
        if registrar_log:
            _registrar(
                {
                    "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "origen": origen,
                    "categoria": categoria,
                    "ok": False,
                    "error": "sin token o destinatarios",
                }
            )
        return 0

    base = api_base or api_base_por_defecto()
    partes = dividir(mensaje)
    enviados = 0
    ultimo_error = ""
    for chat_id in chats:
        ok_chat = True
        for numero, parte in enumerate(partes, 1):
            sufijo = f" ({numero}/{len(partes)})" if len(partes) > 1 else ""
            if not avisar_con_reintentos(
                base, token, chat_id, parte + sufijo, intentos, espera, timeout
            ):
                ok_chat = False
                ultimo_error = ultimo_error or f"falló el envío a {chat_id}"
        if ok_chat:
            enviados += 1

    if registrar_log:
        _registrar(
            {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "origen": origen,
                "categoria": categoria,
                "chats": len(chats),
                "enviados": enviados,
                "partes": len(partes),
                "ok": enviados > 0,
                "error": sanitizar(ultimo_error, token),
            }
        )
    return enviados


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="avisar", description="Envía un aviso operativo por Telegram (bot grokV2)."
    )
    parser.add_argument("texto", nargs="*", help="texto del aviso (si se omite, se lee de stdin)")
    parser.add_argument(
        "-c",
        "--categoria",
        default="info",
        choices=sorted(CATEGORIAS),
        help="info (defecto), ok, aviso o error",
    )
    parser.add_argument("-o", "--origen", default="", help="etiqueta corta del origen (p. ej. dsh-web)")
    parser.add_argument("--sin-registro", action="store_true", help="no escribir en el JSONL de avisos")
    args = parser.parse_args(argv)
    texto = " ".join(args.texto).strip() or sys.stdin.read().strip()
    if not texto:
        parser.error("falta el texto del aviso")
    enviados = avisar(
        texto, args.categoria, args.origen, registrar_log=not args.sin_registro
    )
    print(f"enviados={enviados}")
    return 0 if enviados else 1


if __name__ == "__main__":
    raise SystemExit(main())
