"""Registro de handlers de la capa telegram (item 5).

``register_all(dp, deps)`` cablea los módulos de ``handlers/*`` a un
:class:`Dispatcher` de aiogram: cada handler recibe el :class:`BotDeps` como
kwarg de registro (inyección por constructor, sin DI global ni ``settings``).

El orden de registro importa (paridad grok): los ``Command`` de /config, /listas,
/variables y /var se registran ANTES que los flujos genéricos de texto/foto para
que los comandos ganen; los callbacks de confirm/refine/regen/cancel se registran
después de los de config/listas.
"""

from __future__ import annotations

from aiogram import Dispatcher

from grokbot.telegram.deps import BotDeps
from grokbot.telegram.handlers import (
    config_cmd,
    faceswap,
    generation,
    integrate_ref,
    jobs,
    listas_cmd,
    start,
    variables_cmd,
    video,
)

__all__ = ["register_all"]


def register_all(dp: Dispatcher, deps: BotDeps) -> None:
    """Registrar todos los handlers con sus filtros y el deps inyectado."""
    # Orden: comandos de panel/estado primero (no dejan que el texto los capture).
    start.register_start(dp, deps)
    # Menú /config (framework telegram/menu): comandos + callbacks ``cfg:*`` y
    # entradas de texto (semilla, búsqueda de LoRA) antes del texto genérico.
    config_cmd.register_config(dp, deps)
    # Menú /listas (framework telegram/menu): incluye familias y paquetes.
    listas_cmd.register_listas(dp, deps)
    variables_cmd.register_variables(dp, deps)
    # Flujos de generación (texto/foto/reply/video) después de los comandos.
    video.register_video(dp, deps)
    generation.register_generation(dp, deps)
    # /cambiar_source real + callbacks dedicados faceswap:confirm:* (no colisionan
    # con confirm:yes/no de prompts; pool R4 Item 2).
    faceswap.register_faceswap(dp, deps)
    # /cambiar_referencia real (edición con referencia /s; R4 Item 3).
    integrate_ref.register_integrate_ref(dp, deps)
    # Callbacks transaccionales (confirm/refine/regen/cancel).
    jobs.register_jobs(dp, deps)
