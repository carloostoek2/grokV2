"""Callbacks transaccionales: cancel de jobs y decisión de refine (handlers, item 5).

Registrados con :class:`~grokbot.telegram.menu.ActionRouter` (sin lambdas
``startswith`` manuales y con respuesta garantizada una sola vez):

* ``cancel_job[:<job_id>]`` — cancela el job indicado (o el más reciente).
* ``refine_noop`` — placeholder "Refinando…" (no-op).
* ``refine:<token>:yes|no`` — resuelve la decisión del dueño (idempotente).

El gate de owner de refine usa :meth:`ResolveRefineUseCase.owner_of` (token
desconocido O ya resuelto → None), de modo que el copy diferencia
"La confirmación ya se procesó." de "No es tu confirmación.".
"""

from __future__ import annotations

from aiogram import Dispatcher

from grokbot.telegram.deps import BotDeps
from grokbot.telegram.menu import ActionContext, ActionRouter

_CANCEL_HINT = "⏹ Cancelando…"

cancel_job_router = ActionRouter("cancel_job")
refine_noop_router = ActionRouter("refine_noop")
refine_router = ActionRouter("refine")


async def _cancel_job(ctx: ActionContext, job_id: str | None) -> tuple[str, bool]:
    if ctx.deps.job_manager.cancel(ctx.uid, job_id):
        await ctx.answer("Cancelando…")
        if ctx.message is not None and ctx.ui is not None:
            current = ctx.message.text or ctx.message.caption or ""
            text = (
                f"{current}\n\n{_CANCEL_HINT}"
                if current and _CANCEL_HINT not in current
                else (current or _CANCEL_HINT)
            )
            await ctx.ui.edit_text(ctx.message.message_id, text, reply_markup=None)
        return ("Cancelando…", False)
    return ("No hay proceso en curso.", True)


@cancel_job_router.on(None)
async def on_cancel_latest(ctx: ActionContext, _arg: str | None):
    return await _cancel_job(ctx, None)


@cancel_job_router.on("*")
async def on_cancel_by_id(ctx: ActionContext, job_id: str, _arg: str | None):
    return await _cancel_job(ctx, job_id)


@refine_noop_router.on(None)
async def on_refine_noop(ctx: ActionContext, _arg: str | None) -> None:
    return None


@refine_router.on("*")
async def on_refine_decision(ctx: ActionContext, token: str, choice: str | None):
    if choice not in ("yes", "no"):
        return ("Acción inválida.", False)
    owner = ctx.deps.refine_uc.owner_of(token)
    if owner is None:
        return ("La confirmación ya se procesó.", True)
    if owner != ctx.uid:
        return ("No es tu confirmación.", True)
    if choice == "yes":
        ctx.deps.refine_uc.decide(token, ctx.uid, "yes")
        return ("Refinando…", False)
    ctx.deps.refine_uc.decide(token, ctx.uid, "no")
    return ("Listo, imagen final.", False)


def register_jobs(dp: Dispatcher, deps: BotDeps) -> None:
    cancel_job_router.register(dp, deps)
    refine_noop_router.register(dp, deps)
    refine_router.register(dp, deps)


__all__ = [
    "cancel_job_router",
    "refine_noop_router",
    "refine_router",
    "register_jobs",
]
