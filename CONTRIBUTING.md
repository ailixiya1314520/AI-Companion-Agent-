<<<<<<< HEAD
# Contributing to AI Companion Agent

Thanks for your interest in improving this project! 🎉
This guide will get you from *"I want to help"* to *"my PR is merged"*.

## Code of Conduct

Be kind, be patient, be constructive. We follow the spirit of the
[Contributor Covenant](https://www.contributor-covenant.org/version/2/1/code_of_conduct/).

## Ways to contribute

- 🐛 **Report bugs** — open an issue using the *Bug report* template.
- 💡 **Suggest features** — open an issue using the *Feature request* template.
- 📝 **Improve docs** — typos, clarifications and translations are all welcome.
- 🧩 **Add engines** — new LLM / ASR / TTS / VAD backends.
- 🎨 **Polish the UX** — expressions, motions, prompts, config ergonomics.

## Development setup

### Prerequisites

- **Python 3.10 – 3.12**
- [**uv**](https://docs.astral.sh/uv/) (recommended) or pixi
- `ffmpeg` on your `PATH`
- *(Windows, optional)* Edge or Chrome, for the desktop-pet launcher

### Get running

```bash
git clone https://github.com/half-baked/AI-Companion-Agent.git
cd AI-Companion-Agent

# Install runtime + dev dependencies
uv sync --extra dev

# Create your local config
cp config_templates/conf.ZH.default.yaml conf.yaml   # or conf.default.yaml

# Run the backend
uv run run_server.py --verbose
```

### Enable the git hooks (recommended)

```bash
uv run pre-commit install
```

## Project conventions

Please skim [`DEV_DOC.md`](DEV_DOC.md) before making non-trivial changes — it documents the
architecture, the module map and the "gotchas".

### Code style

- **Formatting / linting:** [`ruff`](https://docs.astral.sh/ruff/)
  ```bash
  uv run ruff check . --fix
  uv run ruff format .
  ```
- Line length 88, target Python 3.10.
- Type hints on public functions; docstrings for non-obvious behavior.

### Architectural rules

1. **Never overwrite another module's system-prompt block.**
   Write to your own named section via
   `agent.set_extra_prompt_section("<key>", block)` and clear it with `""`.
2. **Wrap state/prompt injections in `try/except`.**
   A failing companion subsystem must never break the conversation.
3. **Resolve persistent paths against the project root**, not the process CWD.
4. **Register global WS listeners exactly once** (see `WebSocketHandler._EVENTS_REGISTERED`).
5. **Keep background services start/stop-able** (`start()` / `stop()`), and wire them in
   `run_server.py` + `atexit`.

### Adding a new engine (LLM / ASR / TTS / VAD)

1. Implement the corresponding interface under `src/lingxi_pet/<layer>/`.
2. Register it in the `<layer>_factory.py`.
3. Add the config schema under `src/lingxi_pet/config_manager/`.
4. Document it in the README model-support table.

## Submitting changes

1. **Fork** the repo and create a topic branch:
   ```bash
   git checkout -b feat/my-shiny-feature
   ```
2. **Make focused commits** (Conventional Commits style is appreciated):
   `feat:`, `fix:`, `docs:`, `refactor:`, `chore:`.
3. **Verify locally** before pushing:
   ```bash
   uv run ruff check .
   uv run ruff format --check .
   uv run python -c "import py_compile,pathlib;[py_compile.compile(str(p),doraise=True) for p in pathlib.Path('src').rglob('*.py') if '__pycache__' not in str(p)]"
   ```
4. **Update the docs** — `README.md`, `README.CN.md`, `CHANGELOG.md` and/or `DEV_DOC.md`
   as appropriate.
5. **Open a PR** using the pull-request template and describe *what* and *why*.

### What we look for in review

- ✅ Does it work on Windows **and** at least one of macOS / Linux?
- ✅ Does it degrade gracefully when the relevant feature is disabled?
- ✅ Is the new config schema documented and backward compatible?
- ✅ Are user-facing strings bilingual where applicable?

## Reporting security issues

**Do not** open a public issue for security problems — see [`SECURITY.md`](SECURITY.md).

## License

By contributing you agree that your contributions are licensed under the
[MIT License](LICENSE).
=======

Please read the [Development - Overview](https://open-llm-vtuber.github.io/docs/development-guide/overview) before contributing.

If the site is down (like after a thousand years), refer to the [source repo of our documentation site](https://github.com/Open-LLM-VTuber/open-llm-vtuber.github.io/blob/main/docs/development-guide/overview.md)
>>>>>>> 992309c0aa19845960228f880013d4685fde93b5
