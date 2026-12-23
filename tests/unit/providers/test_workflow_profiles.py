"""Perfiles de pesos por GPU: manifiestos, overlay y resolución del bot."""

from __future__ import annotations

from pathlib import Path

import pytest

from grokbot.providers.comfyui.workflows.profiles import (
    apply_profile,
    flow_graphs,
    load_profiles,
    model_filenames,
    profile_for_device,
)
from grokbot.providers.comfyui.workflows.resolver import (
    active_profile,
    flows,
    get_flow,
    reset_workflow_source,
    set_active_profile,
)

PROFILES = load_profiles()


def _unet_nodes(graph: dict) -> list[dict]:
    return [
        node
        for node in graph.values()
        if isinstance(node, dict)
        and node.get("class_type") in ("UNETLoader", "UnetLoaderGGUF")
    ]


def test_los_tres_perfiles_existen_y_su_default_es_valido():
    assert set(PROFILES) == {"a100", "l4", "t4"}
    for profile in PROFILES.values():
        assert profile.default_flow in profile.flows
        assert profile.weights


def test_a100_usa_bf16_para_krea():
    graph = flow_graphs(PROFILES["a100"])["agil_solo_edit"]
    unet = _unet_nodes(graph)[0]
    assert unet["class_type"] == "UNETLoader"
    assert unet["inputs"]["unet_name"] == "krea2_turbo_bf16.safetensors"
    clips = [
        node["inputs"]["clip_name"]
        for node in graph.values()
        if isinstance(node, dict) and node.get("class_type") == "CLIPLoader"
    ]
    assert clips == ["qwen3vl_4b_bf16.safetensors"]
    qwen = _unet_nodes(flow_graphs(PROFILES["a100"])["agil_edit_qwen"])[0]
    assert qwen["class_type"] == "UNETLoader"
    assert qwen["inputs"]["unet_name"] == "qwen_image_edit_2511_bf16.safetensors"


def test_t4_usa_krea_fp8_y_moody_gguf():
    """En la T4 real el GGUF Q4 de Krea es más lento que el fp8 (dequant por
    capa en ComfyUI-GGUF): medido 242 s vs 190 s con el mismo grafo. El perfil
    t4 pasa a fp8; Moody conserva su GGUF Q4_0 (arch krea2)."""
    graph = flow_graphs(PROFILES["t4"])["agil_solo_edit"]
    unet = _unet_nodes(graph)[0]
    assert unet["class_type"] == "UNETLoader"
    assert unet["inputs"] == {
        "unet_name": "krea2_turbo_fp8_scaled.safetensors",
        "weight_dtype": "default",
    }

    moody = _unet_nodes(flow_graphs(PROFILES["t4"])["agil_moody_edit"])[0]
    assert moody["class_type"] == "UnetLoaderGGUF"
    assert moody["inputs"] == {"unet_name": "moodyKrea2Mix_v70_Q4_0.gguf"}


def test_t4_expone_qwen_edicion_y_generacion_en_fp8():
    """T4 suma Qwen Edit (fp8mixed) y Qwen 2512 texto→imagen (fp8_e4m3fn)."""
    assert "agil_edit_qwen" in PROFILES["t4"].flows
    assert "qwen2512_t2i" in PROFILES["t4"].flows
    graphs = flow_graphs(PROFILES["t4"])
    edit = _unet_nodes(graphs["agil_edit_qwen"])[0]
    assert edit["class_type"] == "UNETLoader"
    assert edit["inputs"]["unet_name"] == "qwen_image_edit_2511_fp8mixed.safetensors"
    t2i = _unet_nodes(graphs["qwen2512_t2i"])[0]
    assert t2i["class_type"] == "UNETLoader"
    assert t2i["inputs"]["unet_name"] == "qwen_image_2512_fp8_e4m3fn.safetensors"


def test_l4_usa_qwen_edit_bf16_y_krea_en_fp8():
    graphs = flow_graphs(PROFILES["l4"])
    qwen = _unet_nodes(graphs["agil_edit_hq"])[0]
    assert qwen["class_type"] == "UNETLoader"
    assert qwen["inputs"]["unet_name"] == "qwen_image_edit_2511_bf16.safetensors"
    krea = _unet_nodes(graphs["agil_solo_edit"])[0]
    assert krea["class_type"] == "UNETLoader"
    assert krea["inputs"]["unet_name"] == "krea2_turbo_fp8_scaled.safetensors"


def test_apply_profile_no_toca_un_safetensors():
    graph = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": "otro.safetensors", "weight_dtype": "default"},
        }
    }
    salida = apply_profile(graph, PROFILES["t4"])
    assert salida["1"]["class_type"] == "UNETLoader"
    assert salida["1"]["inputs"]["weight_dtype"] == "default"


@pytest.mark.parametrize(
    ("nombre", "vram", "esperado"),
    [
        ("NVIDIA A100-SXM4-80GB", 80.0, "a100"),
        ("NVIDIA H100 80GB HBM3", 80.0, "a100"),
        ("Tesla L4", 24.0, "l4"),
        ("Tesla T4", 15.0, "t4"),
        ("GPU desconocida", 48.0, "a100"),
        ("GPU desconocida", 24.0, "l4"),
        ("GPU desconocida", 0.0, "t4"),
    ],
)
def test_profile_for_device(nombre, vram, esperado):
    assert profile_for_device(nombre, vram, PROFILES).id == esperado


@pytest.mark.parametrize("perfil_id", ["a100", "l4", "t4"])
def test_todo_peso_referenciado_esta_en_el_manifiesto(perfil_id):
    """Test cruzado: ninguna plantilla pide un archivo que el perfil no baja."""
    perfil = PROFILES[perfil_id]
    rutas = [str(peso["path"]) for peso in perfil.weights]

    def disponible(nombre: str) -> bool:
        # Las plantillas usan la ruta relativa a models/<categoria>/ (p. ej.
        # ``krea2/loRA.safetensors``), no la ruta completa del manifiesto.
        return any(
            ruta == nombre
            or ruta.endswith("/" + nombre)
            or Path(ruta).name == nombre
            for ruta in rutas
        )

    faltantes: dict[str, set[str]] = {}
    for flow_id, graph in flow_graphs(perfil).items():
        ausentes = {n for n in model_filenames(graph) if not disponible(n)}
        if ausentes:
            faltantes[flow_id] = ausentes
    assert not faltantes, f"perfil {perfil_id} sin pesos para: {faltantes}"


def test_resolver_filtra_y_adapta_por_perfil():
    reset_workflow_source()
    try:
        set_active_profile("t4")
        assert active_profile() is not None
        assert active_profile().id == "t4"
        assert [f.id for f in flows()] == list(PROFILES["t4"].flows)
        flow = get_flow("agil_solo_edit")
        assert flow is not None
        assert flow.graph["2"]["class_type"] == "UNETLoader"
        assert (
            flow.graph["2"]["inputs"]["unet_name"]
            == "krea2_turbo_fp8_scaled.safetensors"
        )
        # Flujo de A100 que no cabe en la T4: no existe para el bot.
        assert get_flow("agil_edit_hq") is None
    finally:
        reset_workflow_source()


def test_resolver_sin_perfil_devuelve_todas_las_plantillas():
    reset_workflow_source()
    try:
        ids = {flow.id for flow in flows()}
        assert "agil_solo_edit" in ids
        assert "agil_edit_hq" in ids
        assert get_flow("agil_solo_edit") is not None
    finally:
        reset_workflow_source()


class _FakeTransport:
    is_configured = True
    base_url = "http://127.0.0.1:19000"
    ensure_calls = 0

    async def ensure(self) -> str:
        type(self).ensure_calls += 1
        return self.base_url


class _StatsClient:
    def __init__(self, stats: dict) -> None:
        self._stats = stats

    async def system_stats(self) -> dict:
        return self._stats

    async def aclose(self) -> None:
        return None


async def test_refresh_profile_detecta_t4_y_no_abre_tunel():
    from grokbot.providers.comfyui.provider import ComfyUIProvider

    stats = {
        "devices": [
            {"name": "Tesla T4", "vram_total": 15 * 1024**3},
        ]
    }
    prov = ComfyUIProvider(
        "box",
        transport=_FakeTransport(),
        workflow_source="embed",
        weight_profile="auto",
        client_factory=lambda _url: _StatsClient(stats),
    )
    reset_workflow_source()
    try:
        await prov.refresh_profile(force=True)
        assert active_profile() is not None
        assert active_profile().id == "t4"
        # La detección consume el túnel ya activo, no lo abre.
        assert _FakeTransport.ensure_calls == 0
        assert get_flow("agil_edit_hq") is None
    finally:
        reset_workflow_source()
