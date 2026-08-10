# Weather MCP Server + Dashboard — Design

## Purpose

Homework 3: build an MCP server exposing weather-forecast tools, wire a Databricks
Agent Bricks agent to it, and deploy a companion read-only dashboard — following the
same architectural pattern as Day 3's `mcp_server/` + `dashboard/` split, but for
weather instead of paper trading.

The agent must be able to answer weather questions and make a simple derived
prediction/recommendation (not just pass through raw API data).

## Scope

In scope:
- Current conditions lookup
- Multi-day forecast lookup
- One derived-judgment tool (umbrella recommendation) built from forecast data, with
  its threshold logic documented in the tool's own docstring, not just returned at
  runtime
- Clean, structured error handling for bad locations and API outages (no stack traces
  reaching the agent)
- No secrets committed to git and no hardcoded API keys — moot for the chosen API, but
  still an explicit requirement to satisfy
- A system prompt specific enough to stop the agent from answering from background
  knowledge instead of a tool call
- A manual-lookup dashboard UI for sanity-checking the same tools
- Deployment as two separate Databricks Apps

Explicitly out of scope (decided during brainstorming):
- Stretch tools (severe alerts, historical weather, multi-city comparison)
- Lakebase / any persistent storage (no saved locations, no query logging, no
  Databricks secrets) — Open-Meteo requires no API key, so the whole project is
  stateless and secret-free
- A fixed default-location panel on the dashboard — manual lookup only

## Architecture

```
Databricks Agent Bricks agent
        │  MCP tool calls (streamable HTTP)
        ▼
homework_3/mcp_server/weather_mcp_server.py  ──HTTP──▶  Open-Meteo
        ▲                                                (geocoding + forecast API,
        │  same tool logic, called directly (no MCP)      no key required)
homework_3/dashboard/app.py  (manual lookup UI)
```

Two independently-deployable Databricks Apps, both living under `homework_3/`,
mirroring Day 3's `mcp_server/` + `dashboard/` split (one serves MCP tool calls, the
other serves a human-facing UI). Neither app needs Databricks secrets or Lakebase.

## Folder structure

```
homework_3/
  mcp_server/
    weather_mcp_server.py   # FastMCP server, @mcp.tool decorators, streamable-http
    weather_broker.py       # adapter: all Open-Meteo HTTP calls + parsing live here
    requirements.txt
    app.yaml
  dashboard/
    app.py                  # Flask, manual lookup UI
    weather_broker.py       # duplicated copy (each Databricks App deploys from its
                             # own folder with its own requirements.txt, same reasoning
                             # Day 3 gives for duplicating alpaca_broker.py)
    templates/
      index.html
    requirements.txt
    app.yaml
  README.md                 # architecture, tool list, setup steps, API/auth note,
                             # demo transcript (filled in after manual Agent Bricks
                             # registration + testing)
```

## Weather API & location handling

**API: Open-Meteo.** Free, no signup, no API key, generous rate limits, and provides
geocoding + current + daily forecast in one family of endpoints — the simplest choice
for a key-free demo.

`weather_broker.py` responsibilities (all HTTP calls + parsing live here — no raw
`requests` calls inside `@mcp.tool` functions):

- **`_resolve_location(location: str) -> dict`** (internal helper): `location` is a
  free-text string — a city name, "City, State", zip, or `"lat,lon"`. If it parses as
  two comma-separated floats, use directly as `{lat, lon, name: location}`. Otherwise
  call Open-Meteo's Geocoding API
  (`https://geocoding-api.open-meteo.com/v1/search?name=...`) and take the top result,
  returning `{lat, lon, name}` (the resolved display name, e.g. "Austin, Texas, United
  States"). Raises `WeatherLookupError("Could not find a location matching '<input>'")`
  if geocoding finds nothing.
- **`get_current(location: str) -> dict`**: resolves location, then calls Open-Meteo's
  forecast endpoint with
  `current=temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m`,
  `temperature_unit=fahrenheit`, `wind_speed_unit=mph`. Returns
  `{location, temperature_f, feels_like_f, humidity_pct, wind_mph, conditions, as_of}`.
- **`get_forecast(location: str, days: int) -> list[dict]`**: clamps `days` to 1–16
  (Open-Meteo's max), calls the same endpoint with
  `daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code`.
  Returns one dict per day: `{date, high_f, low_f, precipitation_chance_pct, conditions}`.
- **`_weather_code_to_text(code: int) -> str`**: maps Open-Meteo's WMO weather codes to
  short human-readable strings (e.g. `"Partly cloudy"`, `"Light rain"`) — tools never
  return raw integer codes.

Units default to Fahrenheit/mph (US-facing demo); this is a single set of query
params, easy to flip to Celsius/kmh later if desired.

### Error handling

All of `weather_broker.py`'s public functions can fail in two ways: a bad/unresolvable
`location` (geocoding returns zero results) or an Open-Meteo outage/timeout (network
error, non-200 response, unexpected payload shape). Both are caught and re-raised as a
single custom `WeatherLookupError(message)` with a short, user-legible message — never
a bare exception or raw traceback. Each `@mcp.tool` function catches
`WeatherLookupError` and returns a structured error dict, e.g.
`{"error": "Could not find a location matching 'Xyzzytown'. Try a city name, \"City,
State\", or \"lat,lon\"."}`, instead of letting FastMCP surface a stack trace to the
agent. This gives the agent (per its system prompt below) something concrete to react
to — asking the user to clarify the location, or reporting the outage — rather than
guessing or crashing the conversation.

## MCP tools (`weather_mcp_server.py`)

Exactly 3 tools — no stretch tools:

1. **`get_current_weather(location: str) -> dict`**
   Current temperature, feels-like, conditions, humidity, wind for a location.
   Calls `weather_broker.get_current(location)`.

2. **`get_forecast(location: str, days: int = 5) -> list[dict]`**
   Daily high/low, precipitation chance, and conditions for the next `days` days
   (1–16). Calls `weather_broker.get_forecast(location, days)`.

3. **`predict_umbrella_needed(location: str, date: str) -> dict`**
   The required derived-judgment tool — it does more than echo the raw API response:
   it applies an explicit threshold rule and explains it. Calls
   `weather_broker.get_forecast(location, days)` (computing `days` as however many
   days out `date` is, clamped to the 1–16 range), finds the entry matching `date`
   (returns a structured error, per "Error handling" above, if `date` is out of
   forecast range or unparsable), and applies the rule:
   `precipitation_chance_pct > 40 → needs_umbrella = True`.
   Returns `{location, date, needs_umbrella: bool, precipitation_chance_pct: float,
   reasoning: str}`, where `reasoning` states the rule and the actual number (e.g.
   `"Precipitation chance is 65%, which is above the 40% threshold — bring an
   umbrella."`) so the answer is legible, not a bare boolean. The 40% threshold and the
   reasoning it produces are stated in the function's own docstring (not just in a
   design doc), so anyone reading the tool definition — human or agent — can see the
   judgment call being made without reading the implementation.

### Docstrings

Every `@mcp.tool` function gets a docstring in Day 3's `alpaca_mcp_server.py` style —
a one-line summary, then `Args:` and `Returns:` sections describing each field. MCP
clients (including Agent Bricks) surface these docstrings to the LLM as the tool's
description, so they double as the agent's only documentation of what each tool does,
what it needs, and what shape it returns — including the error dict shape from "Error
handling" above.

## Dashboard (`dashboard/app.py`)

Manual lookup UI only. A single page with a location text input and three
buttons/tabs — "Current," "Forecast," "Umbrella?" (the last also takes a date field) —
each hitting a small Flask API route that calls into the dashboard's own copy of
`weather_broker.py` and renders the JSON result. No fixed default-location panel, no
persisted state — this exists purely so a human can exercise the same logic the agent
uses, without needing the agent.

Routes: `/`, `/api/current?location=`, `/api/forecast?location=&days=`,
`/api/umbrella?location=&date=`.

## Deployment

- `mcp_server/requirements.txt`: `fastmcp`, `requests`, `python-dotenv`.
- `dashboard/requirements.txt`: `flask`, `requests`, `python-dotenv`.
- `app.yaml` for each app: `command: [python, <entrypoint>.py]`, following Day 3's
  pattern. No `env:` secrets block needed — Open-Meteo requires no key, so there's
  nothing to inject via Databricks secrets for this project.
- Both apps deployed as separate Databricks Apps pointed at `homework_3/mcp_server/`
  and `homework_3/dashboard/` respectively, same two-app-per-Git-folder pattern as Day
  3.

### Secrets

No API keys, tokens, or connection strings exist anywhere in this project — Open-Meteo
needs none, and there's no Lakebase connection to configure. Nothing is hardcoded and
nothing needs to be gitignored beyond what the repo's existing `.gitignore` already
covers. This is a direct consequence of the API choice, not something requiring its
own secret-handling code — worth calling out explicitly in the README so it reads as a
deliberate choice rather than an oversight of the "store it as a Databricks secret"
requirement.

## Manual steps (not code — done in the Databricks workspace UI)

These mirror Day 3's README steps and can't be automated from this repo:

1. Deploy both apps (Compute > Apps > Create app > Custom, pointing at the two
   `homework_3/` subfolders).
2. Register the MCP server's app URL as an external MCP server (AI Gateway > MCPs >
   Add MCP), which will introspect and list the 3 tools.
3. Create an Agent Bricks agent (Agents > Agent Bricks > Create agent), add the
   registered MCP server as a tool source, and give it a system prompt along these
   lines:

   > You are a weather assistant with access to three tools: `get_current_weather`,
   > `get_forecast`, and `predict_umbrella_needed`. You have no built-in knowledge of
   > current or future weather — you must call a tool for every factual weather claim
   > you make. Never state a temperature, forecast, or precipitation chance that did
   > not come from a tool result in this conversation, and never guess or estimate
   > weather for a location or date you have not just looked up, even if you think you
   > know typical weather there.
   >
   > Use `get_current_weather` for "what's the weather now" questions, `get_forecast`
   > for multi-day questions, and `predict_umbrella_needed` when asked whether to
   > bring an umbrella or whether it will rain on a specific day — do not compute that
   > judgment yourself from `get_forecast` output, always call the dedicated tool so
   > the threshold logic stays consistent.
   >
   > If a tool call returns an `error` field (bad location, date out of range, or an
   > API outage), do not retry silently or invent a plausible-sounding answer — tell
   > the user what went wrong in plain language and ask them to clarify (e.g. a more
   > specific location, or a date within the next 16 days).
   >
   > Always state the specific numbers (temperature, precipitation chance) behind any
   > answer or recommendation, not just a bare yes/no or one-line summary.

   The first paragraph is the key anti-hallucination guardrail: it forbids answering
   from parametric/background knowledge and forces every factual claim to be
   traceable to a tool call made in that conversation turn.

4. Chat with the deployed agent and capture at least 3 distinct natural-language
   questions + the agent's tool calls + final answers, to paste into the README's demo
   section.

## README.md contents

- Architecture diagram (ASCII, Day-3-style)
- Tool list with signatures and one-line descriptions
- Which API + auth method (Open-Meteo, no key required — explicit callout)
- Setup/local-run steps for both apps
- Deployment steps (Databricks Apps + Agent Bricks registration, summarized from
  "Manual steps" above)
- Demo transcript section (placeholder headers; filled in by hand after manual
  testing in step 4 above)

## Out of scope / explicitly deferred

- Severe weather alerts, historical weather lookup, multi-city comparison (stretch
  tools — declined)
- Lakebase-backed saved locations or query logging (declined — kept the project
  stateless and secret-free)
