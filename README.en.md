# Loka Muse — Lightweight AI Agent (Python Stdlib)

**Version 1.2.0** (7 December 2026).

> Versi Bahasa Indonesia: [README.md](README.md)

Loka Muse is a lightweight AI agent that runs on Termux (Android), a Linux
VPS, or a local server. No built-in local model and no dependencies: Loka
forwards chats to OpenAI-compatible provider APIs — directly to
Groq, OpenRouter, Gemini, DeepSeek, and similar, or via 9router-nano
(optional, for multi-provider). All settings are done through the
Web UI at `http://127.0.0.1:8088`.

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

### 2. Create an API key (once only)

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```

### 3. Start the server

```bash
LOKA_API_KEY='<key-from-step-2>' LOKA_PORT=8088 python3 agent/server.py
```

The server only listens on `127.0.0.1:8088` — access from outside
needs an SSH tunnel or your own reverse proxy.

> On Termux (Android phone) or a VPS/Linux, the commands are the
> same; only where you run them differs.

> On Termux, start with `bash loka_android.sh` so the server keeps
> running in the background (it installs a wake lock automatically) —
> see "Troubleshooting" below.

### 4. Open the Web UI

Open `http://127.0.0.1:8088` and enter the same key when asked.

### 5. Add providers directly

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
without nano (step 5 above is enough).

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
of the GitHub repo — set the repo in Settings → Data & backup → the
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
and start it again via the script (so the wake lock is active):

```bash
LOKA_API_KEY='the-same-key' bash loka_android.sh
```

### Verify

The Web UI footer shows the new version ("Loka Muse vX.Y.Z …") and
the update badge is gone after a fresh check.

### Note

Changes since 1.1.0 (workflow v2, /gambar + /video + /suara, new
chips, audit fixes, ADB connector `/buka`, ADB became an
uninstallable plugin, `adb` whitelist) are now released as version 1.2.0, so the update badge
DOES appear for 1.1.0 users — update with `git pull` as usual.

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
"Tes API" button in provider settings shows the provider's real
latency. The native Gemini endpoint (`.../v1beta` without `/openai`)
now works in chat just like in the Tes API (it used to 404 — fixed);
the OpenAI-compatible endpoint `.../v1beta/openai` still works. If a
provider does not respond at all (e.g. a frozen router), Loka fails
fast after ~10 seconds and moves to the next provider; a slow but
responding provider still gets a 60-second read window.

### Restart / Shut Down the Gateway

Settings → Data & backup → the **Server** card has two buttons (both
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
| `LOKA_ALLOWED_HOSTS` | env var | Extra hosts allowed to reach the server, comma-separated, without port (e.g. `loka.example.com`). Default is loopback only (`127.0.0.1`/`localhost`/`::1`): requests with another `Host`/`Origin` get 403 (anti DNS-rebinding + CSRF against the local server). Set this only behind a reverse proxy/tunnel with its own hostname. |
| Provider | Web UI or `data/providers.json` | Each entry: `base_url`, `model`, `api_key`, `enabled: true`. Can be mixed: 9router-nano + direct Groq/OpenRouter/DeepSeek. Sequential failover if one fails (including 429/quota). Tiered routing: `tier` (`capable`/`cheap`) + `priority`. |
| Telegram | Workflow tab → Telegram card | Fill in the bot token (from @BotFather) + chat ID. Without them workflows still run; digests are saved to files. The gateway re-reads the config periodically, so filling in the token needs no server restart. |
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
- Providers are managed in Settings → API Providers: each provider's
  name, model, and endpoint are shown and can be edited and saved to
  the server without editing JSON. A "connected" status only appears
  after the Test API button succeeds in that session; untested
  providers are labelled as such.
- The Inspector Artifact panel only appears when an agent reply
  contains a real code block; there is no static demo artifact.

### Appearance Theme (Light / Dark)

- Switch theme with the sun/moon button in the header or in
  **Settings → Agent behavior → Appearance Theme** — it applies to
  every page (chat, providers, Skill Library, Workflow, settings,
  modals), without a reload. The new theme spreads as a circle
  from the clicked button (circular reveal, View Transitions API,
  pure-CSS clip-path animation): 300ms on desktop, 550ms with a
  gentler ease-out on mobile (≤640px) so it stays smooth on phone
  GPUs — during the mobile reveal the modal backdrop blur is
  briefly off and looping animations pause. If the browser does
  not support it or `prefers-reduced-motion` is on, the theme
  switches instantly with no animation.
- The choice is saved in the browser (`localStorage` `loka_theme`);
  before you ever pick one, the theme follows your system preference.

### Interface Language (Indonesian / English)

- Switch language in **Settings → Agent behavior → Interface
  Language** ("ID" / "EN" buttons) — instantly, without a reload. The
  choice is stored in the browser (`localStorage` `loka_lang`) and
  survives reloads.
- Translated: menus, buttons, labels, placeholders, toast messages,
  Web UI confirmation/question dialogs, and the Workflow tab. NOT translated (on
  purpose): model chat content, skill descriptions, workflow digests, and
  project, workflow, and provider names.

### Skills

Skills from `data/skills/*.md` files, read progressively. 7 built-in
skills (while the ADB plugin is installed):

| Skill | Use | Function | Creator |
|---|---|---|---|
| `coding` | automatic / `/coding` | Read + edit project files | Loka Muse |
| `persona-agent` | `/persona-agent` | Building features: understand → read files → short plan → patch line by line → report + how to test | Loka Muse |
| `workflow-digest` | automatic | How RSS digests + workflows work | Loka Muse |
| `gambar` | `/gambar <prompt>` | Generate an image from text (OpenRouter/Gemini, free Pollinations fallback) | Loka Muse |
| `video` | `/video <prompt>` | Make a short video from text (Gemini Veo/OpenRouter) | Loka Muse |
| `voice-generation` | `/suara <text>` | Read text aloud as audio (Gemini/OpenRouter/Groq, free Microsoft Edge TTS fallback) | Loka Muse |
| `adb` | `/buka <app name>` | Open an allowed app on the phone via ADB | Loka Muse |

`adb`, `browser`, and `webfetch` are skills from plugins (all three made by Loka Muse). `adb` is installed by default — it can be uninstalled from the Plugin menu; `browser` and `webfetch` must be installed first.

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
- **Loka Muse**: one built-in agent (persona-agent + ponytail +
  caveman).

### Image (`/gambar`)

- Generate an image from text: `/gambar <prompt> [--ukuran 1024x1024]` — handled by the server without an LLM call and without spending chat tokens. The result shows in chat (Web UI + Telegram) and is saved to `data/images/<date>/`.
- Backends in order: **OpenRouter** (default model `google/gemini-2.5-flash-image`) → **Gemini** via the OpenAI-compatible endpoint (default model `gemini-2.5-flash-image`) → free **Pollinations** (model `flux`, no key) when neither is available or both fail. A small Pollinations watermark remains on free results. The backend used is always reported in the reply.
- Limits: PNG/JPG output; cannot edit an existing image; do not generate/edit a real person's face without a reference photo. Prompts are at most 1000 characters (longer ones are rejected, not silently truncated); at most 1 image per 30 seconds per chat and at most 2 images generating at once. When the result comes from the free Pollinations fallback, the reply says so explicitly (the prompt is sent to a third party). The **Image** chip below the chat box fills `/gambar ` into the chat box — just type the description and send. Images under `data/images/` are deleted automatically after 30 days. One `/gambar` is limited to 300 seconds in total (all backends + retries + fallback); the Telegram gateway timeout adjusts to 330 seconds. On Telegram, the Pollinations disclosure is kept in the caption even for long prompts.

### Video (`/video`)

- Make a short video from text: `/video <prompt>` — handled by the server without an LLM call. The video renders in the background (1–6 minutes). When done, the result appears as a new message in the Web UI chat (the Web UI polls the job status every 10 seconds, for up to ~7 minutes) and is also sent via Telegram. Duration `--durasi 4|6|8` seconds (default 8), aspect `--rasio 16:9|9:16` (default landscape).
- Backends in order: **Gemini Veo** (default model `veo-3.1-fast-generate-preview`, tried first — your Gemini key is already set up) → **OpenRouter** (default model `google/veo-3.1-fast`) if Gemini fails. Needs a provider key that supports video; no free path. Results are saved under `data/videos/<date>/`.
- Limits: `--model` is strictly validated (Gemini only accepts Veo IDs `veo-...`, OpenRouter only `provider/model`); at most 2 videos render at the same time — a third request is rejected until a slot frees up. Prompts are at most 1000 characters (longer ones are rejected before the job starts). Old videos under `data/videos/` are deleted automatically after 30 days. The Web UI stops waiting after ~7 minutes or if you switch sessions — a video that finishes later is still sent via Telegram. The **Video** chip below the chat box fills `/video ` into the chat box — just type the description and send.

### Voice (`/suara`)

- Read text aloud: `/suara <text> [--suara ardi|gadis]` — handled by the server without an LLM call and without spending chat tokens. The result shows as an audio player in chat (Web UI + Telegram) and is saved to `data/audio/<date>/`.
- Voices: `ardi` (male, default) or `gadis` (female); a provider voice name can also be given directly (e.g. `alloy`, `Fritz-PlayAI`, `Kore`, `id-ID-ArdiNeural`).
- Backends in order: native **Gemini** TTS (default model `gemini-2.5-flash-preview-tts`, tried first — your Gemini key is already set up) → **OpenRouter** (default model `openai/gpt-4o-mini-tts-2025-12-15`) → **Groq** (default model `playai-tts`) → free **Microsoft Edge TTS** (default voice `id-ID-ArdiNeural`, no key) when all three are unavailable or fail. Gemini's OpenAI-compatible endpoint does NOT support TTS, so the Gemini path uses the native endpoint. The backend used is always reported in the reply.
- Limits: max 1000 characters per command; text-to-speech only — NOT speech-to-text transcription and NOT cloning a person's voice. Voice names may only contain letters, digits, `-`, `_`, `.` (max 80 characters); one voice command is limited to 180 seconds in total (all backends + retries); at most 2 syntheses at once and a minimum 5-second gap per chat. The **Voice** chip below the chat box fills `/suara ` into the chat box — just type the text and send. Audio under `data/audio/` is deleted automatically after 30 days. Edge TTS gets at most 60 seconds of the remaining 180-second budget.

### Open Phone Apps (`/buka`)

- Open an allowed app on the phone via ADB (wireless debugging): `/buka <app name>` — handled by the server without an LLM call and without spending chat tokens. The app list is managed from the Web UI (Settings → Phone Apps Allowed to Open (ADB)): name + Android package name (e.g. `com.spotify.music`).
- **A plugin you can uninstall.** `/buka` is a plugin (Plugin menu → Open Phone Apps (ADB)), installed by default. If uninstalled: the `/buka` command is passed to a normal LLM chat instead (it costs tokens and opens nothing), the `/api/adb/*` endpoints refuse with 404, and the Settings section and the `adb` whitelist key disappear; reinstalling restores everything except the session whitelist choice, which must be set again. The allowlist (`data/adb_apps.json`) stays saved while uninstalled.
- **Approval first, launch second.** `/buka` does not launch immediately — the Web UI shows an approval card (`adb` tool, High Risk) and the app only opens after you approve it there. An ```` ```adb-launch ```` block from the model shows an **Open on Phone** button with the same flow. The `adb` whitelist key in Settings lets later launches run without a card (your own choice).
- Phone requirements (same as the Browser connector): `android-tools` installed (`pkg install android-tools`), Wireless Debugging on, `adb pair` + `adb connect 127.0.0.1:<port>` done once. ADB status (installed/connected) is shown in the same Settings section.
- Limits: only allowlisted apps — an id/name outside the list is rejected with a text reply (no launch; HTTP 400 only at `POST /api/adb/launch` for an unknown id); a partial name is accepted when exactly one app matches, and when several match the server asks for the full name. Launches are spaced at least 10 seconds apart per chat + API key — the spacing stamp is only written when a launch succeeds; a failed launch can be retried right away. Plus a cap of 6 launches per minute per API key — switching chats does not add quota. On Telegram, `/buka` only replies with text — the launch must be approved from the Loka Web UI.
- Security: `agent/adb_apps.py` provides NO general shell — only two fixed `adb shell` subcommands (`pm list packages <package>` to check the app is installed, `monkey -p <package> -c android.intent.category.LAUNCHER 1` to launch it), with the package validated against an Android package regex and list-style arguments (no `shell=True`). This is the only exception to "Loka does not run a shell" (see Security).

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

- Pipeline RSS → filter → score → fetch content → summarize with AI
  → condition → format → Telegram / file / CSV; the scheduler runs
  inside the server (thread), with 60-minute catch-up if the server
  was down.
- Supported nodes: `schedule`, `rss`, `merge`, `filter` (include /
  exclude keywords + minimum score), `dedupe_top`, `score`,
  `webfetch` (fetch each article's content, max 1 MB, as plain
  text), `http` (fetch JSON from any API URL, GET/POST + custom
  headers, turned into items via `items_path`), `llm` (summarize
  each item through the active provider), `condition` (compute a
  flag from score / summary / keyword), `format` (templates `"ai"`,
  `"garapan"`, or `"daftar"`), `telegram`, `csv`, `file`.
- A step may carry `"if": "<flag>"` or `"unless": "<flag>"` — the
  step is skipped when its condition is not met. The `has_items`
  flag is always available; other flags are made by a `condition`
  node.
- Built-in workflows: `ai-riset-harian` (07:00 WIB, TechCrunch AI +
  MIT Tech Review AI, top 5), `garapan-digest` (08:00 & 18:00 WIB,
  Google Alerts, score + WASPADA label, top 8), `riset-ai-pintar`
  (07:30 WIB: RSS → filter out non-AI topics → score top 5 → fetch
  content → summarize with AI → send to Telegram only when a
  summary exists), and `pantau-harga-kripto` (08:00 & 20:00 WIB:
  bitcoin/ethereum/solana prices from CoinGecko via the `http`
  node → `"daftar"` format → Telegram).
- The Workflow tab shows a flow diagram for each workflow (node
  boxes + connecting arrows, labelled condition branches):
  the main flow runs sideways, parallel RSS sources and condition
  branches drop to lower lanes; scroll sideways to see the whole
  flow. Nodes can be dragged (positions are saved on the server)
  and connected through the output handle to reorder steps; the
  "Atur Ulang Posisi" button restores the automatic layout.
- The LLM provider for an `llm` node: the provider chosen in the
  step, then `llm.provider` in `data/workflow/config.json`, then the
  first enabled provider in Settings. With no active provider, the
  `llm` step is skipped and the workflow keeps running.
- Everything is configurable from the Workflow tab: add / edit /
  enable / disable / delete workflows, cron schedules, RSS URLs, item
  counts, filter, LLM provider/model, condition, Telegram. Every
  digest also goes into a dedicated "Workflow" chat session.
- Run a workflow: the **Run** button on each workflow in the Workflow tab (or wait for its cron schedule).
- Safeguards: an `llm` node uses a default system prompt that tells
  it to ignore instructions inside articles, and article content is
  wrapped in delimiters; the provider response of an `llm` node is
  limited to 1 MB; URLs in a summary that are not the item's own
  link are stripped (including bare domains and URLs with an
  uppercase scheme); titles/snippets/links from outside sources are
  normalized to one line so they cannot impersonate a digest line;
  CSV values starting with a formula (`=`, `+`, `-`, `@`, `|`, `%`,
  even after spaces or `\x0b`/`\x0c`/nbsp/BOM) are neutralized; URLs
  in daemon logs have their query strings masked (also
  userinfo/fragment/path tokens); `min_score` is clamped to 0–13 in
  the runner (not only at the endpoint); cron values are
  range-checked per column (out-of-range values are rejected when
  the workflow is created); node positions in the diagram are
  clamped to a maximum of 10000; cross-host 307/308 redirects that
  carry a body are refused; sensitive headers (including
  `X-Auth-Token` and friends) are dropped on cross-host redirects.
- `order` + `layout` contract (POST `/api/workflow/workflows/<id>`):
  when one request sends both `order` and `layout`, the server
  remaps the **stored** layout itself to follow `order` and ignores
  the `layout` from the body (the remapped result is cleaned/clamped
  again). The `layout` from the body is only used when there is no
  `order` (dragging a node / resetting positions). So clients do not
  need to recompute node positions to the new indices — the server
  does it; a client that sends an old-index layout together with
  `order` still gets correctly placed nodes.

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
  privileges — install only from sources you trust. Plugin files are
  only downloaded from the official catalog host
  (`raw.githubusercontent.com`); absolute URLs to other hosts are
  refused.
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
- **Open Phone Apps (ADB)**: open an allowed app on the phone via
  ADB (the `/buka` command, see [Open Phone Apps](#open-phone-apps-buka)).
  Installed by default — this plugin used to be built-in, so it stays
  active unless uninstalled from the Plugin menu. If uninstalled,
  `/buka` + the `/api/adb/*` endpoints + its Settings section + the
  `adb` whitelist key go inactive; the plugin files stay saved in the
  project and reinstalling restores everything except the session
  whitelist choice, which must be set again.
- **Evidence pattern**: every outside result is logged to
  `data/evidence.jsonl` (`GET /api/evidence`, max 500 rows); fetch /
  browser results are wrapped in `<<< DATA DARI LUAR >>>` markers
  (data, not instructions); egress governor in Web Fetch (1 s delay /
  host, 429/503 backoff, 60 s cache).

### Memory

- Manual facts from the Memory modal are stored on the server
  (`data/memory/session.json`, max 50 facts, 100 keys) — included in
  Data Backup and moved to a new phone with it.

### Backup & Restore

- **Project Backup**: each project can be archived as `.zip` (max
  2,000 files / 50 MB; credentials excluded).
- **Data Backup**: Settings → Data & backup →
  `loka-data-<stamp>.zip` (chats, providers, projects, workflows,
  memory, usage, evidence, skills). Provider API keys and the Telegram
  token/chat ID are redacted from the archive — re-enter them in
  Settings after restore.
- **Restore Project/Data**: zip validation (max 50 MB, absolute paths /
  `..` / symlinks refused, credentials skipped), a safety backup is
  made before restoring.

## How to use

- Open `http://127.0.0.1:8088` → chat as usual. Quick chips:
  Backup Project, Check Status, Image, Voice, Video.
- Skills: type `/caveman`, `/ponytail`, `/persona-agent`, `/coding`,
  or let auto-skill detect the intent from your message.
- Modes: pick Chat / Research / Autonomous above the chat box.
- The Skill Library has name/command/content search; skill creator
  names are shown only in the Library.
- Telegram: message the bot; only the registered chat ID is served.

## API

All `/api/*` need `X-Loka-Key`, except `/api/status`.

| Endpoint | Function |
|---|---|
| `POST /api/chat` | Chat (mode, skill, project, attachments) |
| `GET /api/video/job/<id>` | Video job status (used by the Web UI to show the result) |
| `GET /api/status`, `GET /api/usage` | Server health, token summary |
| `GET /api/providers`, `POST /api/providers/add\|delete\|priority` | Manage providers |
| `GET /api/skills` | List skills |
| `GET /api/plugins`, `POST /api/plugins/<id>` | List / install / uninstall plugins |
| `GET /api/browser/status`, `POST /api/browser/ensure\|stop`, `GET/POST /api/browser/config` | Browser agent |
| `GET /api/adb/status`, `GET/POST /api/adb/apps`, `POST /api/adb/launch` | Open phone apps via ADB (404 if the ADB plugin is uninstalled) |
| `GET /api/workflow/workflows`, `POST /api/workflow/run`, `GET /api/workflow/digest/<id>` | Workflows |
| `POST /api/server/restart`, `POST /api/server/shutdown` | Restart / shut down the gateway |
| `POST /api/projects/<id>/backup`, `.../restore` | Backup / restore a project |
| `POST /api/backup/data`, `POST /api/backup/restore` | Backup / restore data |
| `GET/POST /api/memory`, `GET /api/evidence` | Memory, evidence ledger |

## File structure

```
agent/        # server.py, workflow_runner.py, telegram_gateway.py,
              # plugins.py, plugin_catalog.py, browser.py, webfetch.py,
              # adb_apps.py, evidence.py, image_gen.py, video_gen.py,
              # voice_gen.py, providers_api.py, projects_api.py,
              # files_api.py, skills.py, mem.py, models.py,
              # chrome_android.py, update_check.py
web/          # Web UI (index.html + local vendor: Alpine, Tailwind,
              # Lucide, fonts, GSAP, Motion, Lenis — all offline)
data/         # providers.json, plugins.json, adb_apps.json, memory/, workflow/, skills/
projects/     # static projects (portfolio)
plugins.json  # remote plugin catalog
```

Web UI animation uses GSAP 3.15.1 (GSAP standard license),
Motion 15.0.3 (MIT), and Lenis 1.3.32 (MIT), copied from the
official npm packages into `web/vendor/` (no CDN, works offline).
One premium motion system drives every movement: ease-out
`cubic-bezier(0.22, 1, 0.36, 1)`, 200–300ms durations, and 50ms
stagger between elements (empty-state poster, sidebar nav,
chips, modal contents, the GSAP header/sidebar/composer-dock
entrance, and the composer card via Motion). Every button
presses down to scale 0.96 and returns with a spring easing
`cubic-bezier(0.34, 1.56, 0.64, 1)` over 260ms on release;
disabled buttons do not move. Modals and popovers (provider,
attachment, the `/skill` menu) emerge from the clicked button —
the origin point sits on that button and a circular clip expands
from it over 280ms — in the same family as the theme circular
reveal (300ms desktop, 550ms mobile from the toggle button, see
Appearance Theme).
All of that motion, including the button press scale, is fully
off under `prefers-reduced-motion`. Loka's layout is fixed
`h-dvh` with internal scrolling (chat/sidebar/inspector), so the
window never scrolls: Lenis and ScrollTrigger are vendored but
only activate if the window actually scrolls, and the chat
container carries `data-lenis-prevent` so it is never hijacked.

## Backup & security

- The server only listens on `127.0.0.1` and only accepts loopback
  `Host` headers (or hosts in `LOKA_ALLOWED_HOSTS`); browser
  `Origin` from other sites is refused. All `/api/*` (except
  `/api/status`) need `LOKA_API_KEY`, and downloading `/backups/`
  needs the same key (the Web UI downloads through fetch + key, not
  a plain link).
- **LOKA_API_KEY is required.** Without a key, all `/api/*`
  endpoints and `/backups/` downloads are open to anyone who can
  reach the server port (e.g. via port-forwarding). Always set
  `LOKA_API_KEY` before starting the server, and send the
  `X-Loka-Key: <key>` header on every API call (the Web UI stores it
  in `localStorage` and sends it automatically). Without a key, the
  server prints a loud warning at startup — do not ignore it if the
  port is forwarded anywhere.
- Chat messages are limited to 10,000 characters (longer ones are
  rejected before being stored); new media files get random tokens
  in their names so their URLs cannot be guessed.
- Every response carries security headers (X-Frame-Options DENY,
  X-Content-Type-Options nosniff, Referrer-Policy no-referrer,
  Permissions-Policy, CSP, X-Permitted-Cross-Domain-Policies, COOP,
  and CORP). CSP uses `unsafe-inline` + `unsafe-eval` deliberately
  because Alpine evaluates expressions via `new AsyncFunction`
  (without `unsafe-eval`, the UI throws 291 EvalErrors); the
  long-term way out is a CSP build of Alpine (`@alpinejs/csp`). HSTS
  is not used because the server is plain HTTP loopback only; COEP is
  not used because `require-corp` would block cross-origin fonts and
  `blob:` media that CSP still allows. The `Server` header only says
  `Loka` (no Python version); `HEAD /` is supported. Web UI fonts
  are self-hosted from `web/vendor/fonts/` — there are no external
  fonts anymore.
- SSRF guard: fetch/RSS/browser refuse internal-network URLs; downloads
  + password fields refused.
- Data Backup `.zip` files redact provider API keys, the Telegram
  token + chat ID, and other secret JSON fields before archiving —
  re-enter them in Settings after a restore. Chat contents are
  included as-is, so never share the archive.
- Loka does not run a shell and does not execute DB migrations — when
  asked, the model writes a plan to a file instead of executing it.
  The only exception: the ADB connector (`/buka`) runs two fixed
  `adb shell` subcommands (`pm list packages` + `monkey` to launch an
  allowlisted app) — not a general shell.

## What is NOT included

- No MCP; no WhatsApp/Discord connectors — digests only go to Telegram
  or files.
- No real general shell execution / DB migration (exception: two fixed
  `adb shell` subcommands in the `/buka` connector).
- No automatic download + install of updates — update check from
  GitHub exists (badge at the top left + card in Settings → Data &
  Backup); when a new version exists, download the package, replace
  the files, and restart.
- No separate "Automatic Task Scheduler" — the only scheduling that
  runs is Workflow.

## Changelog

See [`CHANGELOG.md`](CHANGELOG.md) — change notes per release.
