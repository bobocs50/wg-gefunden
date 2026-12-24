<img src="assets/readme/hero.svg" width="100%" alt="Fresh listings from WG-Gesucht and Kleinanzeigen enter one after the other. Three are dimmed and slide away with the reason (wrong district, over rent cap, outside date window), the fourth passes the hard filters, gets a match score and arrives as a Telegram alert on a phone.">

<div align="center">
<h1>WG-Gesucht Agent</h1>

<p>
  <b>One feed. One filter pass. Only listings you actually care about.</b><br/>
  WG-Gesucht + Kleinanzeigen crawlers, deterministic filtering, optional AI scoring, Telegram delivery.
</p>

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" />
  <img alt="Playwright" src="https://img.shields.io/badge/Playwright-Chromium-2EAD33?logo=playwright&logoColor=white" />
  <img alt="Telegram" src="https://img.shields.io/badge/Telegram-Alerts-26A5E4?logo=telegram&logoColor=white" />
  <img alt="License" src="https://img.shields.io/badge/License-MIT-blue.svg" />
</p>

<img src="assets/screen1.png" alt="Input and filter setup screen" width="720" />

</div>

## What It Does

A renter answers a few questions about city, budget and dates. The bot reads:

- WG-Gesucht rooms and flats
- Kleinanzeigen flats, if you switch that on

Then it:

- reads the public search (or uses your WG-Gesucht account, if you want)
- opens fresh listings with Playwright
- skips what it has already seen
- applies deterministic hard filters
- optionally runs AI analysis on shortlist results
- sends compact Telegram alerts

Result: one low-noise apartment/WG deal feed instead of manual tab-refreshing across multiple sites.

## Why This Exists

This is exactly how I found my apartment for my internship in Hamburg. WG-Gesucht and Kleinanzeigen move fast — competitive listings are gone within hours. Manually refreshing tabs across two sites doesn't scale, and naive RSS-style alerts flood you with junk. Hard filters first (rent, dates, districts) then optional AI scoring on the shortlist gives you a clean, low-noise feed.

> Built and tested against Hamburg. Any WG-Gesucht city URL should work — only Hamburg is regularly verified.

## System Flow

<img src="assets/readme/flow.svg" width="100%" alt="One run of the bot as six stations on a rail: session, crawl, dedupe, filter, AI score, alert. A dot moves from station to station and each card is checked off when the dot arrives.">

```mermaid
flowchart LR
    A[🔐 Optional login] --> B1[🕷 Read WG-Gesucht pages]
    B2[🕷 Read Kleinanzeigen pages] --> C[💾 Skip seen IDs]
    B1 --> C
    C --> D[🧪 Deterministic filters]
    D --> E{🤖 AI enabled?}
    E -- yes --> F[AI shortlist scoring]
    E -- no --> G[Skip AI]
    F --> H[📨 Telegram alerts]
    G --> H
    H --> J[💾 Save as seen after delivery]
    J --> I[📊 Run stats]
```

<details>
<summary><b>Architecture Map</b> (for contributors)</summary>

```mermaid
flowchart TB
    subgraph Config
      ENV[".env<br/>Secrets"]
      TOML["config.toml<br/>Filters + profile"]
    end

    subgraph Start
      START["start.py<br/>questions, preview, loop"]
      MAIN["main.py<br/>one check, for cron"]
      KA[scripts/kleinanzeigen_scan.py]
    end

    subgraph Core
      SETUP[src/setup.py]
      RUN[src/runner.py]
      AUTH[src/auth.py]
      CRAWLER[src/crawler.py]
      KAR[src/kleinanzeigen.py]
      PIPE[src/pipeline.py]
      FILTERS[src/filters.py]
      AI[src/ai.py]
      TG[src/telegram.py]
      SEEN[src/seen.py]
      STATS[src/stats.py]
      HEALTH[src/health.py]
    end

    subgraph Optional Tools
      UI["scripts/ui.py<br/>Streamlit editor"]
      LOGIN[scripts/login.py]
      HEART[scripts/heartbeat.py]
    end

    START --> SETUP --> TOML
    SETUP --> ENV
    START --> RUN
    MAIN --> RUN
    KA --> RUN
    RUN --> AUTH --> CRAWLER --> PIPE
    RUN --> KAR --> FILTERS
    PIPE --> FILTERS
    PIPE --> AI
    PIPE --> TG
    PIPE --> SEEN
    RUN --> STATS
    RUN --> HEALTH --> TG
    UI --> TOML
    LOGIN --> AUTH
    HEART --> STATS
```

</details>

## Quick Start

<img src="assets/readme/setup.svg" width="100%" alt="A terminal types the Quick Start commands one after the other: git clone, pip install -r requirements.txt, python start.py. Then the first MATCH appears.">

You need Python `3.11` or newer, git, and Telegram on your phone or computer.

**macOS and Linux**

```bash
git clone https://github.com/bobocs50/wggesucht.git
cd wggesucht
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python start.py
```

**Windows** (PowerShell)

```powershell
git clone https://github.com/bobocs50/wggesucht.git
cd wggesucht
py -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
venv\Scripts\python start.py
```

The first start asks for your city, rooms or flats, the highest rent and your move-in dates. Then it helps you create a Telegram bot, sends you a test message, and shows what matches right now and why the rest does not. After that it checks every 20 to 30 minutes for as long as the window is open. Stop it with `Ctrl+C`.

Next time, only the last command is needed (on macOS and Linux, run `source venv/bin/activate` in the folder first).

| Command | What it does |
|---|---|
| `python start.py` | Asks what is missing, then keeps checking |
| `python start.py --setup` | Asks all questions again |
| `python start.py --once` | Checks one time and stops |

<p align="center">
  <img src="assets/screen_message.png" alt="Telegram match notification example" width="420" />
</p>

### Telegram bot token and chat id

`start.py` leads you through this and finds the chat id by itself. By hand it goes like this:

1. In Telegram, open the chat with [@BotFather](https://t.me/BotFather), send `/newbot` and answer its two questions. It replies with the **token**. Treat it like a password.
2. Open the chat with your new bot and send it any message.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in your browser, with your token in place of `<TOKEN>`. The number after `"chat":{"id":` is your **chat id**.

### Kleinanzeigen

Kleinanzeigen's terms forbid automated access without the site's consent, so whether you switch this scanner on is your own decision, and the site may block you.

It is off by default. `start.py` asks you, or set `enabled = true` under `[kleinanzeigen]` in `config.toml`. It reads flats only, and it checks rent, district, wanted and swap ads, an early end of the lease and typical scam words. It does not check your move-in dates, because the result page does not show them, and it ignores the furnished, pets and flat share settings.

### WG-Gesucht login (optional)

The bot reads the public search and needs no account. If you want it to use yours, put `WGG_EMAIL` and `WGG_PASSWORD` into `.env` and try it with `python scripts/login.py`. The login window was rebuilt for the site's current two-step form, but it has not been tested with a real account yet. If a login fails, the bot tells you once and waits six hours before it tries again.

## More settings

All settings are in `config.toml`, with a comment for each one in [config.toml.example](config.toml.example). To limit the search to some districts, list them under `[districts] preferred`; an empty list means the whole city.

There is also a settings page in the browser:

```bash
streamlit run scripts/ui.py
```

It opens at `http://localhost:8501`, and only on this computer. If Streamlit asks for an e-mail address the first time, just press Enter.

For AI scoring, put `OPENAI_API_KEY` into `.env`, set `enabled = true` under `[ai]`, and describe yourself under `[profile]`.

## Privacy

Your settings, login, session (`data/session.json`) and the list of seen listings stay on your computer. The bot talks to:

- WG-Gesucht, and Kleinanzeigen if you switch it on. They see your IP address and what you search for.
- Telegram, which gets every alert and the bot's error messages.
- OpenAI, only if you switch AI on. It gets the listing texts and your `[profile]`.

The settings page also loads a font from Google. Nothing is sent to the maintainers.

`.env` and the session file work like passwords. The bot creates both so that only your user can read them. If you make `.env` by hand on macOS or Linux, run `chmod 600 .env`.

## When a site stops working

If a page shows a captcha, blocks the bot, refuses the login or has a new layout, you get **one** Telegram message, and one more when it works again. A search that simply has no results is not an error. A match is only marked as seen after Telegram accepted it, so an outage delays an alert but does not lose it.

### Daily report

```bash
python scripts/heartbeat.py
```

Sends one Telegram summary of the last 24 hours for both sites: runs, listings read, matches, AI calls and errors.

## Config Reference

### `.env`

| Variable | Required | Purpose |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Yes | Telegram bot auth |
| `TELEGRAM_CHAT_ID` | Yes | Destination chat |
| `WGG_EMAIL` | Optional | WG-Gesucht login |
| `WGG_PASSWORD` | Optional | WG-Gesucht login |
| `OPENAI_API_KEY` | Only if AI enabled | AI listing analysis |
| `DATA_DIR` | Optional | Override runtime storage path |

### `config.toml`

| Section | Purpose |
|---|---|
| `[search]` | URL, rent cap, date window, crawl depth, listing toggles |
| `[districts]` | preferred districts (empty = whole city) + optional city fallback |
| `[kleinanzeigen]` | switch the scanner on, and its city |
| `[wg]` | flatshare size/type constraints |
| `[ai]` | model and per-run AI limits |
| `[profile]` | personal preference text inserted into AI prompt |

## Tests

```bash
python3 -m unittest -v                          # full suite
python3 -m unittest -v tests.test_filters       # single module
```

Needs `requirements.txt` installed, but no `config.toml` and no `.env`. Nothing leaves your computer: the pages are invented samples in `tests/samples/`, and Telegram is a small fake server. The tests that open a sample page need `playwright install chromium` and are skipped without it. New tests go in `tests/test_<module>.py`.

## Runtime Guarantees

- 🔒 Secrets remain in `.env`; non-secret behavior remains in `config.toml`.
- 💾 A rejected listing is saved as seen at once, a match only after Telegram accepted it.
- ♻️ With a login set, an expired session is renewed automatically.
- 🧱 Deterministic filters run regardless of AI availability.

## Repository Layout

```text
start.py             the easy way: questions, preview, then a check every 20 to 30 minutes
main.py              one check of WG-Gesucht, for cron
src/
  setup.py           writes config.toml and .env, finds the Telegram chat
  checks.py          checks on typed values
  cities.py          search addresses of the biggest cities
  runner.py          one check of one site, from reading to statistics
  auth.py            optional login and session check
  browser.py         browser start, detection of block pages
  crawler.py         reads WG-Gesucht
  kleinanzeigen.py   reads and checks Kleinanzeigen
  filters.py         deterministic listing filters
  pipeline.py        filter, AI, send, save
  health.py          one message when a site breaks, one when it is back
  ai.py              optional OpenAI evaluation layer + contact-note drafting
  contact.py         best-effort owner-name extraction (standalone, not yet wired into pipeline)
  telegram.py        Telegram notifier
  ui_config.py       Streamlit form validation + safe config merge
scripts/
  kleinanzeigen_scan.py     one check of Kleinanzeigen, for cron
  login.py                  try the optional login
  ui.py                     Streamlit config editor
  heartbeat.py              daily report
  inspect_search.py         interactive crawler debugging
  inspect_contact_form.py   read-only probe for WG-Gesucht's contact-form DOM (never submits)
tests/               unit tests
```

**Note on contact drafting:** `src/contact.py` (owner-name extraction) and `ai.py::draft_apartment_note()`
(short per-listing note) exist as tested standalone building blocks for composing a ready-to-paste
WG-Gesucht contact message, delivered via Telegram for the user to send by hand. Full automated
form-submission was deliberately not built — WG-Gesucht's message-send endpoint sits behind Cloudflare
Bot Management and serves a logged-out wall to headless sessions even with valid login cookies.
Owner names are also often rendered as small images rather than text, another deliberate anti-scraping
measure — most drafts fall back to a generic salutation.

## Deployment

Designed to run as a cron job on any small Linux box. The author runs it on a **Hetzner Cloud CX23** instance for **€4.75 / month** — the whole pipeline (Playwright + OpenAI calls + Telegram) fits comfortably with headroom to spare.

On a server, use cron instead of leaving `start.py` open. Run `python start.py --once` there one time to answer the questions, then add this (each site every 30 minutes, plus up to 5 minutes of random delay, daily report at 09:00):

```cron
SHELL=/bin/bash
*/30 * * * * sleep $((RANDOM \% 300)); cd ~/wggesucht && flock -n /tmp/wggesucht-main.lock timeout 600 venv/bin/python main.py >> data/main.log 2>&1
10,40 * * * * sleep $((RANDOM \% 300)); cd ~/wggesucht && flock -n /tmp/wggesucht-ka.lock timeout 900 venv/bin/python scripts/kleinanzeigen_scan.py >> data/kleinanzeigen.log 2>&1
0 9 * * * cd ~/wggesucht && timeout 120 venv/bin/python scripts/heartbeat.py >> data/heartbeat.log 2>&1
```

A check every 20 to 30 minutes with a small random delay (the `sleep`) is enough and is gentler on the sites. `flock -n` skips a check if the previous one is still running, and `timeout` ends one that hangs. Leave out the Kleinanzeigen line if you did not switch it on. Do not run cron and `start.py` at the same time.

OpenAI usage with `[ai].enabled = true` and `max_calls_per_run = 3` typically stays under **$1 / month** on `gpt-4.1-mini`.

## Troubleshooting

- `ModuleNotFoundError`: activate the venv and install the requirements again.
- The browser does not start on Linux: `sudo venv/bin/python -m playwright install-deps chromium`.
- No Telegram alerts: run `python start.py --setup` and connect the bot again.
- "in the past": your move-in dates are over. Run `python start.py --setup`.
- Too few matches: relax rent, districts or dates in `config.toml`, or `last_online_max_days`.
- What exactly happened in the last check of `start.py`: see `data/last_check.log`.

## Contributing & License

- License: [MIT](LICENSE)
- Contributing: see [CONTRIBUTING.md](CONTRIBUTING.md)
- Security: report vulnerabilities per [SECURITY.md](SECURITY.md) — please do not open public issues for security problems.
