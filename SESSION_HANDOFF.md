# Session handoff — review findings & improvement worklist

Branch: `arena/230fe655-rewards-farmer` (base `6d00593` of `main`)
Last full test run: **561 tests, 31 skipped, OK (~22 s)** — `python -m unittest discover -s tests`
PR: **#1** (`arena/230fe655-rewards-farmer` → `main`) — CI green on both workflows through the
latest push (`d1f4d12`), including the widened lint gate and the regenerated poetry lock
(see B for what that verified; the rest of B still needs a Mac / a clean machine / a Compose host).
Lint gate: `ruff check --select E401,E7,E9,F,I,UP,PIE,FURB,PERF src tests` — clean (C7r widened
it; the 117 remaining default-rule findings are deliberate patterns, listed under C7r).
Queue status: **C1, C3, C4, C5r, C7r done**; **C6 and C8 reviewed and deferred** (reasons in
their sections); live/docker checks pending in rows 18–21. A post-queue review of the whole
session found three worklist items (rows 22–24): 22 and 24 are now DONE, 23 (content-based
sign-out detection) stays OPEN pending a live capture — see D.
Review basis: full read of `src/` + `tests/` + CI + Docker + README, compared against
`safarsin/AutoRewarder`, `Hornjin/Microsoft-rewards-dsh`, `cairn-script/Microsoft-Rewards-Bot@ba9082b`,
`HashCheng/microsoft-rewards-checkin`, LobeHub `3dp-distributed-rewards-automation-agent`, ScriptCat script 7354.

**How to use this file:** section A is done (uncommitted — see note), B is verification,
C is the ordered worklist (each item carries its own confidence + fallback), D is the condensed
review index, E is what to steal from peers. When an item in C turns out to be wrong, record the
correction here instead of deleting the item, so the next session does not re-propose it.

---

## A. Completed (committed to PR #1)

All of A1–A10 is committed and pushed on PR #1 (original batch `4bd8806`…`d8e346a`, CI-verification
notes `0b47834`/`6c50702`); the C-queue items landed later as `bfa2f08` (C3), `c3dfbdf` (C4),
`13929c2` (C5r), `ba3e39f` (C1), `9477172` + `d1f4d12` (C7r). Nothing in this file is uncommitted.

1. **`.env.example` — made copy-safe.** Was: active `/path/to/...` placeholders (copy-and-run
   crashed in `log_utils.setup_logging` on the log path, or driver startup on
   `MSEDGEDRIVER_PATH`), duplicate `QUERY_SOURCE` (llm line 1 / trends line 19), active
   `REWARDS_BROWSER_TESTS=1`. Now: everything optional commented with a header explaining why;
   single active `QUERY_SOURCE=trends` (same *effective* value as before, matches Docker default).
2. **`src/rewards_tasks.py` — macOS select-all.** Was `Keys.CONTROL+"a"` (no selection on darwin →
   queries appended to the previous one, silently). Now `Keys.COMMAND` on darwin.
   **Not machine-verified on macOS** → B.
3. **`src/llm_utils.py` — hygiene.** `NOUNS` bare `open()` leaked a `ResourceWarning` on every
   import (seen in test output) → `with` block; duplicate `import os` removed.
   Verified with `-W error::ResourceWarning`.
4. **`.github/workflows/windows-tests.yml` — full suite on Windows.** Was `-p "test_desktop_utils.py"`
   only; the Windows-only code (msvcrt/DPAPI/plist) was never CI'd. Pre-checked for portability:
   browser tests self-skip, golden test normalises CRLF, OS-specific tests carry `skipUnless`
   guards. Fallback if the first PR run is red is written into the workflow comment
   (scope to `test_desktop_utils` + `test_run_lock` + `test_file_replace` + `test_edge_startup`
   + `test_signin`, do NOT silently revert to one file).
   First real run on PR #1: **green** (Windows job 1 m 12 s).
5. **C2 — query backend tests + two robustness fixes (found by them).**
   - New `tests/test_query_sources.py` (25), `tests/test_queries.py` (9),
     `tests/test_llm_utils.py` (23): hermetic, all network patched at the
     `query_sources._fetch` / `requests.post` boundary.
   - **Bug fixed in `src/query_sources.py`:** `wikipedia_topics` did `payload.get(...)` on a
     non-dict JSON body (error array/string) → `AttributeError` escaped the module's
     "degrade rather than raise" contract and could kill a search task; also nested
     non-objects (`mostread` string, `articles` string, non-dict items) and non-string titles.
     Now isinstance-guarded end to end.
   - **Bug fixed in `src/query_sources.py`:** `suggestions` passed non-string opensearch entries
     to `_clean` → `TypeError`. Now filtered.
   - Found while writing tests (not bugs, documented by tests): candidates ≤2 chars are dropped
     by `related_queries` (`len(candidate) > 2`), and `wordlist_queries` returns `random.sample`
     order (tests must compare as sets).
6. **C5 (partial) — profile lock in `src/check_selectors.py`.** New `main()` acquires
   `run_lock.acquire("check_selectors")`, busy → prints a clear message and returns **3**
   (same code as `main.py`), releases in `finally`; original body moved to `_diagnose()`.
   Tests: 3 new in `tests/test_check_selectors.py` (busy→3 without starting a browser, release on
   success, release on raise) + hermetic `run_lock` patches in `run_diagnostic` and in
   `tests/test_edge_startup.py` so tests never touch the real `data-dir`.
   **Remainder of C5 (init-config sign-in loops, container `signin.py`) still open → C5r.**
7. **C7 — `VISUAL_SEARCH_IMAGE_PATH` env override** (`src/rewards_tasks.py`), README sentence
   updated (no longer tells users to edit source), `.env.example` entry, subprocess test added to
   `tests/test_edge_startup.py`.
8. **C7 — README: "Running tests" + "Exit codes" sections** (+TOC entries). Exit codes documented
   as observed: 0 = at least one account ran (task failures live in `runs/`, not the exit code),
   1 = none ran, 2 = config error, 3 = lock busy, 130 = Ctrl-C.
9. **C7 — `docker-compose.yml`: `REWARDS_ACCOUNTS: ${REWARDS_ACCOUNTS:-}` declared explicitly on
   the `rewards-farmer` service** (was only on `signin`), so the README example does not depend on
   shell pass-through. YAML validated by parse (no docker in this sandbox → B).
10. **C7 — ruff correctness gate in `.github/workflows/unit-tests.yml`**
    (`E9,F63,F7,F82` — syntax, undefined names, f-string mistakes, comparisons). Locally clean.
    Full style clean-up (230 findings) is its own follow-up (C7r).

Evidence after A1–A10: **518 / 31 skipped / OK**; ruff gate green; all three YAML files parse.

---

## B. Verify (cheap, needs an environment we do not have here)

| What | How | Where it fails if wrong |
| --- | --- | --- |
| ~~Windows CI full suite (A4)~~ | ✅ **verified on PR #1**: both jobs pass — Ubuntu 49 s (incl. ruff gate), Windows full suite 1 m 12 s | — |
| macOS select-all (A2) | one real run on a Mac; Bing history must show single clean queries | fallback in A2: triple-click + BACKSPACE clear instead of select-all |
| `.env.example` copy-safety (A1) | `cp .env.example .env && python src/main.py --check-only` | should reach Edge, not an OSError trace |
| compose env wiring (A9) | `docker compose config` on a machine with Compose; then `REWARDS_ACCOUNTS=x docker compose run --rm rewards-farmer` must land in the container | if pass-through was never the issue, the explicit mapping is still harmless |
| check_selectors lock (A6) | start a farmer run, then `python src/check_selectors.py` → must exit 3 with the busy message | if lock is too coarse (e.g. you want diagnostics during a run), fall back to read-only detection via `run_lock.status()` instead of acquiring |

---

## C. Worklist (ordered by value; each item self-contained)

### C1. Dependency hygiene — **DONE (2026-12-15, no split needed)**
- **Files:** `pyproject.toml` (numpy in, ollama out, four dev-only packages moved to
  `[dependency-groups] dev`), `poetry.lock` (regenerated with Poetry 2.5.3 — churn contained to
  exactly ollama's exclusive tree: ollama/httpx/httpcore/anyio/sniffio/pydantic/pydantic-core/
  annotated-types/typing-inspection removed, no version bumps anywhere else; numpy now
  `groups = ["main", "dev"]`), `Dockerfile` (`poetry install --only main` so the header's
  "only what main.py reaches" claim is finally true), `src/queries.py` stale comment about the
  ollama package rewritten (llm_utils talks HTTP via requests now).
- **Dev group stays default-installed** (PEP 735 non-optional), so README's plain
  `poetry install` for developers and CI's `poetry install` are unchanged; only the Docker
  image slims down.
- **Verified:** `poetry check --lock` clean; `poetry install --dry-run` shows no
  ollama/httpx/pydantic and correct main/dev placement; 554 tests green, ruff clean; real
  `poetry install` runs on CI's Python 3.12 with this push. **Pending:** `docker compose build`
  + container `--check-only` start (no docker in this sandbox — row 20).
- **Local note:** locking needed a Python ≥3.12; built CPython 3.12.11 from the codeload
  tarball into `/opt/py312` (apt mirrors unreachable, GitHub release assets blocked) and pointed
  Poetry at it — disposable environment, recreate the same way if the lock must change again.

### C3. Search pacing & risk controls — **DONE (2026-12-15, user-approved safe defaults)**
- **Files:** `src/rewards_tasks.py` (`run_search_batch`, `complete_required_searches`,
  `search_interval`, `UnusualActivityDetected`), `src/element_selectors.py`
  (`unusual_activity_warning`, `UNUSUAL_ACTIVITY_*`), `src/run_record.py`, `src/main.py`,
  `tests/test_search_pacing.py` (17 tests), `.env.example`, README.
- **Shipped:** default pacing 20–40 s jittered (`SEARCH_INTERVAL_MIN/MAX`, floor 1 s, inverted
  bounds swapped, unusable values warn + fall back to defaults); `SEARCH_ROUND_COOLDOWN_SECONDS`
  (default 30 s, 0 disables, skipped after the last round); challenge-page detection via URL path
  markers + captcha iframe + distinctive body phrases (query string excluded so searching "captcha"
  ≠ hit) → `[STOP]`, outcome `risk_stop` in `runs/`, counted in stats, run result `partial`,
  remaining tasks keep running.
- **Verified:** 535 tests green (17 new), ruff gate clean. **Live verification pending:** run
  against Bing and check logged timestamps + behaviour on a real banner (no safe way to trigger a
  real challenge page) — see table row 18.

### C4. Fail fast when signed out — **DONE (2026-12-15)**
- **Files:** `src/rewards_tasks.py` (`SignedOutError`, `signed_out_location`,
  `verify_signed_in_state`, `_raise_if_signed_out`, guard + re-raise in `complete_all_tasks`),
  `src/main.py` (state-path raise, `[STOP]` handler, exit 4 / results), `src/run_record.py`
  (`signed_out` stat), `tests/test_signed_out.py` (12 tests), 2 tests in `tests/test_main_plan.py`,
  README exit-code table.
- **Shipped (vs proposal):** the original plan raised only for `login.live.com` out of
  substring-matching fear; the helper now matches **host and path only**, which is the stronger
  signal the proposal wanted — `account.microsoft.com` as the page's host and `/signup` as its
  path cannot be produced by a search query, and a test pins that (`q=signup` reads clean).
  Three stop points: constructor (before any task), before each task (session died mid-run), and
  the pre-run `rewards_state` `signed_out` code (which used to skip as "unreadable" → exit 0).
  `--check-only` still records the state and exits 0 — probing is not a run.
- **Exit rule (documented):** nothing ran **and** ≥1 account signed out → exit 4, result
  `signed_out`; some ran → result `partial`, exit 0; otherwise unchanged (1). `account_end`
  carries `error_code="signed_out"` and `runs/` stats count `signed_out` separately from
  `account_error`.
- **Verified:** 549 tests green (+14), ruff gate clean. **Live check pending:** one real
  signed-out run against Edge (row 19) — the URL/state detection itself is covered by tests.
- **If wrong (false positives abort good runs):** narrow `signed_out_location` to
  `login.live.com` only, or require the URL to hold twice 5 s apart before raising.

### C5r. Profile lock remainder — **DONE (2026-12-15, as proposed)**
- **Files:** `src/init-config.py` (`ensure_profile_lock`, `release_profile_lock`,
  `@releases_profile_lock` on `configure_multi_account` + `manage_accounts`, guards at all
  three `start_driver` sites), `src/signin.py` (`_warn_if_profiles_busy` before launch),
  tests in `tests/test_init_config.py` (3 new) and `tests/test_signin.py` (2 new), README
  lock section.
- **Shipped:** lock acquired lazily at the first sign-in browser (flows that never launch one,
  including all pre-existing tests, touch nothing), one acquire per process (the flock is per
  open file description — re-acquire would wait on ourselves), released on every flow exit
  including Ctrl-C via the decorator; busy → print who holds it and skip that sign-in while the
  configuration continues. `signin.py` warns (does not block) when `run_lock.status()` shows an
  active run, naming the cause before Edge can refuse the profile.
- **Verified:** 554 tests green (+5), ruff gate clean. No live check needed beyond ordinary
  use: busy path is fully mocked in tests.

### C6. Daily-set poll/quiz: verify live, then implement or classify — **DEFERRED 2026-12-15 (reviewed; needs a live account)**
- **Files:** `src/rewards_tasks.py` `complete_bing_daily_set`, `src/element_selectors.py`.
- **Order:** (1) capture the DOM of one poll item (`python src/check_selectors.py` + manual pass);
  (2) if answering is required, add a bounded answer flow after the click; (3) else extend
  `task_failure_report` with a `MANUAL` tag ("needs a human: poll/quiz") so runs report honestly.
- **Confidence:** low without captured DOM — that is why it is not done. Nothing in this item
  is executable from the review sandbox: step 1 needs a signed-in browser on live Bing, and
  steps 2–3 are chosen by what step 1 shows.
- **If wrong (opening already awards):** record evidence here, close the item, no code change.

### C7r. Small remainders — **DONE (2026-12-15, two commits: `9477172` then style pass)**
- **UA from reality:** `rewards_user_agent(capabilities)` builds the desktop UA from
  `capabilities["browserVersion"]` (Edg = full version, Chrome = major as the constant always
  did); absent/unparseable → the exact legacy string, test-pinned in `tests/test_user_agent.py`.
  Wiring: `RewardsTaskUtils.__init__` passes `driver.capabilities`. **Live check pending:**
  header inspection on a real run (row 21).
- **`--strict`:** `RunPlan.strict`, CLI flag, exit 1 when `stats["task_fail"] > 0` and the run
  would otherwise exit 0; recorded result stays `partial` (only the exit code changes). README
  exit table + flags paragraph; 3 tests + 2 CLI-table rows in `tests/test_main_plan.py`.
- **Style pass (own commit):** `ruff check --fix` (113 safe fixes: import sorting, UP, F401,
  F541, PIE, FURB…) plus ~30 manual fixes — including two real B023 loop-closure bindings
  (`rewards_state` quest lambda, `test_quest_steps`), `raise exc` → `raise`, implicit-Optional,
  `exit()` → `sys.exit()`, unused-variable/unpack cleanups. **CI gate widened** from
  `E9,F63,F7,F82` to `E401,E7,E9,F,I,UP,PIE,FURB,PERF` (all verified clean).
- **Deliberately NOT gated (117 findings, documented for future incremental work):**
  BLE001 ×64 and S110/S112 ×12 — broad excepts and try/except-pass are the codebase's
  documented "never raises" contract; B018 ×3 — `driver.title` liveness polls; SIM117 ×28,
  SIM102 ×3, SIM115 ×3 — cosmetic nesting; FLY002 ×2 — fixtures whose strings carry
  explanatory comments; TRY004 (ValueError→TypeError would change an observable type),
  RUF007 (dev-tool zip). E402 excluded because the tests' `sys.path` bootstrap requires
  imports after it.

### C8. Bigger, deliberately deferred — **DEFERRED 2026-12-15 (reviewed; needs design/user decision)**
Each item was re-read after C1/C3/C4/C5r/C7r and none is safely executable here: they need a
live mobile session, a notification-design choice, coordination with upstream PRs, or a docs
scope decision.
- **Mobile search quota** (biggest feature gap; PC+mobile everywhere in the peer set): mobile UA
  phase on the same profile; needs live verification of how Bing attributes it. Not started —
  too much uncertainty to code blind.
- **Notifications** — new `src/notify.py` hooked to `run_record` run_end/task_fail; webhook first.
- **GUI / scheduler** — coordinate with upstream PRs #119/#124 and
  `mardausdennis/rewards-farmer-app`; do not build a third one.
- **`main.py` module globals** (`_plan`, `_account_started`, `_account_ran`) + `quest_steps`
  reaching into `run_record._account`: refactor to a run-context object +
  `run_record.current_account()`. Do after this session's tests so coverage cushions it.
- **Docs pack** — CONTRIBUTING, issue/PR templates (fork currently has issues disabled — decide),
  screenshots/GIFs, releases (the changelog itself is done: `CHANGELOG.md`, added 2026-12-15),
  `docs/troubleshooting.md` built from `src/check_selectors.py` output format.

---

## D. Condensed review index (file → finding), highest value first

| # | File(s) | Finding | Status |
| --- | --- | --- | --- |
| 1 | `.env.example` | live placeholders + duplicate keys crash copy-and-run | DONE (A1) |
| 2 | `src/rewards_tasks.py:737` | aggressive pacing, no banner/risk handling | DONE (C3, live check row 18) |
| 3 | `src/rewards_tasks.py:730` | `Keys.CONTROL` select-all broken on macOS | DONE (A2, verify B) |
| 4 | `src/rewards_tasks.py:134` | signed-out run warns then fails every task | DONE (C4, live check row 19) |
| 5 | `src/check_selectors.py` | no `run_lock` | DONE (A6) |
| 5b | `src/init-config.py`, `src/signin.py` | no `run_lock` | DONE (C5r) |
| 6 | `src/rewards_tasks.py:107` | hardcoded spoofed UA ages + fingerprint mismatch | DONE (C7r, live check row 21) |
| 7 | `src/rewards_tasks.py` daily set | no poll/quiz answer flow | C6 (needs live DOM) |
| 8 | `pyproject.toml` / `poetry.lock` | numpy undeclared, `ollama` unused, dev deps in runtime | DONE (C1; docker check row 20) |
| 9 | `.github/workflows/windows-tests.yml` | Windows CI ran one file | DONE (A4, verify B) |
| 10 | `src/queries.py`, `src/query_sources.py`, `src/llm_utils.py` | no tests | DONE (A5) |
| 10b | `src/query_sources.py` | non-raise contract broken for odd JSON bodies | DONE (A5) |
| 11 | `.github/workflows/*` | no lint/format/type/coverage gate | PARTIAL (A10 correctness + C7r style families E401/E7/F/I/UP/PIE/FURB/PERF; format/type/coverage remain) |
| 12 | `src/llm_utils.py` | leaked file handle + dup import | DONE (A3) |
| 13 | `README.md` | no Testing/exit-code docs; no CONTRIBUTING/screenshots/releases | PARTIAL (A8; docs pack in C8) |
| 14 | `src/rewards_tasks.py:23` | visual-search image path required editing source | DONE (A7) |
| 15 | `src/main.py:24-26`, `src/quest_steps.py:51` | module globals + private ContextVar reach-in | C8 |
| 16 | `docker-compose.yml`, `Dockerfile` | implicit `REWARDS_ACCOUNTS`; root user | PARTIAL (A9 compose; non-root in C7r/C8) |
| 17 | `src/main.py` exit codes | task failures invisible to schedulers (exit 0) | DONE (C7r `--strict`) |
| 18 | C3 pacing + banner detection | new 20–40 s pacing and risk stop are unit-tested only | LIVE CHECK pending: timestamps between searches in a real run; banner branch against a challenge page (cannot be triggered safely on demand) |
| 19 | C4 signed-out stops | three stop points + exit 4 are unit-tested only | LIVE CHECK pending: run once against a profile signed out of rewards.bing.com; expect `[STOP]` before any task and exit 4 |
| 20 | C1 docker path | `poetry install --only main` + slimmed lock not built here | PENDING: `docker compose build` then `python src/main.py --check-only` in the container (no docker in the review sandbox; CI does not build the image) |
| 21 | C7r derived UA | UA now from `capabilities["browserVersion"]`, unit-tested | LIVE CHECK pending: one real run, inspect the `User-Agent` header Edge actually sends |
| 22 | `src/rewards_tasks.py` `run_search_batch` | the pacing sleep ran after the **last** search of every batch too, so each quota round paid one extra 20–40 s wait before navigating home | DONE (queries materialised so the last one is known; sleep skipped only there, risk check kept after every search; test pins 3 searches → 2 sleeps + 4 risk checks) |
| 23 | `src/rewards_state.py` + `src/rewards_tasks.py` sign-out detection | every detector is host/redirect-based (`rewards_state` only labels `signed_out` when the host left rewards.bing.com; a sign-in wall that *stays* on rewards.bing.com reads as `page_blank`, and default runs rely on the constructor URL check alone) | OPEN (medium, pre-existing — C4 added stop points, not detection power): content-based check (e.g. a visible sign-in CTA) in `verify_signed_in_state`, chosen by a live capture of a wall that does not redirect |
| 24 | `src/init-config.py` `ensure_profile_lock` | the configure flow locked `run_lock.lock_dir()` (env/default root), not the root data directory the user just chose — if `.env`'s `USER_DATA_DIR` differs from the default, the friendly guard did not cover the profiles being opened | DONE (`ensure_profile_lock(directory=)` passes the root to both `acquire` and `status`; configure passes the chosen root, manage passes the new `configured_root()` helper — the same `.env` read the `Account` paths use, correct even when the shell env disagrees; tests pin `directory=` on the happy and busy paths) |

## E. Peer takeaways worth stealing (one line each)

- **AutoRewarder**: mobile searches, packaged installer, stats/history UI over data we already
  write (`runs/*.jsonl`), lint/mypy/pre-commit + badges.
- **Hornjin**: captcha/manual-login takeover, notifications (Discord/Telegram/ntfy),
  per-account proxy, failure diagnostics (screenshot + page dump), cron story, locale files.
- **cairn@ba9082b**: `docs/` suite (troubleshooting, selectors-reference, scheduler),
  release automation, redeem-goal/double-points tasks.
- **HashCheng**: `status`/`test` subcommands, documented exit-code contract, interval risk
  guidance in the README.
- **LobeHub MCP agent** (scaffold — design only): rate limiter, query entropy,
  unusual-activity banner → safe mode, risk scoring; MCP tool surface only if agent-driving is
  wanted.
- **ScriptCat 7354**: one-click distribution, multi-region + membership-level awareness,
  "needs manual" card classification instead of retry/fail, auto-claim of pending points.
