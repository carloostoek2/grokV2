# grokbot (grokV2)

Re-implementación por capas del bot de Telegram `@grok` (generación de imagen/video
con xAI Grok Imagine, Replicate, Kie.ai y ComfyUI remoto). Ver `docs/SPEC_REFACTOR.md`
para la arquitectura objetivo (domain → application → providers/repositories → telegram).

## Estado actual: contenedores

**Producción corre en Docker** en el stack `/home/ubuntu/stacks/grokv2/` como el
contenedor `grokv2-bot` (servicio `bot` del `compose.yaml`), con `network_mode: host`
para compartir el túnel SSH `colab-comfy`. El servicio systemd del host
`grok-bot.service` quedó `inactive`/`disabled` desde el corte del 2026-12-17.

- Operación, mounts, secretos, despliegue, auto-deploy y rollback de emergencia:
  [`docs/CONTENEDORES.md`](docs/CONTENEDORES.md).
- **Nunca** ejecutes el contenedor y el servicio systemd/host a la vez (doble polling
  `409` en Telegram y doble sesión de Colab `429`).
- El código se hornea en la imagen; los cambios de código se aplican con
  `/home/ubuntu/stacks/scripts/deploy.sh grokv2` (con aprobación), no con un simple
  `restart`. Un `push` a `master` dispara auto-deploy en producción.

## Layout

```
src/grokbot/
├── settings.py      # Settings (pydantic-settings) + get_settings() cacheado
└── domain/          # entidades puras (stdlib, sin I/O)
tests/
├── conftest.py      # aislante de env + caché de settings
└── unit/            # tests de dominio y settings
```

## Setup (desarrollo local)

Estos pasos son para **desarrollo y pruebas locales**, no para producción. La
producción usa la imagen y los `secrets/` del stack descritos en
[`docs/CONTENEDORES.md`](docs/CONTENEDORES.md).

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env   # y completa credenciales de desarrollo
```

## Tests (locales / offline)

```bash
.venv/bin/pytest tests/unit -q
```

La suite completa es offline (política 0-red/0-mock). Para validar la imagen del
contenedor usa `/home/ubuntu/stacks/scripts/check-all.sh`; al corte del 2026-12-17
corría 979 tests en un contenedor efímero aislado con `grokv2-bot:local`.
