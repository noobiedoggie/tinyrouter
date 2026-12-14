# Phase 1: Project Scaffolding & CI

**Repo location:** a `tinyrouter/` folder next to the planning docs (its own folder and git repo; the `AI` folder holds other projects such as the Unity project and must not become the repo). Planning docs are copied into `tinyrouter/docs/`.

## Summary

| # | Task | Requirements |
|---|------|-------------|
| 1 | Create the uv project with the `src/` layout | R10.1, TD-001, TD-002 |
| 2 | Add runtime and dev dependencies | TD-001, TD-005, TD-008 |
| 3 | Configure ruff, pyright and pytest | TD-008, naming_conventions.md |
| 4 | Repo hygiene files (gitattributes, gitignore, license, README, docs) | TD-002, TD-003 |
| 5 | CLI entry point with `--version` (Rich) | R10.1, TD-005 |
| 6 | Create the GitHub repo and push | TD-003 |
| 7 | CI workflow (3 OSes × Python 3.11/3.12) | TD-003, TD-008 |
| 8 | Dependabot + auto-merge workflow | implementation_plan.md § Maintenance |

## Dependencies

- [ ] uv ≥ 0.13 installed (✔ 0.13.10 verified 2026-12-14)
- [ ] git installed (✔ 2.56) and `gh` signed in with `repo` and `workflow` scopes (✔ verified)
- [ ] **User confirms:** license (default **Apache-2.0**: permissive, with a patent grant, fine for a later paid hosted version) and creating a **public** GitHub repo named `tinyrouter`
- [ ] Optional: Windows "python" App Execution Aliases (`python.exe`, `python3.exe`, `pythonw.exe`) turned off; not required, since everything runs through `uv run`

---

## Tasks

### Task 1: Create the uv project with the `src/` layout

**What:** Install Python 3.12 through uv and create a packaged project named `tinyrouter` with the `src/` layout, supporting Python ≥ 3.11.

**Files:**
- Create: `tinyrouter/pyproject.toml` (from `uv init --package tinyrouter`; `requires-python = ">=3.11"`; version `0.1.0.dev0`)
- Create: `tinyrouter/.python-version` (`3.12`)
- Create: `tinyrouter/src/tinyrouter/__init__.py` (exposes `__version__` from package metadata)
- Create: `tinyrouter/src/tinyrouter/py.typed`
- Create: `tinyrouter/tests/__init__.py` (empty)

**AC:**
- [ ] `uv python install 3.12` succeeds; `uv run python -c "import tinyrouter; print(tinyrouter.__version__)"` prints `0.1.0.dev0`
- [ ] `pyproject.toml` declares `requires-python = ">=3.11"` and a build backend (uv default, `uv_build`)
- [ ] No files are created outside `tinyrouter/`

---

### Task 2: Add runtime and dev dependencies

**What:** Add the TD-001/TD-005/TD-008 dependencies with compatible-release pins; exact pins for ruff and pyright.

**Files:**
- Modify: `tinyrouter/pyproject.toml` — `[project] dependencies`: starlette, uvicorn, httpx, bm25s, tiktoken, rich, platformdirs (`~=` pins at the current minor versions); `[dependency-groups] dev`: pytest, pytest-asyncio, pytest-cov, hypothesis (`~=`), ruff and pyright (exact `==`)
- Create: `tinyrouter/uv.lock` (generated)

**AC:**
- [ ] `uv sync` succeeds on Windows with no compiler needed (pre-built wheels only)
- [ ] Runtime dependencies use `~=` pins; ruff and pyright use `==` pins (Maintenance pinning strategy)
- [ ] `uv.lock` is committed
- [ ] No uvloop or other Windows-incompatible dependency (TD-002)

---

### Task 3: Configure ruff, pyright and pytest

**What:** One configuration in `pyproject.toml` matching TD-008 and naming_conventions.md.

**Files:**
- Modify: `tinyrouter/pyproject.toml` — add:
  - `[tool.ruff]` line-length 100, target-version `py311`; `[tool.ruff.lint]` select `E,F,I,N,UP,B,SIM,RUF`; `[tool.ruff.format]` defaults
  - `[tool.pyright]` `typeCheckingMode = "basic"`, `pythonVersion = "3.11"`, include `src`, `tests`; `strict = ["src/tinyrouter/routing"]` (directory created in Phase 2; harmless until then)
  - `[tool.pytest.ini_options]` `testpaths = ["tests"]`, `asyncio_mode = "auto"`, markers `bench: RouterBench runs (need Ollama + GPU)`, `addopts = "-m 'not bench'"`
  - `[tool.coverage.run]` `source = ["tinyrouter"]`

**AC:**
- [ ] `uv run ruff check .` and `uv run ruff format --check .` pass
- [ ] `uv run pyright` reports 0 errors
- [ ] `uv run pytest` runs and excludes `bench`-marked tests by default (TD-008)

---

### Task 4: Repo hygiene files

**What:** Add the files that keep the repo clean and cross-platform, plus the docs copied from the planning folder.

**Files:**
- Create: `tinyrouter/.gitattributes` — `* text=auto eol=lf`
- Create: `tinyrouter/.gitignore` — Python + uv + coverage + IDE (`.venv/`, `__pycache__/`, `.pytest_cache/`, `.coverage`, `htmlcov/`, `dist/`, `.ruff_cache/`, `.vscode/` except `extensions.json`), `bench/results/*.raw.jsonl`
- Create: `tinyrouter/LICENSE` — license confirmed in Dependencies (default Apache-2.0); `pyproject.toml` `license` field matches
- Create: `tinyrouter/README.md` — stub: one-line description, "work in progress", planned install `uvx tinyrouter`, link to `docs/`
- Create: `tinyrouter/docs/` — copies of `requirements.md`, `design.md`, `technology_decisions.md`, `implementation_plan.md`, `naming_conventions.md`, `ideation-universal-router.md`, `phase1_plan.md`

**AC:**
- [ ] `git ls-files --eol` shows `i/lf` for all text files after the first commit (no CRLF in the repo)
- [ ] The LICENSE text and the `pyproject.toml` `license` field agree
- [ ] `.venv/` and caches never appear in `git status`
- [ ] No secrets or personal data in any committed file (no email or tokens)

---

### Task 5: CLI entry point with `--version`

**What:** A `tinyrouter` console command whose `--version` prints the version through Rich, honoring the TD-005 accessibility baseline.

**Files:**
- Create: `tinyrouter/src/tinyrouter/cli.py` — `main(argv: list[str] | None = None) -> int` using `argparse`; `--version` prints `tinyrouter <version>` through a Rich `Console`; `--no-color` flag; `NO_COLOR` env var honored; no args → print help, exit 0
- Create: `tinyrouter/src/tinyrouter/__main__.py` — `raise SystemExit(main())` (enables `python -m tinyrouter`)
- Modify: `tinyrouter/pyproject.toml` — `[project.scripts] tinyrouter = "tinyrouter.cli:main"`
- Create: `tinyrouter/tests/test_cli.py`

**AC:**
- [ ] `uv run tinyrouter --version` prints `tinyrouter 0.1.0.dev0` and exits 0 (R10.1)
- [ ] With `NO_COLOR=1` or `--no-color`, the output has no ANSI escape codes (TD-005)
- [ ] When output is not a terminal (piped), output is plain text (TD-005)
- [ ] `uv run python -m tinyrouter --version` works the same
- [ ] Unknown flags exit with code 2 and a usage message (argparse default)

---

### Task 6: Create the GitHub repo and push

**What:** Initialize git in `tinyrouter/`, make the first commit and push to a new GitHub repo.

**Files:**
- Create: `tinyrouter/.git/` (`git init -b main`)

**AC:**
- [ ] `gh repo create tinyrouter --public --source . --push` runs **only after the user confirms** (public repo, Dependencies)
- [ ] The first commit contains Tasks 1–5 + 7–8 files; the commit message ends with the attribution line from the system reminder
- [ ] The repo description is set: "OpenAI-compatible proxy that sends small models only the MCP tools they need"
- [ ] No files from outside `tinyrouter/` are pushed

---

### Task 7: CI workflow

**What:** GitHub Actions running lint, type check and tests on Windows, macOS and Linux × Python 3.11 and 3.12 (TD-003).

**Files:**
- Create: `tinyrouter/.github/workflows/ci.yml` — triggers: `push` to main, `pull_request`; matrix `os: [windows-latest, macos-latest, ubuntu-latest]`, `python: ["3.11", "3.12"]`, `fail-fast: false`; steps: checkout → `astral-sh/setup-uv` (cache on) → `uv python install ${{ matrix.python }}` → `uv sync --locked` → `uv run ruff check .` → `uv run ruff format --check .` → `uv run pyright` → `uv run pytest --cov --cov-report=term`; `permissions: contents: read`

**AC:**
- [ ] All 6 matrix jobs pass on the first push (TD-003)
- [ ] `uv sync --locked` fails CI if `uv.lock` is out of date
- [ ] The workflow has least-privilege `permissions: contents: read`
- [ ] Bench tests are not run in CI (TD-008)

---

### Task 8: Dependabot + auto-merge workflow

**What:** Monthly grouped dependency updates, with patch and minor updates auto-merged when CI passes (Maintenance section).

**Files:**
- Create: `tinyrouter/.github/dependabot.yml` — `version: 2`; ecosystems `uv` (directory `/`) and `github-actions` (directory `/`); `schedule.interval: monthly`; one group per ecosystem (`patterns: ["*"]`); `open-pull-requests-limit: 5`
- Create: `tinyrouter/.github/workflows/dependabot-auto-merge.yml` — `on: pull_request`; runs only when `github.actor == 'dependabot[bot]'`; `dependabot/fetch-metadata` → if update-type is `semver-patch` or `semver-minor`: `gh pr merge --auto --squash`; `permissions: contents: write, pull-requests: write`

**AC:**
- [ ] GitHub accepts `dependabot.yml` (no config error under Insights → Dependency graph → Dependabot)
- [ ] The auto-merge workflow never runs for non-Dependabot PRs
- [ ] Major updates are left for manual review
- [ ] Repo setting "Allow auto-merge" is turned on (via `gh repo edit --enable-auto-merge`), and a note in README/CONTRIBUTING explains that auto-merge waits for required CI checks

---

## Tests

| Test | File | Verifies |
|------|------|---------|
| `test_version_prints_package_version` | `tests/test_cli.py` | `--version` prints `tinyrouter <__version__>`, exit 0 (R10.1) |
| `test_no_color_env_strips_ansi` | `tests/test_cli.py` | `NO_COLOR=1` → no ANSI codes (TD-005) |
| `test_no_color_flag_strips_ansi` | `tests/test_cli.py` | `--no-color` → no ANSI codes (TD-005) |
| `test_no_args_prints_help` | `tests/test_cli.py` | no arguments → help text, exit 0 |
| `test_unknown_flag_exits_2` | `tests/test_cli.py` | unknown flag → exit code 2 |
| `test_module_entry_point` | `tests/test_cli.py` | `python -m tinyrouter --version` works (subprocess) |
| CI matrix | `.github/workflows/ci.yml` | lint, types and tests pass on Windows, macOS, Linux × 3.11/3.12 (TD-003) |
