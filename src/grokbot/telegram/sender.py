"""ResultSender — envía el media de un :class:`ItemResult` y persiste refs (R4).

Reimplementa el fan-out de grok ``process_image_result`` (bot.py:4973-5063),
``_send_comfyui_image/album/video`` (4087-4310) y ``process_video_result``
(5373-5422): URL única → photo, multi-URL → N photos separadas con variante
``{i+1}/{N}``, ComfyUI local 1 → photo (documento si el PNG supera el tope de
``send_photo``) y N → álbum (máx 10; un PNG que no cabe como foto va como
documento, sin recomprimir), video local/remoto
→ ``send_video``. R10: un video remoto que supera el tope único
(``media.MAX_MEDIA_BYTES``) o que la Bot API rechaza se degrada ofreciendo la
URL firmada como camino de recuperación (chat privado del dueño único; paridad
grok bot.py 5402-5407).

Reglas de la capa (SPEC §5.2 / PLAN D1):

* El I/O de media (descargar URL, leer file_paths locales, enviar/editar/borrar)
  vive aquí, nunca en handlers. ``MediaDownloader`` y ``TelegramGateway`` se
  inyectan (0 red en tests, 0 ``unittest.mock``).
* ``generation_refs`` se guarda POST-envío con el ``message_id`` real (álbum →
  ``sent[0]``; multi-URL → índice por foto). ``regen_context`` viaja opaco.
* Errores user-safe (R6): un fallo de descarga/lectura edita el status message y
  devuelve ``None`` (el flujo decide si reintenta/finaliza). Las URLs de
  contenido no se loguean; la de un video no enviable se le muestra al dueño
  único (chat privado), nunca se publica fuera de ese chat.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest

from grokbot.application.events import ItemResult
from grokbot.repositories.base import GenerationRefsRepository
from grokbot.telegram.chat_ui import ChatUI
from grokbot.telegram.downloader import DownloadTooLargeError
from grokbot.telegram.formatters import (
    SENSITIVE_DOWNLOAD_WARNING,
    format_expanded_prompt,
    format_result_caption,
)
from grokbot.domain.user_config import VALID_COMFYUI_MODELS
from grokbot.telegram.keyboards import comfy_result_keyboard, flow_id_from_item, image_regenerate_keyboard
from grokbot.telegram.media import MAX_MEDIA_BYTES, MAX_PHOTO_BYTES
from grokbot.telegram.ports import (
    MediaDownloader,
    OutboundMedia,
    SentMessage,
    TelegramGateway,
)

logger = logging.getLogger(__name__)

# --- Copy de errores de lectura/descarga (grok, user-safe R6/R10) ------------
_ERR_NO_IMAGE = "No se pudo leer la imagen generada."
_ERR_NO_VIDEO = "No se pudo leer el video generado."
_ERR_NO_ALBUM = "No se pudieron leer las imágenes generadas."
_ERR_NO_URL = "Error: el modelo no devolvio ninguna URL. Intenta con otro prompt."
_ERR_VIDEO_REJECTED = (
    "No se pudo enviar el video por Telegram. "
    "Prueba con otro modelo o una duración/resolución menor."
)
_ERR_IMAGE_REJECTED = (
    "No se pudo enviar la imagen por Telegram. Intenta de nuevo."
)
_GENERIC_DOWNLOAD_ERROR = "No se pudo descargar el archivo. Intenta de nuevo más tarde."

_COMFYUI_FILENAME = "comfyui.png"
_GENERATED_FILENAME = "generated.png"
_GENERATED_VIDEO_FILENAME = "generated.mp4"


def _owner_uid(item: ItemResult, owner_uid: int | None) -> int | None:
    """Dueño de la generación para persistir en el ref (R8).

    Prioriza el ``owner_uid`` explícito que hiloan los presenters (el user que
    corrió el flujo); si un call site no lo pasa, cae al ``user_id`` que
    ``generate_image`` estampa en TODO ``regen_context`` de imagen (nunca
    fail-open en producción).
    """
    if owner_uid is not None:
        return int(owner_uid)
    ctx = item.regen_context or {}
    uid = ctx.get("user_id")
    return int(uid) if uid is not None else None


@dataclass(frozen=True)
class SentItem:
    """Lo que se envió para un ítem: mensajes + forma (single/álbum/video)."""

    primary: SentMessage
    sent: tuple[SentMessage, ...]
    is_album: bool = False
    kind: str = "image"  # "image" | "album" | "video"


def is_album_item(item: ItemResult) -> bool:
    """True cuando el resultado es un álbum (ComfyUI local con N>1 imágenes).

    Las URLs múltiples NO son álbum (grok las envía como N photos separadas).
    """
    meta = item.result.meta or {}
    paths = meta.get("file_paths") or ([item.result.file_path] if item.result.file_path else [])
    return len(paths) > 1


def caption_model_from_request(item: ItemResult) -> dict | None:
    """Build caption metadata from ``ItemResult.result.meta`` and ``item.request``.

    For ComfyUI results, prefers the actually executed ``flow_id`` from
    ``meta`` over the requested ``params["model"]`` (handling GPU profile and
    no-source fallbacks), and carries ``flow_name``, ``model_name``, ``loras``,
    ``seed``, and ``seed_mode``. Returns ``None`` for non-ComfyUI results
    (their callers supply ``model_display(cfg)``).
    """
    req = item.request
    result = item.result
    meta = result.meta or {}
    is_comfy = (
        (req is not None and req.provider == "comfyui")
        or result.provider == "comfyui"
    )
    if not is_comfy:
        return None
    params = (req.params or {}) if req is not None else {}
    flow_id = meta.get("flow_id") or params.get("model")
    flow_name = meta.get("flow_name")
    if flow_id is None and not flow_name:
        return None
    info: dict = {}
    if flow_id is not None:
        info["comfyui_model"] = flow_id
    if isinstance(flow_name, str) and flow_name:
        info["flow_name"] = flow_name
    model_name = meta.get("model_name")
    if isinstance(model_name, str) and model_name:
        info["model_name"] = model_name
    if "loras" in meta:
        info["loras"] = meta["loras"]
    seed = meta.get("seed")
    if type(seed) is int:
        info["seed"] = seed
        seed_mode = meta.get("seed_mode") or params.get("seed_mode")
        if isinstance(seed_mode, str) and seed_mode:
            info["seed_mode"] = seed_mode
    return info


def _resolve_caption_model(item: ItemResult, caption_model: dict | None) -> dict | None:
    """Merge runtime ComfyUI metadata over any caller-provided caption dict."""
    from_item = caption_model_from_request(item)
    if from_item is None:
        return caption_model
    if caption_model is None:
        return from_item
    return {**caption_model, **from_item}


class ResultSender:
    """Envía resultados (fan-out URL/local/video/álbum) y guarda refs post-send."""

    def __init__(
        self,
        *,
        gateway: TelegramGateway,
        downloader: MediaDownloader,
        refs: GenerationRefsRepository,
        chain_memory=None,
    ) -> None:
        self._gateway = gateway
        self._downloader = downloader
        self._refs = refs
        self._chain = chain_memory

    # ------------------------------------------------------------------ image
    async def send_image(
        self,
        ui: ChatUI,
        item: ItemResult,
        prefix: str,
        *,
        status_id: int | None = None,
        delete_status: bool = True,
        caption_model: dict | None = None,
        caption_prompt: bool = False,
        reply_markup=None,
        save_ref: bool = True,
        owner_uid: int | None = None,
        reply_to: int | None = None,
    ) -> SentItem | None:
        """Enviar el resultado de IMAGEN del ítem (single/álbum/multi-URL).

        Devuelve ``None`` cuando no se pudo enviar nada (el status ya refleja el
        error user-safe). ``status_id``/``delete_status`` controlan el status del
        flujo (paridad grok: batch edita, single borra). ``owner_uid`` (R8) es el
        user que corrió el flujo; se persiste en el ref para scopear Regenerar.
        ``reply_to`` (message_id del invocador) hace que la foto/álbum responda al
        mensaje que la pidió (paridad grok ``reply_to_message_id=message.message_id``).
        """
        result = item.result
        meta = result.meta or {}
        elapsed = meta.get("elapsed_sec")
        allowlist = meta.get("download_allowlist")
        caption_model = _resolve_caption_model(item, caption_model)
        owner = _owner_uid(item, owner_uid)

        # Rama local (ComfyUI): 1 → photo, N → álbum.
        paths = meta.get("file_paths") or ([result.file_path] if result.file_path else [])
        if paths:
            return await self._send_local_images(
                ui, item, prefix, paths,
                status_id=status_id, delete_status=delete_status,
                caption_model=caption_model, caption_prompt=caption_prompt,
                reply_markup=reply_markup, save_ref=save_ref,
                owner_uid=owner, reply_to=reply_to,
            )

        urls = meta.get("urls") or ([result.remote_url] if result.remote_url else [])
        urls = [u for u in urls if u]
        if not urls:
            if status_id is not None:
                await ui.edit_text(status_id, _ERR_NO_URL, reply_markup=None)
            return None

        if len(urls) == 1:
            data = await self._download(ui, urls[0], allowlist=allowlist, status_id=status_id)
            if data is None:
                return None
            caption = format_result_caption(
                prefix, elapsed, model=caption_model,
                prompt=item.prompt if caption_prompt else None,
            )
            kb = image_regenerate_keyboard() if reply_markup is None else reply_markup
            sent = await ui.send_photo(
                data, filename=_GENERATED_FILENAME, caption=caption, reply_markup=kb,
                reply_to_message_id=reply_to,
            )
            if save_ref:
                self._save_image_ref(ui.chat_id, sent, meta, item, index=meta.get("index", 0), owner_uid=owner)
            if delete_status and status_id is not None:
                await ui.delete(status_id)
            return SentItem(primary=sent, sent=(sent,), kind="image")

        # Multi-URL → N photos separadas con variante i/N (nunca álbum).
        sent_all: list[SentMessage] = []
        for i, url in enumerate(urls):
            data = await self._download(ui, url, allowlist=allowlist, status_id=status_id)
            if data is None:
                break
            caption = format_result_caption(
                prefix, elapsed, variant=f"{i + 1}/{len(urls)}",
                model=caption_model, prompt=item.prompt if caption_prompt else None,
            )
            kb = image_regenerate_keyboard() if reply_markup is None else reply_markup
            sent = await ui.send_photo(
                data, filename=_GENERATED_FILENAME, caption=caption, reply_markup=kb,
                reply_to_message_id=reply_to,
            )
            sent_all.append(sent)
            if save_ref:
                self._save_image_ref(ui.chat_id, sent, meta, item, index=i, owner_uid=owner)
        if not sent_all:
            return None
        if delete_status and status_id is not None:
            await ui.delete(status_id)
        return SentItem(primary=sent_all[0], sent=tuple(sent_all), kind="image")

    # ------------------------------------------------------------------ video
    async def send_video(
        self,
        ui: ChatUI,
        item: ItemResult,
        prefix: str,
        *,
        status_id: int | None = None,
        delete_status: bool = True,
        caption_model: dict | None = None,
        owner_uid: int | None = None,
        reply_to: int | None = None,
    ) -> SentItem | None:
        """Enviar el resultado de VIDEO (local ComfyUI o URL remota).

        Video remoto > tope de Telegram → fallback de texto con la URL y el
        warning (grok bot.py 5402-5407); nunca se reenvía por otro medio.
        ``owner_uid`` (R8): user que corrió el flujo, persistido en el ref.
        ``reply_to`` (message_id del invocador) hace que el video responda al
        mensaje que lo pidió (decisión grokV2: imagen y video responden).
        """
        result = item.result
        meta = result.meta or {}
        elapsed = meta.get("elapsed_sec")
        caption_model = _resolve_caption_model(item, caption_model)
        owner = _owner_uid(item, owner_uid)

        paths = meta.get("file_paths") or ([result.file_path] if result.file_path else [])
        if paths:
            data = self._read_local(paths[0])
            if data is None:
                if status_id is not None:
                    await ui.edit_text(status_id, _ERR_NO_VIDEO, reply_markup=None)
                return None
            caption = format_result_caption(
                prefix, elapsed, model=caption_model,
                prompt=item.prompt if meta.get("caption_prompt") else None,
            )
            try:
                sent = await ui.send_video(
                    data, filename=_GENERATED_VIDEO_FILENAME,
                    caption=caption, reply_markup=image_regenerate_keyboard(),
                    reply_to_message_id=reply_to,
                )
            except TelegramBadRequest:
                # C9c/R10: Telegram rechaza el video local (códec/formato o >
                # MAX_MEDIA_BYTES) → degradar user-safe, sin exponer path.
                await self._degrade_video_rejected(ui, status_id)
                return None
            if item.regen_context is not None:
                self._refs.save(
                    ui.chat_id, sent.message_id,
                    provider="comfyui", kind="video",
                    prompt=item.prompt, regen=item.regen_context,
                    owner_uid=owner,
                )
            if delete_status and status_id is not None:
                await ui.delete(status_id)
            return SentItem(primary=sent, sent=(sent,), kind="video")

        url = result.remote_url or (meta.get("urls") or [None])[0]
        if not url:
            if status_id is not None:
                await ui.edit_text(status_id, "Error: el modelo no devolvió URL de video. Intenta con otro prompt.", reply_markup=None)
            return None

        caption = format_result_caption(prefix, elapsed, model=caption_model)
        try:
            data = await self._downloader.download(
                url, allowlist=meta.get("download_allowlist")
            )
        except DownloadTooLargeError:
            # R10: el video supera MAX_MEDIA_BYTES → Telegram no lo acepta. La
            # URL firmada es el camino de recuperación (chat privado del dueño);
            # no se descarga el cuerpo del archivo.
            await self._offer_remote_video_link(
                ui, url, status_id=status_id,
                reason="El video es demasiado grande para Telegram.",
            )
            return None
        except Exception as exc:  # noqa: BLE001 — errores de descarga user-safe
            message = getattr(exc, "user_message", None) or _GENERIC_DOWNLOAD_ERROR
            if status_id is not None:
                await ui.edit_text(status_id, str(message), reply_markup=None)
            return None
        if len(data) > MAX_MEDIA_BYTES:
            # Invariante con AiohttpMediaDownloader (corta con la misma cota);
            # cubre downloaders que no la apliquen. Misma URL de recuperación.
            await self._offer_remote_video_link(
                ui, url, status_id=status_id,
                reason="El video es demasiado grande para Telegram.",
            )
            return None

        try:
            sent = await ui.send_video(
                data, filename=_GENERATED_VIDEO_FILENAME, caption=caption,
                reply_to_message_id=reply_to,
            )
        except TelegramBadRequest:
            # R10: la Bot API rechaza el envío (códec/duración) pese a estar bajo
            # el tope → la URL firmada sigue siendo el camino de recuperación.
            await self._offer_remote_video_link(
                ui, url, status_id=status_id,
                reason="No se pudo enviar el video por Telegram.",
            )
            return None
        if delete_status and status_id is not None:
            await ui.delete(status_id)
        return SentItem(primary=sent, sent=(sent,), kind="video")

    # --------------------------------------------------------------- helpers
    async def _send_local_images(
        self,
        ui: ChatUI,
        item: ItemResult,
        prefix: str,
        paths: list[str],
        *,
        status_id: int | None,
        delete_status: bool,
        caption_model: dict | None,
        caption_prompt: bool,
        reply_markup,
        save_ref: bool,
        owner_uid: int | None,
        reply_to: int | None = None,
    ) -> SentItem | None:
        meta = item.result.meta or {}
        elapsed = meta.get("elapsed_sec")
        seed = meta.get("seed")
        if type(seed) is int and caption_model is None:
            prefix = f"{prefix} • Semilla: {seed}"

        if len(paths) == 1:
            data = self._read_local(paths[0])
            if data is None:
                if status_id is not None:
                    await ui.edit_text(status_id, _ERR_NO_IMAGE, reply_markup=None)
                return None
            caption = format_result_caption(
                prefix, elapsed, model=caption_model,
                prompt=item.prompt if caption_prompt else None,
            )
            flow_id = flow_id_from_item(item)
            if reply_markup is None and flow_id in VALID_COMFYUI_MODELS:
                kb = comfy_result_keyboard(flow_id)
            else:
                kb = image_regenerate_keyboard() if reply_markup is None else reply_markup
            if len(data) > MAX_MEDIA_BYTES:
                # sendDocument comparte el tope de 50 MiB; no intentar el upload.
                await self._degrade_image_rejected(ui, status_id)
                return None
            try:
                sent = await self._deliver_local_image(
                    ui, data, filename=_COMFYUI_FILENAME, caption=caption,
                    reply_markup=kb, reply_to=reply_to,
                )
            except TelegramBadRequest:
                # Igual que el video local: no dejar el status en «generando».
                await self._degrade_image_rejected(ui, status_id)
                return None
            if (
                self._chain is not None
                and owner_uid is not None
                and flow_id in VALID_COMFYUI_MODELS
            ):
                self._chain.remember(
                    owner_uid, path=paths[0], flow_id=flow_id, prompt=item.prompt,
                )
            if save_ref:
                self._refs.save(
                    ui.chat_id, sent.message_id,
                    provider="comfyui", kind="image",
                    prompt=item.prompt, regen=item.regen_context,
                    owner_uid=owner_uid,
                )
            if delete_status and status_id is not None:
                await ui.delete(status_id)
            await self._send_expanded_prompt(ui, meta, sent.message_id)
            return SentItem(primary=sent, sent=(sent,), kind="image")

        chunks: list[tuple[int, bytes]] = []
        for i, path in enumerate(paths[:10]):
            data = self._read_local(path)
            if data is None:
                continue
            chunks.append((i, data))
        if not chunks:
            if status_id is not None:
                await ui.edit_text(status_id, _ERR_NO_ALBUM, reply_markup=None)
            return None
        if any(len(data) > MAX_MEDIA_BYTES for _, data in chunks):
            await self._degrade_image_rejected(ui, status_id)
            return None

        def _album_caption(index: int) -> str | None:
            if index != 0:
                return None
            return format_result_caption(
                prefix, elapsed, model=caption_model,
                prompt=item.prompt if caption_prompt else None,
            )

        try:
            # Álbum de fotos solo si todas caben en sendPhoto. Si alguna lo
            # supera, cada archivo va suelto (foto o documento) sin recomprimir:
            # un media group no admite documentos.
            if any(len(data) > MAX_PHOTO_BYTES for _, data in chunks):
                sent_group = []
                for i, data in chunks:
                    sent_group.append(
                        await self._deliver_local_image(
                            ui, data, filename=f"comfyui_{i}.png",
                            caption=_album_caption(i), reply_markup=None,
                            reply_to=reply_to,
                        )
                    )
            else:
                media: list[OutboundMedia] = [
                    OutboundMedia(
                        media=data, filename=f"comfyui_{i}.png",
                        caption=_album_caption(i), kind="photo",
                    )
                    for i, data in chunks
                ]
                sent_group = await ui.send_media_group(
                    media, reply_to_message_id=reply_to
                )
        except TelegramBadRequest:
            await self._degrade_image_rejected(ui, status_id)
            return None
        if save_ref and sent_group:
            self._refs.save(
                ui.chat_id, sent_group[0].message_id,
                provider="comfyui", kind="image",
                prompt=item.prompt, regen=item.regen_context,
                owner_uid=owner_uid,
            )
        if delete_status and status_id is not None:
            await ui.delete(status_id)
        await self._send_expanded_prompt(ui, meta, sent_group[0].message_id)
        return SentItem(
            primary=sent_group[0], sent=tuple(sent_group), is_album=True, kind="album"
        )

    async def _send_expanded_prompt(
        self,
        ui: ChatUI,
        meta: dict,
        reply_to_message_id: int,
    ) -> None:
        """Send the PE-rewritten prompt as its own message(s).

        Own messages (4096) because the photo caption (1024) would truncate it.
        This is informational: the image is already out, so any Telegram
        delivery failure is logged and never reverts the send. The prompt
        itself is never logged.
        """
        prompt = meta.get("expanded_prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            return
        for index, chunk in enumerate(format_expanded_prompt(prompt)):
            try:
                await ui.send_text(
                    chunk,
                    reply_to_message_id=reply_to_message_id if index == 0 else None,
                )
            except TelegramAPIError:
                logger.warning("expanded prompt delivery failed; continuing")
                return

    async def _deliver_local_image(
        self,
        ui: ChatUI,
        data: bytes,
        *,
        filename: str,
        caption: str | None,
        reply_markup,
        reply_to: int | None,
    ) -> SentMessage:
        """Foto si cabe en sendPhoto; si no, el mismo PNG como documento.

        No reescala ni convierte a JPEG: el tope de foto es de la Bot API, no
        del archivo. El caller ya rechazó lo que supera ``MAX_MEDIA_BYTES``.
        """
        if len(data) > MAX_PHOTO_BYTES:
            return await ui.send_document(
                data, filename=filename, caption=caption, reply_markup=reply_markup,
                reply_to_message_id=reply_to,
            )
        return await ui.send_photo(
            data, filename=filename, caption=caption, reply_markup=reply_markup,
            reply_to_message_id=reply_to,
        )

    async def _degrade_image_rejected(self, ui: ChatUI, status_id: int | None) -> None:
        """Sustituye el status «generando» por un error user-safe (tú).

        Sin status, manda el mismo texto: el usuario no se queda sin respuesta.
        """
        if status_id is not None:
            await ui.edit_text(status_id, _ERR_IMAGE_REJECTED, reply_markup=None)
        else:
            await ui.send_text(_ERR_IMAGE_REJECTED)

    async def _degrade_video_rejected(self, ui: ChatUI, status_id: int | None) -> None:
        """Degrada un video LOCAL no enviable: edita status o manda texto user-safe.

        Sin URL: un video local de ComfyUI no tiene link de recuperación (C9c).
        """
        if status_id is not None:
            await ui.edit_text(status_id, _ERR_VIDEO_REJECTED, reply_markup=None)
        else:
            await ui.send_text(_ERR_VIDEO_REJECTED)

    async def _offer_remote_video_link(
        self,
        ui: ChatUI,
        url: str,
        *,
        reason: str,
        status_id: int | None,
    ) -> None:
        """Degrada un video REMOTO no enviable ofreciendo la URL de recuperación.

        Chat privado del dueño único (R10, paridad grok): la URL firmada es el
        camino para descargar un video que Telegram no acepta (supera el tope o
        la API lo rechaza). ``reason`` es el encabezado user-safe y se compone
        con el enlace + el warning; nunca se loguea la URL.
        """
        text = f"{reason}\nDescárgalo aquí:\n{url}{SENSITIVE_DOWNLOAD_WARNING}"
        if status_id is not None:
            await ui.edit_text(status_id, text, reply_markup=None)
        else:
            await ui.send_text(text)

    @staticmethod
    def _read_local(path: str) -> bytes | None:
        try:
            with open(path, "rb") as f:
                return f.read()
        except (OSError, TypeError):
            return None

    async def _download(
        self,
        ui: ChatUI,
        url: str,
        *,
        allowlist: str | None,
        status_id: int | None,
    ) -> bytes | None:
        """Descarga URL → bytes; error user-safe al status. Nunca loguea URL."""
        try:
            return await self._downloader.download(url, allowlist=allowlist)
        except Exception as exc:  # noqa: BLE001 — todos los errores son user-safe
            message = getattr(exc, "user_message", None) or _GENERIC_DOWNLOAD_ERROR
            if status_id is not None:
                await ui.edit_text(status_id, str(message), reply_markup=None)
            return None

    def _save_image_ref(
        self,
        chat_id: int,
        sent: SentMessage,
        meta: dict,
        item: ItemResult,
        *,
        index: int,
        owner_uid: int | None = None,
    ) -> None:
        """Persiste generation_ref POST-envío (single: índice 0; multi: i)."""
        kie_task_id = meta.get("task_id") if meta.get("provider") == "kie" else None
        if kie_task_id is not None:
            provider = meta.get("provider", "kie")
        else:
            regen = item.regen_context or {}
            provider = regen.get("provider", "unknown")
        self._refs.save(
            chat_id,
            sent.message_id,
            kie_task_id=kie_task_id,
            kie_index=index,
            provider=provider,
            kind="image",
            prompt=item.prompt,
            regen=item.regen_context,
            owner_uid=owner_uid,
        )


__all__ = ["ResultSender", "SentItem", "is_album_item", "caption_model_from_request"]
