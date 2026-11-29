# Loka Muse — Lightweight AI Agent (Python Stdlib)

**Version 1.1.0** (28 November 2026).

> Versi Bahasa Indonesia: [README.md](README.md)

Loka Muse is a lightweight AI agent that runs on Termux (Android), a Linux
VPS, or a local server. No built-in local model and no dependencies: Loka
forwards chats to OpenAI-compatible provider APIs — directly to
Groq, OpenRouter, Gemini, DeepSeek, and similar, or via 9router-nano
(optional, for multi-provider). All settings are done through the
Web UI at `http://127.0.0.1:8088`.

> Built from an open-source base that has been fixed and developed
> further.

## Table of contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Updating Loka](#updating-loka)
- [Configuration](#configuration)
- [Features](#features)
- [How to use](#how-to-use)
- [API](#api)
- [File structure](#file-structure)
- [Backup & security](#backup--security)
- [What is NOT included](#what-is-not-included)
- [Changelog](#changelog)

## Requirements

- Python 3 (stdlib only, no `pip install`)
- An OpenAI-compatible provider API (direct, or via 9router-nano)
- Optional: Android 11+ with Chrome + wireless debugging (Browser
  plugin), a Telegram bot (workflow digests)

## Installation

Follow these steps to run Loka:

### 1. Get the code

```bash
git clone https://github.com/Hunters-z/Project-Loka
cd Project-Loka
```

Or download the ZIP from https://github.com/Hunters-z/Project-Loka
and extract it.

### 2. Requirements

- Python 3 (stdlib only, no `pip install`).
- An OpenAI-compatible provider API (direct, or via 9router-nano —
  see the optional section below).

### 3. Create an API key (once only)

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

### 4. Start the server

```bash
LOKA_API_KEY='<key-from-step-3>' LOKA_PORT=8088 python3 agent/server.py
```

The server only listens on `127.0.0.1:8088` — access from outside
needs an SSH tunnel or your own reverse proxy.

> On Termux (Android phone) or a VPS/Linux, the commands are the
> same; only where you run them differs.

> On Termux, start with `bash loka_android.sh` so the server keeps
> running in the background (it installs a wake lock automatically) —
> see "Troubleshooting" below.

### 5. Open the Web UI

Open `http://127.0.0.1:8088` and enter the same key when asked.

### 6. Add providers directly

Add providers in the Web UI (or in `data/providers.json`):

| Provider | `base_url` | Notes |
|---|---|---|
| Groq | `https://api.groq.com/openai/v1` | API key from Groq |
| OpenRouter | `https://openrouter.ai/api/v1` | API key from OpenRouter |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | Model `gemini-3.5-flash-lite` tested working |
| DeepSeek | `https://api.deepseek.com/v1` | API key from DeepSeek |

Each provider needs its own `api_key`. Failover runs in order
automatically if one fails (including 429/quota).

### Optional extra: 9router-nano for multi-provider

9router-nano is an OPTIONAL extra router — useful if you want to
route many providers through a single endpoint. Loka works fine
without nano (step 6 above is enough).

To download, build, and run nano, follow the Quick start in its
repo: https://github.com/Hunters-z/9Router-nano (build needs
Go 1.27+ + Bun; nano listens on :20128; the dashboard's first login
password is `123456` — change it).

Once nano is running, only the Loka side needs setting up:

- In the nano dashboard, create a Provider **NODE** and then a
  **CONNECTION** under it — a Node alone is not routable; without
  a Connection, chats return 502. Note the API key from the nano
  dashboard.
- In Loka's provider settings, add a provider pointing at nano:

  - `base_url`: `http://127.0.0.1:20128/v1`
  - `model`: as exposed by nano (for example `<provider>/<model>`)
  - `api_key`: the nano API key from the dashboard

Providers can be mixed: 9router-nano + direct providers together.

### Browser agent plugin (optional)

The Browser Agent plugin lets Loka open web pages through a Chrome you
already have — via ADB + CDP on a phone, or a local Chrome with remote
debugging on desktop/VPS. No Chromium/Node/Playwright needed.

**Install:** Web UI → Plugin menu → find **Browser Agent** → Install.
No server restart needed. After installing, the `browser` skill appears
and `/browser` works.

**Requirements:**

- **Phone (Chrome Android):** Android 11+ with wireless debugging
  enabled once (Settings → Developer options). Pair once, then connect
  and forward:

```bash
adb pair 127.0.0.1:<pairing-port> <code>
adb connect 127.0.0.1:<debug-port>
adb forward tcp:9222 localabstract:chrome_devtools_remote
```

  The debug port changes every time wireless debugging is restarted —
  read the new port from the wireless debugging menu. Full 3-step
  guide: [`CHROME-ANDROID-TEST.md`](CHROME-ANDROID-TEST.md). Remove
  the forward when done: `adb forward --remove tcp:9222`.

- **Desktop / VPS:** start Chrome with `--remote-debugging-port=9222`;
  Loka connects to `127.0.0.1:9222` directly (no ADB needed).

**Test:** `curl http://127.0.0.1:9222/json/version` should return Chrome
JSON; then `POST /api/browser/ensure` (header `X-Loka-Key`) should
return `{"ok": true, "browser": "Chrome/..."}` — or in Termux,
`python3 agent/chrome_android.py ensure`.

**Limits:** blocks downloads, password fields, and local URLs; at most
3 rounds, 8 actions per block, 120 seconds.

## Updating Loka

### Checking for updates

Loka compares the local `VERSION` with the `VERSION` file at the root
of the GitHub repo — set the repo in Settings → Data & Backup → the
"Update Loka" card (e.g. `Hunters-z/Project-Loka`). When a new version
exists, an **"Update vX.Y.Z"** badge appears at the top left; click it
to open the update card. Re-checked at most once an hour; the
**"Check Update"** button forces a fresh check. There are no automatic
updates — Loka never downloads and installs an update by itself.

### Update with git pull (recommended)

```bash
cd Project-Loka
git pull
```

Then restart the server: stop it (Ctrl+C), then start it again with
the same `LOKA_API_KEY` as during installation:

```bash
LOKA_API_KEY='<same-key>' LOKA_PORT=8088 python3 agent/server.py
```

### Update with the ZIP

1. Download the latest ZIP from https://github.com/Hunters-z/Project-Loka.
2. Extract it, then overwrite your old Loka files — EXCEPT the `data/`
   directory.
3. Keep `data/` so nothing is lost: `data/providers.json` (providers +
   API keys), `data/memory/`, `data/workflow/`, `data/plugins.json`.
   The server API key (`LOKA_API_KEY`) is not in a file — it lives in
   the start command.
4. Restart the server as above.

### Termux

Same git pull as above; to restart, stop the server (Ctrl+C in Termux)
and run the same start command again.

### Verify

The Web UI footer shows the new version ("Loka Muse vX.Y.Z …") and
the update badge is gone after a fresh check.

### Note

The latest UI-fix release is still version 1.1.0, so the update badge
does NOT appear for it — update manually with `git pull` this time.
From the next release that raises the version number, the badge will
appear as usual.

## Troubleshooting

### The server stops when Termux is in the background

Android freezes backgrounded apps (Doze / battery optimization / app
standby), so the server stops even though Termux still looks alive.
What to do:

1. Start the server with `bash loka_android.sh` (not `python3
   agent/server.py` directly). The script installs a
   `termux-wake-lock` before the server starts and releases it when
   the server stops — it needs the `termux-api` package
   (`pkg install termux-api`). Without `termux-wake-lock` the script
   still runs, just unprotected.
2. Turn off battery optimization for Termux: Settings → Apps →
   Termux → Battery → **Unrestricted**.
3. Lock Termux in the recent-apps screen (lock icon) so it is not
   swept away when clearing apps.
4. On Xiaomi / Oppo / Vivo / Samsung phones, which aggressively kill
   background apps, also enable **autostart** / **run in background**
   permission for Termux if your settings have it.

A wake lock is not an absolute guarantee — Android can still kill the
process in extreme conditions (e.g. out of memory). Workflow /
scheduler progress that stopped while the server was down resumes
when the server runs again (schedules missed by up to 60 minutes are
still caught up).

### "API Key Salah" / unauthorized failure

It means the key in the browser (`localStorage loka_api_key`) does
not match the `LOKA_API_KEY` used when the server was started. Since
this fix, the UI automatically asks for the key again as soon as the
server answers 401: the old key is discarded, a prompt for the new
key appears, and the failed call is retried once. If the prompt is
cancelled, there is no loop — reload the page to try again. Make sure
the key you enter matches the `LOKA_API_KEY` in the server start
command exactly. A server started without `LOKA_API_KEY` stays open
with no prompt.

### Chats to Gemini feel slow

Measured: Loka itself adds only ~5 ms per chat — the time is spent
on the network/provider side (internet to Gemini, or the 9router-nano
hop if you use one). Make sure the server is not being frozen by
Android (see above) and that the provider actually responds; the
"Test API" button in provider settings shows the provider's real
latency. The native Gemini endpoint (`.../v1beta` without `/openai`)
now works in chat just like in the Test API (it used to 404 — fixed);
the OpenAI-compatible endpoint `.../v1beta/openai` still works. If a
provider does not respond at all (e.g. a frozen router), Loka fails
fast after ~10 seconds and moves to the next provider; a slow but
responding provider still gets a 60-second read window.

### Restart / Shut Down the Gateway

Settings → Data & Backup → the **Server** card has two buttons (both
ask for confirmation first):

- **Restart Gateway** — the server stops briefly and comes back in
  place (same PID, same key and data, chats are stored on disk). The
  UI waits for the server to answer again (up to ~30 seconds) and then
  shows "Gateway nyala lagi". If the server does not come back, check
  Termux whether the process is still running.
- **Shut Down Gateway** — the server stops completely; the Web UI
  cannot be used until the server is started again. To start it again,
  run in Termux from the Loka Muse folder: `./loka_android.sh`, then
  open `http://127.0.0.1:8088`.

Both actions use the `POST /api/server/restart` and
`POST /api/server/shutdown` endpoints, which require the same
`X-Loka-Key` as the other `/api` endpoints.

## Configuration

| Setting | How | Notes |
|---|---|---|
| `LOKA_API_KEY` | env var | Key for all `/api/*` except `/api/status` (header `X-Loka-Key` or `Authorization: Bearer <key>`). Without a key, the API stays open on localhost + a warning in the log. The UI asks for the key once, then stores it in localStorage; if the key is wrong, the server answers 401 and the UI asks for the key again (see Troubleshooting). |
| `LOKA_PORT` | env var | Server port, default `8088`. |
| Provider | Web UI or `data/providers.json` | Each entry: `base_url`, `model`, `api_key`, `enabled: true`. Can be mixed: 9router-nano + direct Groq/OpenRouter/DeepSeek. Sequential failover if one fails (including 429/quota). Tiered routing: `tier` (`capable`/`cheap`) + `priority`. |
| Telegram | Workflow tab → Telegram card | Fill in the bot token (from @BotFather) + chat ID. Without them workflows still run; digests are saved to files. |
| Gemini | OpenAI-compatible provider | Endpoint `https://generativelanguage.googleapis.com/v1beta/openai`, model `gemini-3.5-flash-lite` tested working. |

## Features

### Chat

- Multi-provider + sequential failover, tiered routing, last 10
  messages of history, system prompt + temperature from settings.
- Token ledger: every chat is logged to `data/usage.jsonl` (date,
  provider, model, tokens); summary at `GET /api/usage`.
- Real file attachments: text file contents are read (max 100 KB/file,
  200 KB total, max 5 files); non-text files stay name + size only.
- Execution modes: **Chat** (one answer, no tools), **Research**
  (web tools only), **Autonomous** (full loop, all tools).

### Skills

Skills from `data/skills/*.md` files, read progressively. 3 built-in
skills:

| Skill | Use | Function | Creator |
|---|---|---|---|
| `coding` | automatic / `/coding` | Read + edit project files | Loka Muse |
| `persona-agent` | `/persona-agent` | Building features: understand → read files → short plan → patch line by line → report + how to test | Loka Muse |
| `workflow-digest` | automatic | How RSS digests + workflows work | Loka Muse |

Plus `browser` and `webfetch` if their plugins are installed (both made
by Loka Muse).

Additional skills — their creators are listed in the Skill Library
(Settings), as a mark of respect:

| Skill | Creator |
|---|---|
| 13 superpowers sub-skills (`brainstorming`, `writing-plans`, `executing-plans`, `test-driven-development`, `systematic-debugging`, `verification-before-completion`, `subagent-driven-development`, `dispatching-parallel-agents`, `finishing-a-development-branch`, `using-git-worktrees`, `writing-skills`, `requesting-code-review`, `receiving-code-review`) | obra — [github.com/obra/superpowers](https://github.com/obra/superpowers) |
| `security-audit` | Cloudflare — [github.com/cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) |
| `hallmark` | Nutlope — [github.com/Nutlope/hallmark](https://github.com/Nutlope/hallmark) |
| `frontend-design` | Anthropic — [github.com/anthropics/skills](https://github.com/anthropics/skills) |
| `anti-slop` | miqdadbadjuber — [github.com/miqdadbadjuber/anti-slop](https://github.com/miqdadbadjuber/anti-slop) |
| `humanizer` | blader — [github.com/blader/humanizer](https://github.com/blader/humanizer) |
| `architecture-diagram-generator` | cocoon-ai — [github.com/cocoon-ai/architecture-diagram-generator](https://github.com/cocoon-ai/architecture-diagram-generator) |
| `caveman` | JuliusBrussee — [github.com/JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) |
| `ponytail` | DietrichGebert — [github.com/DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) |

- **Auto-skill**: the server detects intent from the message (build
  code → persona-agent + coding; short answer → caveman; etc.). An
  explicit `/slug` call always wins and is singular.
- **Loka Agent**: one built-in agent (persona-agent + ponytail +
  caveman).

### Project

- **Project picker** ("Active Project" button): the project context is
  attached to the system prompt.
- **Read + edit project files**: the model asks for file contents via
  ```` ```read ```` blocks (max 5 files, max 3 rounds); edits are
  line-by-line PATCHes (```` ```patch ```` blocks, old text must match
  exactly once). The **Apply code to project files** button applies a
  patch after confirmation — an approval card in the UI guards this
  mutation; the old version becomes `.bak`. On Telegram, patches are
  sent as text (apply from the Web UI).
- Limits: all paths inside the project folder; binary files and
  credentials (.env/.pem/.key) are refused.
- **Portfolio**: static site `projects/portfolio-loka/`, served at
  `/projects/<name>/`.

### Workflow (scheduled RSS digests)

- Pipeline RSS → score → format → Telegram / file / CSV; the scheduler
  runs inside the server (thread), with 60-minute catch-up if the
  server was down.
- Built-in workflows: `ai-riset-harian` (07:00 WIB, TechCrunch AI + MIT
  Tech Review AI, top 5) and `garapan-digest` (08:00 & 18:00 WIB,
  Google Alerts, score + WASPADA label, top 8).
- Everything is configurable from the Workflow tab: add / edit /
  enable / disable / delete workflows, cron schedules, RSS URLs, item
  counts, Telegram. Every digest also goes into a dedicated "Workflow"
  chat session.
- The **Run Workflows** chip runs all active workflows right now.

### Plugin

- Built-in catalog in `agent/plugins.py`; registry in
  `data/plugins.json` (`GET /api/plugins`, `POST /api/plugins/<id>`).
  Install/uninstall without restarting the server.
- **Remote plugin catalog** — the Plugin menu reads `plugins.json` at
  the root of the GitHub repo (same repo as update checks; 1-hour
  cache, failure = built-ins only). New plugins appear in the menu
  without an app update. Installing a remote plugin = downloading its
  files (only `.py` under `agent/` and `.md` under `data/skills/`,
  max 10 files @ 200 KB, UTF-8 content) + recording it in the
  registry. Skills brought by a plugin (`data/skills/<id>.md`) work
  immediately via `/slug` and show in the skill menu without restart
  (the skill list is re-read from disk on every call; skills from
  uninstalled plugins are hidden). Plugin code runs with Loka's full
  privileges — install only from sources you trust.
- **Browser Agent**: uses Chrome already on the phone via ADB + CDP
  (`127.0.0.1:9222`), without Chromium/Node/Playwright. Actions:
  goto/extract/click/type/shot (max 3 rounds, 8 actions/block, 120
  seconds). Lightweight (images/fonts/media/CSS blocked) and safe
  (downloads, password fields, and local URLs refused). See
  [Browser agent plugin](#browser-agent-plugin-optional) for
  installation.
- **Web Fetch**: fetch a page as text without a browser (stdlib, SSRF
  guard). Used first when a message contains a URL; Browser is used
  when Web Fetch is not installed or `/browser` is explicit.
- **Evidence pattern**: every outside result is logged to
  `data/evidence.jsonl` (`GET /api/evidence`, max 500 rows); fetch /
  browser results are wrapped in `<<< DATA DARI LUAR >>>` markers
  (data, not instructions); egress governor in Web Fetch (1 s delay /
  host, 429/503 backoff, 60 s cache).

### Memory

- Manual facts from the Memory modal are stored on the server
  (`data/memory/session.json`, max 50 facts, 100 keys) — included in
  Data Backup and moved to a new phone with it.

### Update

- **Update check from GitHub** — Loka compares the local `VERSION`
  with the `VERSION` file at the repo root (Settings → Data & Backup →
  fill in the repo `owner/name`). When a new version exists, an
  **"Update vX.Y.Z"** badge appears at the top left, next to the Loka
  Muse title; when there is no update (or no repo filled in), the badge
  stays hidden. Re-checked at most once an hour; the "Check Update"
  button forces a fresh check. Updates are still manual: download the
  new package from GitHub, replace the files, then restart the server.
  See [Updating Loka](#updating-loka).

### Backup & Restore

- **Project Backup**: each project can be archived as `.zip` (max
  2,000 files / 50 MB; credentials excluded).
- **Data Backup**: Settings → Data & Backup →
  `loka-data-<stamp>.zip` (chats, providers, projects, workflows,
  memory, usage, evidence, skills).
- **Restore Project/Data**: zip validation (max 50 MB, absolute paths /
  `..` / symlinks refused, credentials skipped), a safety backup is
  made before restoring.

## How to use

- Open `http://127.0.0.1:8088` → chat as usual. Quick chips:
  Backup Project, Deep Research, Summarize This Chat, AI News Summary,
  Run Workflows, Check Status.
- Skills: type `/caveman`, `/ponytail`, `/persona-agent`, `/coding`,
  or let auto-skill detect the intent from your message.
- Modes: pick Chat / Research / Autonomous above the chat box.
- Telegram: message the bot; only the registered chat ID is served.

## API

All `/api/*` need `X-Loka-Key`, except `/api/status`.

| Endpoint | Function |
|---|---|
| `POST /api/chat` | Chat (mode, skill, project, attachments) |
| `GET /api/status`, `GET /api/usage` | Server health, token summary |
| `GET /api/providers`, `POST /api/providers/add\|delete\|priority` | Manage providers |
| `GET /api/skills` | List skills |
| `GET /api/plugins`, `POST /api/plugins/<id>` | List / install / uninstall plugins |
| `GET /api/browser/status`, `POST /api/browser/ensure\|stop`, `GET/POST /api/browser/config` | Browser agent |
| `GET /api/workflow/workflows`, `POST /api/workflow/run`, `GET /api/workflow/digest/<id>` | Workflows |
| `POST /api/projects/<id>/backup`, `.../restore` | Backup / restore a project |
| `POST /api/backup/data`, `POST /api/backup/restore` | Backup / restore data |
| `GET/POST /api/memory`, `GET /api/evidence` | Memory, evidence ledger |

## File structure

```
agent/        # server.py, workflow_runner.py, telegram_gateway.py,
              # plugins.py, browser.py, webfetch.py, evidence.py, ...
web/          # Web UI (index.html + local vendor)
data/         # providers.json, plugins.json, memory/, workflow/, skills/
projects/     # static projects (portfolio)
```

## Backup & security

- The server only listens on `127.0.0.1`; all `/api/*` (except
  `/api/status`) need `LOKA_API_KEY`.
- SSRF guard: fetch/RSS/browser refuse internal-network URLs; downloads
  + password fields refused.
- Backup `.zip` files contain API keys + the Telegram token as-is —
  keep them safe, never share them.
- Loka does not run a shell and does not execute DB migrations — when
  asked, the model writes a plan to a file instead of executing it.

## What is NOT included

- No MCP; no WhatsApp/Discord connectors — digests only go to Telegram
  or files.
- No real shell execution / DB migration.
- No automatic download + install of updates — update check from
  GitHub exists (badge at the top left + card in Settings → Data &
  Backup); when a new version exists, download the package, replace
  the files, and restart. The remote plugin catalog exists (the Plugin
  menu reads `plugins.json` from the repo).
- No separate "Automatic Task Scheduler" — the only scheduling that
  runs is Workflow.

## Changelog

See [`CHANGELOG.md`](CHANGELOG.md) — change notes per date, from the
first fixes to the latest chips.
