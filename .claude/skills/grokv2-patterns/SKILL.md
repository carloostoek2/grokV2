---
name: grokv2-patterns
description: "Use when working in grokV2, especially before editing a src/grokbot layer, registering or tuning a ComfyUI flow, placing a new test, or writing a commit — conventions measured from git history"
metadata:
  version: "1.0.0"
  source: local-git-analysis
  analyzed_commits: "200"
---

# grokV2 Patterns

Measured from the last 200 commits (106 with file data) of the grokV2 Telegram
bot. Treat these as observed conventions, not aspirations.

## Commit Conventions

- **Conventional Commits:** 181/200 commits (~91%) use
  `<type>(<scope>): <description>`; the remaining 19 are merges or older
  non-conforming subjects.
- **Observed types (last 200):** `feat` 69, `docs` 55, `fix` 29, `test` 14,
  `refactor` 7, `chore` 5, `perf` 2. No `ci`, `style`, or `build` commits —
  there is no CI pipeline.
- **Subjects are written in Spanish**, lowercase, no trailing period, describing
  the user-visible or code effect: e.g.
  `feat(comfyui): fija el estilo visual del expansor de MiniMax`,
  `fix(telegram): edita álbumes de fotos con flujos ComfyUI`.
- **Scopes match the module or slice being changed**, not the file type:
  `comfyui` is dominant (~43 of 200), then `telegram`, `variables`, `listas`,
  `application`, `skills`, `comfyui-deploy`, `domain`, `repositories`, `r9`.
  ~35% of commits omit the scope for cross-cutting changes — acceptable.
- **Atomic commits:** the same commit carries code + tests + docs for one
  behavior change. Recent `feat(listas)` and `feat(comfyui)` commits touch a
  template, its resolver/profile, `tests/`, and `docs/PRODUCT_STATUS.md`
  together.
- **Bodies are used only for non-trivial changes**, as one prose paragraph or
  `-` bullets explaining what changed and why (not "what file"). Simple commits
  have no body.
- **No `Co-Authored-By` trailer** — the project explicitly forbids co-authorship
  trailers in commits.

## Code Architecture

- **Strict layering under `src/grokbot/`:**
  - `domain/` — frozen dataclasses, stdlib only, no I/O, no other-layer imports.
  - `application/` — use cases wired with repos/providers via constructor; emit
    frozen events; copy in `reason` is user-safe (no HTML/emoji/payloads).
  - `providers/` and `repositories/` — behind `Protocol` in `base.py`;
    `providers/registry.py` is the only gate the app uses to resolve a provider.
  - `telegram/` — presentation only: `handlers/`, `adapters/`, `ports.py`,
    `deps.py`, `chat_ui.py`, `keyboards.py`, `formatters.py`, `sender.py`.
  - `shared/` — stdlib-only helpers (logging, user-safe entrypoint errors).
- **Never violate these seams:** `telegram/` must not import `aiohttp`,
  `replicate`, or `subprocess`, must not read JSON directly, and must not call
  `message.answer`/`edit_text` directly — all outbound goes through the injected
  `TelegramGateway` / `MediaDownloader` seams (`ChatUI`/`ResultSender`).
- **New handler:** module in `telegram/handlers/` exposing
  `register_*(dp, deps)`, added to `register_all` in `handlers/__init__.py`
  **respecting order** — panel/state commands first, text/photo/video flows
  next, transactional callbacks last.
- **New provider:** class implementing the Protocol from `providers/base.py` plus
  a registration in `providers/registry.py`. The app never imports a concrete
  provider.
- **Callback data uses namespace prefixes** to avoid collisions: `cfg:*`,
  `var:*`, `confirm:yes/no`, `faceswap:confirm:*`, `regen:*`, `refine:*`,
  `cancel_job:*`.
- **FSM is only for `/config` (`ConfigStates`) and `/listas` (`VarStates`).**
  Confirmations, long prompts, and albums live in `BotDeps` stores tied to
  `(chat_id, message_id)` with owner-scoped consumption.
- **ComfyUI is flow-based:** each flow is
  `providers/comfyui/workflows/templates/<id>.json` (API-format graph with
  baked model/LoRA plus a `_meta` block). Register the id in
  `domain/user_config.COMFYUI_FLOWS`; the resolver strips `_meta` and never
  queues it. Per-GPU weights live in `workflows/profiles/<gpu>.json`
  (`a100`, `l4`, `t4`).
- **Size guidance:** source files 200–400 lines typical, 800-line soft ceiling;
  organize by feature/domain, not by type.

## Workflows

- **Hottest files** (last 200 commits): `tests/unit/providers/test_workflow_resolver.py`
  (34), `src/grokbot/domain/user_config.py` (33),
  `tests/unit/telegram/test_keyboards.py` (30),
  `src/grokbot/telegram/handlers/generation.py` (19),
  `src/grokbot/providers/comfyui/provider.py` (17),
  `src/grokbot/providers/comfyui/workflows/resolver.py` (14).
  Expect a change here to ripple into keyboards, handler tests, and the
  resolver.
- **ComfyUI flow work is the dominant workflow.** Adding or tuning a flow
  typically touches: the template JSON, `domain/user_config.py` (id + label
  menu), `workflows/profiles/*.json`, `tests/unit/providers/test_workflow_resolver.py`
  and/or `test_keyboards.py`, and the ComfyUI docs.
- **Doc co-change discipline:** of 67 src-touching commits, 53 (79%) also change
  `tests/` and 37 (55%) also change `docs/`. The most frequently updated docs are
  `docs/PRODUCT_STATUS.md` (30), `docs/comfyui/AVANCE_VAST_HTTP.md` (15),
  `docs/comfyui/INVENTARIO_BOX_COLAB.md` (12), `docs/comfyui/PERFILES_GPU.md` (9).
- **Branch prefixes:** `feat/`, `fix/`, `docs/` (often `docs/direct-YYYY-MM-DD-topic`),
  and `codex/` for agent-authored branches. Recent history merges via PR from
  `carloostoek2/*` branches, with occasional direct merges. The default branch in
  this checkout is `master`.
- **No CI workflows exist** — verification is the local full pytest suite
  (`.venv/bin/pytest`, baseline ~828 passed). Run the whole suite, not only the
  touched module: cross-cutting conventions are pinned in foreign tests
  (e.g. `tests/e2e/telegram/test_routing.py` fixes handler registration order).

## Testing Patterns

- **Runner/config:** pytest with `asyncio_mode = "auto"`, `pythonpath = ["src"]`,
  `testpaths = ["tests"]` (from `pyproject.toml`).
- **Layout mirrors the layers:**
  - `tests/unit/domain/`, `tests/unit/application/`,
    `tests/unit/providers/`, `tests/unit/telegram/`, `tests/unit/telegram/handlers/`
  - `tests/integration/providers/`, `tests/integration/repositories/`
  - `tests/e2e/telegram/`
  Place a new test in the directory mirroring the layer of the code under test.
- **Naming:** `test_<module>.py`, e.g. `test_workflow_resolver.py`,
  `test_manage_lists.py`, `test_generation.py`.
- **Fakes, not mocks:** use `FakeTelegramGateway`, `FakeMediaDownloader`, and
  `make_deps` from `tests/unit/telegram/conftest.py`; use `aioresponses` for
  HTTP. The project policy is 0-network/0-`unittest.mock`.
- **Test the behavior, not the implementation:** existing suites fix user-facing
  Spanish strings to catch accidental copy drift, not as an external contract.
- **Coverage expectation:** 80% minimum, with unit + integration + e2e; new
  behavior ships with tests in the same atomic commit.
