# Changelog

Notable changes to this project, in the spirit of [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Everything below is unreleased work delivered by [PR #1](https://github.com/freeforall1932-design/rewards-farmer/pull/1)
(`arena/230fe655-rewards-farmer` → `main`); the project has no tags or releases yet.

## [Unreleased]

### Added

- **Search pacing controls** — `SEARCH_INTERVAL_MIN` / `SEARCH_INTERVAL_MAX` (jittered
  20–40 s by default) and `SEARCH_ROUND_COOLDOWN_SECONDS` (30 s between quota rounds,
  `0` disables). Unusable values warn and fall back, values below 1 s are raised to 1 s,
  and a max below the min is swapped. Documented in the README and `.env.example`.
- **Challenge-page detection** — a captcha/challenge URL path, a captcha iframe, or a
  distinctive warning phrase in the page stops the search task with a `[STOP]` line and a
  `risk_stop` outcome (counted in run stats; run result `partial`) while the remaining
  tasks keep running. Query strings are excluded, so searching for the word "captcha"
  cannot trip it.
- **Signed-out fail-fast with exit code 4** — `SignedOutError` stops an account before any
  task runs (again before each task if the session dies mid-run, and from the pre-run
  state read), reported as `[STOP]` with `account_end.error_code="signed_out"`.
  Nothing ran because of sign-out → exit 4 and result `signed_out`; a mixed run is
  `partial`. `--check-only` still records the state and exits 0.
- **`--strict`** — exit 1 when any task failed, for schedulers that want that signal.
  The default contract is unchanged: 0 means at least one account ran, with per-task
  failures living in `runs/`.
- **Derived User-Agent** — the rewards-app UA is built from the driver's own
  `capabilities["browserVersion"]` instead of a hardcoded Chrome/Edg version that ages
  into a fingerprint mismatch; the exact legacy string remains as the fallback.
- **Profile-lock coverage for setup flows** — `check_selectors.py` already took the lock
  (exit 3 when busy); now `init-config.py` also takes `run_lock` before the first
  sign-in browser (one acquire per process, released on every exit, busy → clear message
  and the sign-in is skipped while configuration continues), and the container `signin`
  service warns before launching Edge when a run holds the profiles.
- **Dependency hygiene** — `numpy` declared as a direct dependency (`mouse_trajectory`
  imports it; it was only present transitively); `ollama` removed (nothing imports it —
  `llm_utils` talks HTTP to OpenAI-compatible endpoints via `requests`); `matplotlib`,
  `pygetwindow`, `keyboard` and `pygame-ce` moved to a Poetry dev group so the Docker
  image can install `--only main`.
- **Testing and CI** — six new test modules (`test_query_sources`, `test_queries`,
  `test_llm_utils`, `test_search_pacing`, `test_signed_out`, `test_user_agent`); suite
  grown to 561 tests (31 skipped). The Windows workflow runs the full suite instead of
  one file, and the lint gate is now
  `ruff check --select E401,E7,E9,F,I,UP,PIE,FURB,PERF` (widened from
  `E9,F63,F7,F82` after the style pass; the remaining default-rule findings are
  deliberate patterns, listed in `SESSION_HANDOFF.md`).
- **`SESSION_HANDOFF.md`** — the session's review index, verification checklist and
  ordered worklist (rows 1–24).

### Changed

- **Default search pacing** raised from a fixed 5.5–7.5 s between queries — the most
  aggressive in the project's peer set — to a jittered 20–40 s with a 30 s round
  cooldown. Comparable tools baseline at ~30 s with jitter and warn against <10 s.
- **docker-compose.yml** declares `REWARDS_ACCOUNTS` on the services, so the documented
  `REWARDS_ACCOUNTS=... docker compose run` one-liner no longer depends on
  shell-environment pass-through.
- **Dockerfile** installs with `poetry install --only main`, making the image header's
  claim ("only what main.py actually reaches") true.
- **README** documents the full exit-code table (0, 1, 2, 3, 4, 130), search pacing and
  risk checks, signed-out behaviour, `--strict`, how to run the tests, and the shared
  profile lock.

### Fixed

- **`.env.example` is copy-safe** — no active `/path/to/...` placeholders (copy-and-run
  crashed on the log path or driver startup), no duplicate `QUERY_SOURCE`, no live
  `REWARDS_BROWSER_TESTS=1`.
- **macOS search-box selection** — Cmd+A instead of Ctrl+A, which selected nothing on
  darwin so every query was appended to the previous one.
- **`llm_utils` resource leak** — `NOUNS` used a bare `open()` that leaked a
  `ResourceWarning` on every import; now a `with` block, and the duplicate `import os`
  is gone.
- **Visual-search image path** is configurable via `VISUAL_SEARCH_IMAGE_PATH` instead of
  editing source.
- **Trailing batch sleep** — the pacing delay no longer runs after the final search of a
  batch; each quota round used to pay one extra 20–40 s wait before going home. The
  risk-indicator check that followed it still runs after every search.
- **Configure-flow lock root** — `init-config.py` now takes the profile lock on the root
  data directory actually being configured (and `manage_accounts` reads its root from
  `.env` through one shared helper, the same read the profile paths use), so the guard
  covers the profiles being opened even when the shell's `USER_DATA_DIR` disagrees.
- **Two loop-closure bugs** found by the lint pass: the quest-readiness lambda in
  `rewards_state` and a mock lambda in `test_quest_steps` now bind their loop variables.
- **Lint-pass cleanups** — `raise exc` → bare `raise` (keeps the original traceback),
  an implicit `Optional` annotation, `exit()` → `sys.exit()`, one-liner statements
  split, unused variables and unpacked names removed, explicit `check=False` on test
  `subprocess.run` calls.

[Unreleased]: https://github.com/freeforall1932-design/rewards-farmer/compare/main...arena/230fe655-rewards-farmer
