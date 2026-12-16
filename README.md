# Daily Briefings

Daily news briefings that run on GitHub Actions, one per **edition**. Two editions come configured:

| Edition | Id | Covers |
|---|---|---|
| Daily AI Briefing | `ai` | AI news and lab blogs |
| Daily Workplace Briefing | `euc` | End User Computing and Modern Workplace: Windows, Microsoft 365, Intune, identity, virtual desktops, Apple and ChromeOS management |

Each morning, each edition gathers its sources, skips anything it reported before, and asks Claude to tag the stories and write the briefing. It then publishes in this order:

1. **Email**: headline, link and takeaway per story (Microsoft Graph or SMTP), with recipients per edition
2. **Podcast**: a spoken episode (Claude writes the script, Kokoro TTS reads it), with an RSS feed and cover per edition
3. **Site and API**: one site with a section per edition, plus trends and JSON endpoints, on GitHub Pages

The site has an editorial, newspaper-style design: each edition gets its own masthead and ink colour (`ink` in `config.yaml`). The editor marks stories that need action (*Act now*, *Deadline* with its date, *Patch*); those get a badge and appear under "On your desk". Every story has a "Listen from 5:07" link that starts the episode at that story.

```
sources ─▶ gather ─▶ memory ─▶ tag (Claude) ─▶ coverage ─▶ briefing (Claude) ─▶ script (Claude) ─▶ audio
 RSS/HTML/JSON       never        categories,    independent /                                    │
                     twice        products,      syndicated /   data/<edition>/briefings/DATE.json ◀┘
                                  ideas          repeat (code)                    │
                                                                  email ─ podcast release ─ site + API + trends
```

## What's where

| Path | What it does |
|---|---|
| `config.yaml` | Site, model and podcast defaults, then one block per edition: sources, sections, categories, memory windows, podcast title and length, editor notes |
| `briefing/gather.py` | Reads RSS feeds (optionally keyword-filtered), scrapes news pages and reads JSON page indexes |
| `briefing/memory.py` | "Never report it twice": remembers URLs per section for a set number of days |
| `briefing/llm.py` | The three Claude calls: tagger, editor and podcast script |
| `briefing/analyse.py` | Plain code: coverage labels and trend lifecycle (new, rising, back, steady, cooling, quiet) |
| `briefing/publish/` | Email, podcast (Kokoro TTS + ffmpeg) and the static site |
| `data/<edition>/` | One JSON file per day, plus that edition's memory. The workflow commits it back to the repo. |
| `tools/make_cover.py` | Draws a 3000×3000 podcast cover per edition |
| `.github/workflows/daily.yml` | Daily schedule: run, upload the episodes, commit the data, deploy Pages |

## Set up on GitHub

1. Push this folder to a new GitHub repository. Make it **public** if podcast apps should be able to fetch the episodes, which are hosted as release assets.
2. **Settings → Pages → Source: GitHub Actions.**
3. **Settings → Secrets and variables → Actions**:
   - Secret `ANTHROPIC_API_KEY` (create it in the Claude Console).
   - Email over Microsoft Graph: secrets `GRAPH_TENANT_ID`, `GRAPH_CLIENT_ID`, `GRAPH_CLIENT_SECRET`, and variable `GRAPH_SENDER` (the mailbox to send from). The app registration needs the **Mail.Send** application permission with admin consent.
   - Or email over SMTP: variables `SMTP_HOST`, `SMTP_PORT`, `EMAIL_FROM`, and secrets `SMTP_USER`, `SMTP_PASSWORD`.
   - Recipients, comma-separated: variables `EMAIL_TO_AI` and `EMAIL_TO_EUC`, or `EMAIL_TO` for both. If an edition has none, it sends no email.
4. In `config.yaml`, set `site.base_url` to your Pages URL (`https://<user>.github.io/<repo>`), `site.author` and `podcast.owner_email`.
5. **Actions → Daily briefings → Run workflow** for the first run. After that it runs daily at 05:00 UTC.

The first run "seeds" sources that have no RSS feed (Anthropic, Mistral, Omnissa): their current posts are remembered without being reported, so day one isn't flooded with old posts. If one edition fails, the other still publishes, and the run is marked failed so GitHub notifies you.

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python -m briefing run --edition euc --skip-audio --skip-email
```

Without `--edition`, every edition runs. `--offline` makes no Claude calls and fills in placeholder text, which is useful for testing feeds and the site. For a real run, sign in with `ant auth login` or set `ANTHROPIC_API_KEY`. Other flags: `--date YYYY-MM-DD`, and `--force` to redo a day that already has a briefing. `python -m briefing site` rebuilds `out/site` from `data/` alone. To look at it, run `python tools/serve.py` and open http://localhost:8765/site/index.html (this server supports seeking in the audio; `python -m http.server` doesn't).

## Adding or changing an edition

Copy an edition block in `config.yaml` under a new id and change:

- **`topic` and `audience`:** these go into every Claude prompt.
- **`editor_notes`:** what the editor should prioritise or skip.
- **`sources`:** grouped by section. Each section needs a title under `briefing.sections` and a memory window under `memory`.
- **`categories`:** the tags Claude can use.
- **`podcast`:** title, description and length.
- **`ink`:** the edition's accent colour on the site.

Then add an `EMAIL_TO_<ID>` variable to the workflow if the edition needs its own recipients, and run `python tools/make_cover.py` to draw its cover.

Source types: `rss` (optional `keywords` and `exclude_keywords`, matched against the title), `html` (a news page scraped for links matching `link_pattern`) and `json` (an Adobe/Franklin-style `query-index.json`, filtered by `path_pattern`). Per source you can also set `max_items`, `timeout` and `browser_ua: true` for sites that block bots.

## Podcast

- **Length:** `podcast.target_minutes` per edition. Claude writes about 150 words per minute, which matches how fast the Kokoro voice reads, so 12 gives roughly 11–12 minutes. If a script comes back under 85% of the target, Claude is asked once to expand it.
- **Voice:** `podcast.voice` (default `af_heart`; any Kokoro voice id works). An edition can set its own.
- **Chapters:** the recorder stores when each sentence is spoken. The script has one paragraph per story, so the site can link every story to its moment in the episode.
- **Re-record an episode** for a briefing that's already stored: `python -m briefing podcast --edition euc --date YYYY-MM-DD`. Add `--reuse-script` to re-record the saved script without calling Claude.
- **Covers:** `briefing/static/cover-<edition>.jpg`. To regenerate them, run `pip install pillow && python tools/make_cover.py`.
- **Listing in Apple Podcasts or Spotify:** each edition is its own podcast, at `https://<user>.github.io/<repo>/<edition>/feed.xml`. Let the workflow publish at least one episode, then submit each feed once in Apple Podcasts Connect and Spotify for Creators. Other apps (Overcast, Pocket Casts) take the feed URL directly.

Audio locally needs Python 3.10–3.12, `ffmpeg` and `espeak-ng` (`brew install python@3.12 ffmpeg espeak-ng`), then `pip install torch -r requirements-podcast.txt`.

## API

All endpoints are read-only static JSON on the site:

- `api/editions.json`: the editions and where their data lives
- `api/<edition>/news.json`: the last seven briefings
- `api/<edition>/news/YYYY-MM-DD.json`: one day, including every story considered, its coverage label and the podcast script
- `api/<edition>/trends.json`: products, ideas and categories with counts and lifecycle state
- `<edition>/feed.xml`: the podcast RSS feed

## Costs and tuning

Everything runs on `claude-sonnet-5-5`: tagging at low effort, the briefing and the script at medium effort. That's about four calls per edition per day, roughly $0.15–0.20 per edition. Server-side fallbacks are enabled, so if Claude declines a request on safety grounds, the API retries it on another model inside the same call. To change models or effort, edit `llm:` in `config.yaml`.
