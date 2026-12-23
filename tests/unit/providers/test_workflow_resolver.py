"""workflows.resolver tests: flujo por id (get_flow) + render de prompt/seeds."""

from __future__ import annotations

import json
import logging

import pytest

from grokbot.domain.generation import MediaType
from grokbot.providers.comfyui.workflows import resolver as resolver_mod
from grokbot.providers.comfyui.workflows.resolver import (
    Flow,
    configure_workflow_source,
    flows,
    get_flow,
    patchable_seed_nodes,
    render,
    reset_workflow_source,
    steps_for_loras,
)


def test_patchable_seed_nodes_accepts_seed_and_noise_seed():
    """``seed`` (KSampler) y ``noise_seed`` (RandomNoise/KSamplerAdvanced) valen."""
    flow = Flow(
        id="custom",
        name="Custom",
        file="custom.json",
        graph={
            "1": {"class_type": "KSampler", "inputs": {"seed": 0}},
            "2": {"class_type": "KSamplerAdvanced", "inputs": {"noise_seed": 0}},
            "3": {"class_type": "KSampler", "inputs": {"seed": ["1", 0]}},
        },
        media_type=MediaType.IMAGE,
        seed_nodes=("1", "2", "3", "9"),
    )

    assert patchable_seed_nodes(flow) == ("1", "2")


def test_render_patches_noise_seed_on_random_noise():
    flow = Flow(
        id="custom",
        name="Custom",
        file="custom.json",
        graph={
            "6": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"prompt": ""}},
            "10": {"class_type": "RandomNoise", "inputs": {"noise_seed": 42}},
        },
        media_type=MediaType.VIDEO,
        positive_node="6",
        positive_input="prompt",
        seed_nodes=("10",),
    )

    graph = render(flow, "un vídeo", lambda: 7777)

    assert graph["10"]["inputs"]["noise_seed"] == 7777
    assert graph["6"]["inputs"]["prompt"] == "un vídeo"
    assert flow.graph["10"]["inputs"]["noise_seed"] == 42


def test_get_flow_minimax_h3_i2v_meta_and_steps():
    """El flujo de video no hornea turbo: el stack de LoRAs fija 4 u 8 pasos."""
    flow = get_flow("minimax_h3_i2v")
    assert flow is not None
    assert flow.name == "MiniMax H3 Video"
    assert flow.media_type is MediaType.VIDEO
    assert flow.positive_node == "105:104"
    assert flow.positive_input == "prompt"
    assert flow.seed_nodes == ("105:15",)
    assert flow.save_nodes == ("92",)
    assert flow.supports_source is True
    assert flow.requires_source is True
    assert flow.source_node == "114"
    assert flow.source_input == "image"
    assert flow.steps_node == "105:124"
    assert dict(flow.lora_steps) == {
        "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors": 4,
        "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors": 8,
    }
    # El LoRA turbo ya no está horneado: el sampler cuelga del UNET base.
    assert flow.graph["105:16"]["inputs"]["model"] == ["105:6", 0]
    assert flow.graph["105:9"]["inputs"]["model"] == ["105:6", 0]
    assert flow.graph["105:9"]["inputs"]["steps"] == ["105:124", 0]
    assert not any(
        node.get("class_type") == "LoraLoaderModelOnly"
        for node in flow.graph.values()
    )


def test_steps_for_loras_matches_the_turbo_lora_in_the_stack():
    flow = get_flow("minimax_h3_i2v")
    assert flow is not None

    assert steps_for_loras(flow, ("style.safetensors",)) is None
    assert (
        steps_for_loras(
            flow,
            (
                "style.safetensors",
                "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
            ),
        )
        == 4
    )
    assert (
        steps_for_loras(
            flow, ("minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",)
        )
        == 8
    )
    # Un flujo sin ``lora_steps`` nunca ajusta pasos.
    plain = get_flow("agil_solo")
    assert plain is not None
    assert steps_for_loras(plain, ("style.safetensors",)) is None


def test_render_writes_the_requested_steps_into_the_steps_node():
    flow = get_flow("minimax_h3_i2v")
    assert flow is not None

    graph = render(flow, "un vídeo", lambda: 7, steps=8)

    assert graph["105:124"]["inputs"]["value"] == 8
    # Sin ``steps`` se conserva el default del template (20 = modelo base).
    assert render(flow, "un vídeo", lambda: 7)["105:124"]["inputs"]["value"] == 20
    assert flow.graph["105:124"]["inputs"]["value"] == 20


def test_get_flow_agil_solo_edit_returns_flow():
    flow = get_flow("agil_solo_edit")
    assert flow is not None
    assert flow.name == "Ágil Solo Edit"
    assert flow.media_type is MediaType.IMAGE
    assert flow.supports_source is True
    assert flow.requires_source is True
    assert flow.source_node == "1"
    assert flow.source_input == "image"
    assert flow.positive_node == "8"
    assert flow.positive_input == "prompt"
    assert flow.seed_nodes == ("13",)
    assert flow.save_nodes == ("15",)


def test_get_flow_ohwx_krea2_is_t2i_without_baked_trigger():
    """Identity LoRA clone of grok_style. Trigger stays in the user prompt."""
    flow = get_flow("ohwx_krea2")
    assert flow is not None
    assert flow.name == "Ohwx"
    assert flow.media_type is MediaType.IMAGE
    assert flow.supports_source is False
    assert flow.requires_source is False
    assert flow.positive_node == "4"
    assert flow.graph["4"]["inputs"]["text"] == ""
    assert flow.graph["100"]["class_type"] == "LoraLoader"
    assert flow.graph["100"]["inputs"]["lora_name"] == "ohwx_krea2.safetensors"
    assert flow.graph["100"]["inputs"]["strength_model"] == 1.0
    assert flow.graph["100"]["inputs"]["strength_clip"] == 1.0
    assert "ohwx woman" not in flow.graph["4"]["inputs"]["text"]


def test_flows_returns_registered_flows():
    ids = {f.id for f in flows()}
    assert ids == {
        "agil_solo",
        "agil_solo_edit",
        "agil_general_edit",
        "agil_edit_nsfw",
        "agil_solo_hq",
        "agil_moody",
        "agil_moody_edit",
        "agil_moody_hq",
        "agil_edit_hq",
        "donut_face",
        "wan_i2v",
        "qwen21_t2i",
        "flux1_dev_t2i",
        "face_detail_impact",
        "instantid_sdxl",
        "ohwx_krea2",
        "ohwx_edit",
        "agil_edit_qwen",
        "qwen2512_t2i",
        "minimax_h3_i2v",
        "minimax_h3_image",
        "minimax_h3_t2i",
    }


def test_krea2_model_files_are_shared_fp8_across_flows():
    """Todo flujo Krea comparte el mismo UNET/TE/VAE fp8.

    El objetivo es que cambiar de flujo no obligue a ComfyUI a recargar otra
    copia del mismo modelo: un solo ``krea2_turbo_fp8_scaled`` y un solo
    ``qwen3vl_4b_fp8_scaled``. Un flujo que se salga del set lo detecta este
    test antes de duplicar pesos en el box.
    """
    turbo_flows = set()
    for flow in flows():
        unets = {
            node["inputs"]["unet_name"]
            for node in flow.graph.values()
            if isinstance(node, dict)
            and node.get("class_type") == "UNETLoader"
            and "krea2_turbo" in node["inputs"].get("unet_name", "")
        }
        if not unets:
            continue
        assert unets == {"krea2_turbo_fp8_scaled.safetensors"}, flow.id
        turbo_flows.add(flow.id)

    assert turbo_flows == {
        "agil_solo",
        "agil_solo_edit",
        "agil_general_edit",
        "agil_solo_hq",
        "ohwx_krea2",
        "ohwx_edit",
        "donut_face",
    }

    encoders = {
        flow.id: node["inputs"]["clip_name"]
        for flow in flows()
        for node in flow.graph.values()
        if isinstance(node, dict)
        and node.get("class_type") == "CLIPLoader"
        and "qwen3vl_4b" in node["inputs"].get("clip_name", "")
    }
    # Los flujos Moody usan su propio UNET pero comparten el mismo TE Krea.
    for flujo in turbo_flows | {"agil_moody", "agil_moody_hq"}:
        assert encoders[flujo] == "qwen3vl_4b_fp8_scaled.safetensors", flujo


def test_get_flow_donut_face():
    flow = get_flow("donut_face")
    assert flow is not None
    assert flow.name == "Donut Face"
    assert flow.media_type is MediaType.IMAGE
    # El prompt va a un Wildcard Processor (input "prompt"), no a CLIPTextEncode.
    assert flow.positive_node == "56"
    assert flow.positive_input == "prompt"
    assert flow.save_nodes == ("914",)


def test_render_donut_face_patches_prompt_input_and_seed():
    flow = get_flow("donut_face")
    graph = render(flow, "una chica sonriendo en un espejo", lambda: 12345)
    assert graph["56"]["inputs"]["prompt"] == "una chica sonriendo en un espejo"
    assert graph["195"]["inputs"]["seed"] == 12345
    # Ni el _meta de nodo (title del export) ni el top-level viajan al grafo.
    assert "_meta" not in graph
    assert all("_meta" not in node for node in graph.values())
    # La plantilla cacheada no se muta.
    assert flow.graph["56"]["inputs"]["prompt"].startswith("hourglass")


def test_get_flow_unknown_is_none():
    # Combos legacy / no existentes ya no resuelven a ninguna plantilla.
    for unknown in ("qwen", "qwen_aio", "minimax_i2v", "krea2", "realvisxl", "agil_wan_i2v"):
        assert get_flow(unknown) is None


def test_render_patches_prompt_and_seeds_without_mutating_template():
    flow = get_flow("ohwx_krea2")
    seed_values = iter([111, 222])

    graph = render(flow, "un gato rojo", lambda: next(seed_values))

    assert graph["4"]["inputs"]["text"] == "un gato rojo"
    assert graph["1"]["inputs"]["seed"] == 111
    assert graph["17"]["inputs"]["seed"] == 222
    # ``_meta`` nunca viaja en el grafo que se encola a ComfyUI.
    assert "_meta" not in graph
    # El template cacheado queda intacto.
    assert flow.graph["4"]["inputs"]["text"] == ""
    assert flow.graph["1"]["inputs"]["seed"] == 0


def test_get_flow_agil_solo():
    flow = get_flow("agil_solo")
    assert flow is not None
    assert flow.name == "Ágil solo"
    assert flow.media_type is MediaType.IMAGE
    assert flow.positive_node == "5"
    assert flow.seed_nodes == ("8",)
    assert flow.save_nodes == ("10",)
    assert flow.supports_source is False
    # Variante base: sin LoRA (no existe el nodo LoraLoader "4").
    assert "4" not in flow.graph
    assert not any(
        isinstance(n, dict) and n.get("class_type") == "LoraLoader"
        for n in flow.graph.values()
    )


def test_render_agil_solo_patches_prompt_and_seed():
    flow = get_flow("agil_solo")
    graph = render(flow, "un paisaje al atardecer", lambda: 12345)
    assert graph["5"]["inputs"]["text"] == "un paisaje al atardecer"
    assert graph["8"]["inputs"]["seed"] == 12345
    # Resolución FIJA 896x1600, sin ResolutionSelector.
    assert graph["7"]["inputs"]["width"] == 896
    assert graph["7"]["inputs"]["height"] == 1600
    # ``_meta`` nunca viaja en el grafo que se encola a ComfyUI.
    assert "_meta" not in graph
    assert all("_meta" not in node for node in graph.values())
    # La plantilla cacheada no se muta.
    assert flow.graph["5"]["inputs"]["text"] == ""
    assert flow.graph["8"]["inputs"]["seed"] == 0


def test_get_flow_agil_moody_matches_platform_graph():
    """Ágil Moody must mirror the Vast UI Moody workflow (not the old minimal KSampler)."""
    flow = get_flow("agil_moody")
    assert flow is not None
    assert flow.name == "Ágil Moody"
    assert flow.media_type is MediaType.IMAGE
    assert flow.positive_node == "627"
    assert flow.seed_nodes == ("851",)
    assert flow.save_nodes == ("732",)
    assert flow.supports_source is False
    g = flow.graph
    assert g["761"]["class_type"] == "UNETLoader"
    assert g["761"]["inputs"]["unet_name"] == (
        "Moody-Krea-Mix-v4.1G_00001__clean_nvfp4.safetensors"
    )
    assert g["599"]["class_type"] == "KSamplerAdvanced"
    assert g["599"]["inputs"]["sampler_name"] == "euler_ancestral"
    assert g["599"]["inputs"]["scheduler"] == "beta"
    assert g["599"]["inputs"]["steps"] == 8
    assert g["599"]["inputs"]["cfg"] == 1.0
    assert g["763"]["class_type"] == "ConditioningZeroOut"
    assert g["857"]["class_type"] == "ResolutionSelector"
    assert g["857"]["inputs"]["aspect_ratio"] == "9:16 (Portrait Widescreen)"
    assert g["857"]["inputs"]["megapixels"] == 1.4
    assert g["857"]["inputs"]["multiple"] == 32
    assert g["851"]["class_type"] == "SeedNode"
    assert g["698"]["inputs"]["width"] == ["857", 0]
    assert g["698"]["inputs"]["height"] == ["857", 1]
    # UI LoRA is bypassed; bot graph must not include it.
    assert not any(
        isinstance(n, dict) and n.get("class_type") == "LoraLoaderModelOnly"
        for n in g.values()
    )


def test_render_agil_moody_patches_prompt_and_seednode():
    flow = get_flow("agil_moody")
    graph = render(flow, "retrato moody", lambda: 4242)
    assert graph["627"]["inputs"]["text"] == "retrato moody"
    assert graph["851"]["inputs"]["seed"] == 4242
    assert graph["599"]["inputs"]["noise_seed"] == ["851", 0]
    assert graph["732"]["inputs"]["filename_prefix"] == "grokbot/comfyui"
    assert "_meta" not in graph
    assert all("_meta" not in node for node in graph.values())
    assert flow.graph["627"]["inputs"]["text"] == ""
    assert flow.graph["851"]["inputs"]["seed"] == 0


# ---------------------------------------------------------------------------
# Remote workflow source (Vast SSH / injected fetch) + embed fallback
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_workflow_source_after_each():
    """Keep remote config from leaking across tests."""
    yield
    reset_workflow_source()
    resolver_mod._remote_cache.clear()


def _minimal_agil_moody_payload(*, unet_name: str = "REMOTE_UNET.safetensors") -> dict:
    """Small API-format graph compatible with agil_moody _meta (prompt/seed/save)."""
    return {
        "_meta": {
            "id": "agil_moody",
            "name": "Ágil Moody",
            "media_type": "image",
            "positive_node": "627",
            "seed_nodes": ["851"],
            "save_nodes": ["732"],
            "supports_source": False,
        },
        "627": {"inputs": {"text": "", "clip": ["x", 0]}, "class_type": "CLIPTextEncode"},
        "851": {"inputs": {"seed": 0}, "class_type": "SeedNode"},
        "732": {
            "inputs": {"filename_prefix": "grokbot/comfyui", "images": ["y", 0]},
            "class_type": "SaveImage",
        },
        "761": {
            "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
            "class_type": "UNETLoader",
        },
    }


def test_remote_load_uses_injected_fetch_and_sets_origin():
    payload = _minimal_agil_moody_payload()
    calls = {"n": 0}

    def fetch(flow_id: str) -> str | None:
        calls["n"] += 1
        assert flow_id == "agil_moody"
        return json.dumps(payload)

    configure_workflow_source(
        source="remote",
        host="vast.example",
        workflows_dir="/workspace/ComfyUI/user/default/api_workflows",
        cache_ttl=60,
        fetch=fetch,
    )
    flow = get_flow("agil_moody")
    assert flow is not None
    assert flow.origin == "remote"
    assert flow.graph["761"]["inputs"]["unet_name"] == "REMOTE_UNET.safetensors"
    # Cache hit: second call must not re-fetch.
    flow2 = get_flow("agil_moody")
    assert flow2 is flow or flow2.graph["761"]["inputs"]["unet_name"] == "REMOTE_UNET.safetensors"
    assert calls["n"] == 1
    graph = render(flow, "hola remoto", lambda: 99)
    assert graph["627"]["inputs"]["text"] == "hola remoto"
    assert graph["851"]["inputs"]["seed"] == 99
    assert "_meta" not in graph


def test_remote_missing_falls_back_to_embed(caplog):
    def fetch(flow_id: str) -> str | None:
        return None

    configure_workflow_source(
        source="remote",
        host="vast.example",
        cache_ttl=30,
        fetch=fetch,
    )
    with caplog.at_level(logging.WARNING):
        flow = get_flow("agil_moody")
    assert flow is not None
    assert flow.origin == "embed"
    # Embed template keeps the platform Moody UNET pin from the repo.
    assert "Moody-Krea-Mix" in flow.graph["761"]["inputs"]["unet_name"]
    assert any("falling back to embed" in r.message for r in caplog.records)


def test_embed_source_ignores_remote_fetch():
    def fetch(flow_id: str) -> str | None:
        raise AssertionError("fetch must not be called in embed mode")

    configure_workflow_source(
        source="embed",
        host="vast.example",
        fetch=fetch,
    )
    flow = get_flow("agil_moody")
    assert flow is not None
    assert flow.origin == "embed"


def test_remote_cache_expires_and_refetches():
    payloads = [
        _minimal_agil_moody_payload(unet_name="FIRST.safetensors"),
        _minimal_agil_moody_payload(unet_name="SECOND.safetensors"),
    ]
    calls = {"n": 0}

    def fetch(flow_id: str) -> str | None:
        idx = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return json.dumps(payloads[idx])

    configure_workflow_source(
        source="remote",
        host="vast.example",
        cache_ttl=0,  # expire immediately
        fetch=fetch,
    )
    f1 = get_flow("agil_moody")
    f2 = get_flow("agil_moody")
    assert f1 is not None and f2 is not None
    assert f1.graph["761"]["inputs"]["unet_name"] == "FIRST.safetensors"
    assert f2.graph["761"]["inputs"]["unet_name"] == "SECOND.safetensors"
    assert calls["n"] == 2


def test_remote_rejects_path_traversal_flow_id():
    def fetch(flow_id: str) -> str | None:
        raise AssertionError(f"must not fetch unsafe id {flow_id!r}")

    configure_workflow_source(
        source="remote",
        host="vast.example",
        fetch=fetch,
    )
    assert get_flow("../etc/passwd") is None
    assert get_flow("agil_moody/../../x") is None


def test_txt2img_flows_do_not_require_source():
    """requires_source is only for flows that make no sense without a photo."""
    for flow_id in ("agil_solo", "agil_moody", "qwen21_t2i", "flux1_dev_t2i", "ohwx_krea2"):
        flow = get_flow(flow_id)
        assert flow.supports_source is False, flow_id
        assert flow.requires_source is False, flow_id


def test_face_detail_and_instantid_require_source():
    detail = get_flow("face_detail_impact")
    assert detail is not None
    assert detail.name == "Face Detail"
    assert detail.supports_source is True
    assert detail.requires_source is True
    assert detail.source_node == "1"
    instant = get_flow("instantid_sdxl")
    assert instant is not None
    assert instant.name == "InstantID SDXL"
    assert instant.supports_source is True
    assert instant.requires_source is True
    assert instant.media_type is MediaType.IMAGE

def test_get_flow_agil_solo_edit_edits_with_identity_only():
    """Ágil Solo Edit: Krea2 instruction editing sin LoRA de estilo."""
    flow = get_flow("agil_solo_edit")
    assert flow is not None
    assert flow.name == "Ágil Solo Edit"
    assert flow.media_type is MediaType.IMAGE
    assert flow.supports_source is True
    assert flow.requires_source is True
    assert flow.source_node == "1"
    assert flow.source_input == "image"
    # El prompt es una INSTRUCCIÓN: va al grounded encode (input "prompt").
    assert flow.positive_node == "8"
    assert flow.positive_input == "prompt"
    assert flow.seed_nodes == ("13",)
    assert flow.save_nodes == ("15",)

    g = flow.graph
    # Arquitectura krea2edit: el patch recibe el latente de la fuente.
    assert g["7"]["class_type"] == "Krea2EditModelPatch"
    assert g["7"]["inputs"]["source_latent"] == ["10", 0]
    assert g["10"]["class_type"] == "VAEEncode"
    assert g["11"]["class_type"] == "EmptySD3LatentImage"
    # Positivo y negativo son grounded encodes (el text encoder VE la imagen).
    assert g["8"]["class_type"] == "Krea2EditGroundedEncode"
    assert g["9"]["class_type"] == "Krea2EditGroundedEncode"
    assert g["8"]["inputs"]["image"] == ["20", 0]
    assert g["13"]["inputs"]["positive"] == ["8", 0]
    assert g["13"]["inputs"]["negative"] == ["9", 0]
    # Optimización 2026-11-30 (workflow del autor): la fuente se reescala a 1024
    # de alto y el latente objetivo toma su tamaño (aspecto de la fuente).
    assert g["20"]["class_type"] == "ResizeImageMaskNode"
    assert g["20"]["inputs"]["resize_type"] == "scale height"
    assert g["20"]["inputs"]["resize_type.height"] == 1024
    assert g["20"]["inputs"]["scale_method"] == "area"
    assert g["20"]["inputs"]["input"] == ["1", 0]
    assert g["21"]["class_type"] == "GetImageSize"
    assert g["21"]["inputs"]["image"] == ["20", 0]
    assert g["11"]["inputs"]["width"] == ["21", 0]
    assert g["11"]["inputs"]["height"] == ["21", 1]
    assert g["10"]["inputs"]["pixels"] == ["20", 0]
    assert g["7"]["inputs"]["source_image"] == ["20", 0]
    assert "12" not in g
    # Turbo: 8 pasos, cfg 1, euler/simple.
    assert g["13"]["inputs"]["steps"] == 8
    assert g["13"]["inputs"]["cfg"] == 1.0
    assert g["13"]["inputs"]["sampler_name"] == "euler"
    # Ajuste del autor (2026-11-30): ref_boost 2 y target_latent cableado.
    assert g["7"]["inputs"]["ref_boost"] == 2
    assert g["7"]["inputs"]["target_latent"] == ["11", 0]
    assert g["13"]["inputs"]["scheduler"] == "simple"
    # Una sola LoRA: identidad v2. Ni grokstyle ni la NSFW.
    loras = [
        n["inputs"]["lora_name"]
        for n in g.values()
        if n.get("class_type") == "LoraLoaderModelOnly"
    ]
    assert loras == ["krea2_identity_edit_v2.safetensors"]
    assert g["5"]["inputs"]["model"] == ["2", 0]
    assert g["7"]["inputs"]["model"] == ["5", 0]
    assert g["13"]["inputs"]["model"] == ["7", 0]


def test_get_flow_agil_moody_edit_clones_solo_edit_with_moody_unet():
    """Ágil Moody Edit: el mismo grafo que Ágil Solo Edit, solo cambia el UNET."""
    solo = get_flow("agil_solo_edit")
    moody = get_flow("agil_moody_edit")
    assert moody is not None
    assert moody.name == "Ágil Moody Edit"
    assert (moody.supports_source, moody.requires_source) == (True, True)
    assert moody.positive_node == solo.positive_node
    assert moody.positive_input == solo.positive_input
    assert moody.seed_nodes == solo.seed_nodes
    assert moody.save_nodes == solo.save_nodes
    assert moody.source_node == solo.source_node == "1"
    g_solo, g_moody = dict(solo.graph), dict(moody.graph)
    assert g_moody["2"]["inputs"]["unet_name"] == (
        "Moody-Krea-Mix-v7_00002__clean_fp8.safetensors"
    )
    del g_solo["2"], g_moody["2"]
    assert g_moody == g_solo


def test_render_agil_solo_edit_patches_instruction():
    flow = get_flow("agil_solo_edit")
    graph = render(flow, "Change the background to a beach at sunset.", lambda: 77)
    assert graph["8"]["inputs"]["prompt"] == "Change the background to a beach at sunset."
    assert graph["13"]["inputs"]["seed"] == 77
    # El negativo queda vacío (horneado), no se parchea.
    assert graph["9"]["inputs"]["prompt"] == ""
    assert "_meta" not in graph


def test_get_flow_ohwx_edit_swaps_identity_lora_keeps_style():
    """Ohwx Edit: clon de grok_edit con identidad ohwx y grokstyle intacto."""
    flow = get_flow("ohwx_edit")
    assert flow is not None
    assert flow.name == "Ohwx Edit"
    assert flow.media_type is MediaType.IMAGE
    assert flow.supports_source is True
    assert flow.requires_source is True
    assert flow.source_node == "1"
    assert flow.source_input == "image"
    assert flow.positive_node == "8"
    assert flow.positive_input == "prompt"
    assert flow.seed_nodes == ("13",)
    assert flow.save_nodes == ("15",)

    g = flow.graph
    assert g["2"]["inputs"]["unet_name"] == "krea2_turbo_fp8_scaled.safetensors"
    assert g["5"]["class_type"] == "LoraLoaderModelOnly"
    assert g["5"]["inputs"]["lora_name"] == "ohwx_krea2.safetensors"
    assert g["5"]["inputs"]["strength_model"] == 1.0
    assert g["6"]["inputs"]["lora_name"] == "grokstyle_krea2_v2.safetensors"
    assert g["6"]["inputs"]["strength_model"] == 0.6
    assert g["6"]["inputs"]["model"] == ["5", 0]
    assert g["7"]["inputs"]["model"] == ["6", 0]
    assert g["13"]["inputs"]["steps"] == 10
    assert g["13"]["inputs"]["cfg"] == 1.0


def test_get_flow_wan_i2v_supports_source_video():
    flow = get_flow("wan_i2v")
    assert flow is not None
    assert flow.id == "wan_i2v"
    assert flow.name == "Wan I2V"
    assert flow.media_type is MediaType.VIDEO
    assert flow.supports_source is True
    assert flow.requires_source is True
    assert flow.source_node == "1"
    assert flow.source_input == "image"



# ---------------------------------------------------------------------------
# Allowlist de menú por box (COMFYUI_MENU_FLOWS): un box con pocos pesos debe
# enseñar solo los flujos que puede correr, sin tocar el catálogo del perfil.
# ---------------------------------------------------------------------------


def test_active_flow_ids_sin_perfil_ni_menu_es_none():
    configure_workflow_source(source="embed", host="")

    assert resolver_mod.active_flow_ids() is None


def test_active_flow_ids_menu_sin_perfil_devuelve_el_menu():
    configure_workflow_source(
        source="embed", host="", flows="agil_solo, agil_solo_edit"
    )

    assert resolver_mod.active_flow_ids() == frozenset(
        {"agil_solo", "agil_solo_edit"}
    )


def test_active_flow_ids_menu_interseccion_con_perfil():
    configure_workflow_source(
        source="embed", host="", profile="a100", flows="agil_solo,agil_solo_edit"
    )

    assert resolver_mod.active_flow_ids() == frozenset(
        {"agil_solo", "agil_solo_edit"}
    )


def test_active_flow_ids_menu_descarta_flujos_fuera_del_perfil():
    configure_workflow_source(
        source="embed", host="", profile="t4", flows="agil_solo,agil_edit_hq"
    )

    assert resolver_mod.active_flow_ids() == frozenset({"agil_solo"})


def test_active_flow_ids_reconfigure_sin_menu_limpia_allowlist():
    configure_workflow_source(source="embed", host="", flows="agil_solo")
    configure_workflow_source(source="embed", host="", profile="a100")

    assert resolver_mod.active_flow_ids() == frozenset(
        resolver_mod.load_profiles()["a100"].flows
    )


# --- Expansor de prompt (PE) ---------------------------------------------------

def test_render_prompt_expander_switch_minimax():
    """``prompt_expander=False`` apaga el booleano del PE sin tocar el prompt."""
    configure_workflow_source(source="embed", host="", profile="a100")
    flow = get_flow("minimax_h3_image")
    assert flow is not None and flow.prompt_expander_node == "61"

    on = render(flow, "hola", lambda: 7)
    off = render(flow, "hola", lambda: 7, prompt_expander=False)

    assert on["61"]["inputs"]["value"] is True
    assert off["61"]["inputs"]["value"] is False
    assert off["43"]["inputs"]["value"] == "hola"
    # La plantilla cacheada no se muta.
    assert flow.graph["61"]["inputs"]["value"] is True


def test_render_prompt_expander_flag_ignored_without_pe():
    configure_workflow_source(source="embed", host="", profile="a100")
    flow = get_flow("agil_solo")
    assert flow is not None and flow.prompt_expander_node is None

    graph = render(flow, "hola", lambda: 7, prompt_expander=False)

    assert graph["5"]["inputs"]["text"] == "hola"


def test_supports_prompt_expander_only_for_declared_flows():
    configure_workflow_source(source="embed", host="", profile="a100")

    assert resolver_mod.supports_prompt_expander("minimax_h3_image") is True
    assert resolver_mod.supports_prompt_expander("minimax_h3_t2i") is True
    assert resolver_mod.supports_prompt_expander("agil_solo") is False
    assert resolver_mod.supports_prompt_expander("no_existe") is False


def test_prompt_text_node_declared_only_by_minimax_image_flows():
    """The node publishing the effective prompt (``PreviewAny``) is 37."""
    configure_workflow_source(source="embed", host="", profile="a100")

    for flow_id in ("minimax_h3_image", "minimax_h3_t2i"):
        flow = get_flow(flow_id)
        assert flow is not None and flow.prompt_text_node == "37"

    flow = get_flow("agil_solo")
    assert flow is not None and flow.prompt_text_node is None
