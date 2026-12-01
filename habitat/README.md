# Habitat

A 3D dollhouse with **you** in it. Your avatar moves between six rooms as your day changes, a wall of
books grows and shrinks with how fast you read, a vision board tracks your 6- and 8-week goals, and
**five small animals** (each 1/10 of your screen height) sit at the bottom of the screen and talk to you
about your streaks.

| Animal | Personality | Watches |
| --- | --- | --- |
| **Ember** the red fox | cheeky, competitive trail-runner | steps (Fitbit Air) |
| **Rosa** the flamingo | serene, theatrical about beauty sleep | sleep (Fitbit Air) |
| **Pico** the parrot | chatty polyglot, repeats things twice | Duolingo streak |
| **Professor Quill** the stork | dry-witted librarian | Kindle reading streak |
| **Atlas** the horse | stoic endurance coach, thinks in weeks | vision-board goals |

```
upper floor:  Language lab | Library (book wallpaper) | Vision room
ground floor: Bedroom      | Studio                   | Gym
```

Stack: **Python** (FastAPI + MCP server + SQLite) and **Three.js** (Vite), in one Docker image.

![Habitat: avatar reading in the library, streak chips, insights panel and the five animals](docs/screenshot.png)

![The book wallpaper: spine thickness = pages read, height = reading speed](docs/book-wallpaper.png)

---

## Run it

```bash
cd habitat
cp .env.example .env          # optional - with nothing filled in you get a demo room
docker compose up -d --build
open http://localhost:8000
```

Until a real data source connects, the room runs on clearly-labelled **demo data** (yellow "Demo data"
badge). The first real number that arrives wipes all demo data, so real and invented numbers never mix.

Edit `config/habitat.yaml` for your time zone, targets, daily schedule, avatar colours and goals, then
`docker compose restart`.

---

## Connect your data

### Fitbit Air → Google Health API

Google retired the old Fitbit Web API in autumn 2026; Fitbit Air data is only available through the
**Google Health API** with Google sign-in. One-time setup (≈10 minutes):

1. In [Google Cloud Console](https://console.cloud.google.com/) create a project and enable the **Google Health API**.
2. **OAuth consent screen**: user type *External*, publishing status *Testing*, add your own Google account as a **test user**.
   Add the scopes `googlehealth.activity_and_fitness.readonly` and `googlehealth.sleep.readonly`.
3. **Credentials → Create OAuth client ID → Web application.** Authorized redirect URI:
   `http://localhost:8000/auth/google/callback` (or `HABITAT_PUBLIC_URL` + `/auth/google/callback`).
4. Put the client ID and secret into `.env` (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`), restart, open
   **Setup → Connect Google Health** and sign in.

Steps come from daily roll-ups, sleep from reconciled sleep sessions (stages included). Things to know:

- Google expires refresh tokens of *Testing* apps after **7 days**. When that happens the Setup tab shows
  **Reconnect**; one click and you're back. (Publishing the app avoids it but needs Google's review, because
  all Google Health scopes are "restricted".)
- The API is new and its JSON has shifted between versions, so parsing is tolerant. If numbers look off,
  run `docker compose exec habitat python -m habitat.cli google-probe` to see the raw responses.

### Duolingo

Duolingo has no official API. Two ways in, use either or both:

- **Pull**: set `DUOLINGO_USERNAME` (your profile must be public). Uses Duolingo's undocumented profile
  endpoint, which can break without notice.
- **Push from your phone**: when Duolingo notifies you, forward it here.
  - *iOS Shortcuts*: Automation → App "Duolingo" is closed → **Get contents of URL**
    `POST http://<your-computer>:8000/api/ingest/duolingo`, JSON body `{"streak": <number>}`.
  - *Android (Tasker / MacroDroid)*: on a Duolingo notification, POST `{"text": "%evtprm3"}` (the
    notification text, e.g. "You extended your streak to 52 days!") - the number is parsed out.

### Kindle

Amazon has no Kindle reading API. Use your data export instead:
amazon.com → Account → **Request your data** → Kindle. When the email arrives, upload the zip in
**Setup → Kindle** (or drop it into `data/imports/` - it's picked up on the next sync). Sessions come from
`Kindle.Devices.ReadingSession` (time read + page flips); titles from the ownership files.

Paper books: log them in Setup, or import a CSV with `date,title,minutes[,pages][,author]`.

### Your phone moves the avatar

`GET /api/activity/<activity>?minutes=45` (or `POST /api/activity`) puts the avatar in that room for that
long, overriding the schedule. Activities: `sleep, walk, workout, language, reading, vision, work, idle`
(aliases like `duolingo`, `kindle`, `gym`, `bed` work too). Wire them to Shortcuts/Tasker triggers such as
"Kindle app opened" or "Sleep focus on".

**Exposing it to your phone**: set `HABITAT_BIND=0.0.0.0` and a long `HABITAT_TOKEN` in `.env`. Every
`/api` and `/mcp` call then needs the token (`X-Habitat-Token` header, `Authorization: Bearer`, or
`?token=`). Better still, reach your computer over Tailscale/WireGuard instead of opening a port.

---

## What you're looking at

- **Streak chips** (top left): current / best streak, today's progress, *at risk* when today isn't banked yet.
  The animals stay quiet about an unfinished habit until `nag_after` in the config.
- **Avatar**: built from your colours and height. Where it is comes from (1) a live signal from your phone,
  the UI or Claude, else (2) your schedule. Short sleep makes it slouch and yawn; banked streaks light a
  ring at its feet.
- **Animals**: they take turns talking; click one (or its bubble) for its next line. "Let animals speak aloud"
  in Setup turns on browser text-to-speech with a different voice per animal. `companions.scale` sets their
  size (default `0.1` = 1/10 of the screen height).
- **Book wallpaper** (Library, or the *Book wallpaper* button): every book you've read is a spine.
  *Thickness* = pages you've read in it, *height* = how fast you read it compared with your usual pace, and
  the **whole wall grows or shrinks with each month's reading speed**. Replay the last 12 months, or
  **Save 4K wallpaper** for your desktop.
- **Vision board**: each goal is a picture that gains colour as you progress, with one tick per week of its
  6- or 8-week window, a projection to the end date, and a plant that grows seed → sprout → bloom →
  harvest. The translucent "you in 6 weeks" figure gets brighter the more goals are on track.
- **Insights** (side panel): sleep consistency, sleep debt, stages, weekend drift, step trends, best
  weekday, sleep → next-day steps, reading pace month over month, Duolingo XP, and where each metric lands
  in 6 and 8 weeks at your current pace.

Goal metrics: `steps_avg, steps_total, sleep_avg_hours, sleep_nights_on_target, duolingo_streak,
reading_minutes, pages_read, reading_days, manual`.

---

## Claude: MCP server + optional animal lines

The app is also an **MCP server** at `http://localhost:8000/mcp` (streamable HTTP):

```bash
claude mcp add --transport http habitat http://localhost:8000/mcp
```

For stdio clients (e.g. Claude Desktop):
`docker compose exec -T habitat python -m habitat.mcp_server`.

Tools: `get_overview, get_streaks, get_insights, get_history, get_reading, get_vision_board,
set_activity, log_duolingo, log_reading, log_steps, add_goal, set_goal_progress, sync_now`
(+ resource `habitat://overview`). Ask Claude things like *"why have my steps dropped?"* or *"add an
8-week goal to read 20 minutes a day"*.

**Animal lines by Claude (optional).** With `ANTHROPIC_API_KEY` set, Claude (`claude-opus-5-5`, low effort)
rewrites each animal's main line in character every few hours, in the background. What's sent: streak
counts, today's values, insight sentences, goal progress - no raw sessions. Requests opt into Anthropic's
server-side refusal fallback; any failure falls back to the built-in lines. `companions.llm: off` disables it.

---

## Development

```bash
# backend
cd habitat/backend
pip install -r requirements-dev.txt
pytest -q
uvicorn habitat.api:app --reload --port 8000

# frontend (proxies /api and /mcp to :8000)
cd habitat/frontend
npm install
node ../scripts/fetch_models.mjs
npm run dev
```

CLI: `python -m habitat.cli {sync | state | import-kindle PATH | google-probe | demo on|off}`.

Layout: `backend/habitat/` (connectors, streaks, insights, vision, avatar, companions, API, MCP),
`frontend/src/` (scene, companions, ui), `config/habitat.yaml`, `data/` (SQLite + imports, git-ignored).

---

## Credits

3D models are downloaded at build time (`scripts/fetch_models.mjs`), not stored in this repo:

- **Fox** - model by PixelMannen (CC0), rigging and animation by @tomkranis (CC BY 4.0), glTF conversion by
  @AsoboStudio and @scurest (CC BY 4.0); from KhronosGroup/glTF-Sample-Assets.
- **Flamingo, Parrot, Stork, Horse** - from the three.js examples (originally made for the "ROME" project
  by Mirada). Check their terms before using them in anything public.

If a model can't be downloaded, a built-in low-poly stand-in is used.
