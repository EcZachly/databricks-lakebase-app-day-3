# Homework 3: Weather Forecast MCP Server + Dashboard

Same architectural pattern as Day 3's `mcp_server/` + `dashboard/` split, applied to
weather instead of paper trading.

## Architecture

```
Databricks Agent Bricks agent
        │  MCP tool calls (streamable HTTP)
        ▼
mcp_server/weather_mcp_server.py  ──HTTP──▶  Open-Meteo
        ▲                                     (geocoding + forecast API, no key required)
        │  same weather_broker.py logic, called directly (no MCP)
dashboard/app.py  (manual lookup UI)
```

- `mcp_server/` and `dashboard/` are **two separate Databricks Apps**, each with its
  own copy of `weather_broker.py` (each app deploys independently from its own
  folder, so there's no shared package install step across Databricks Apps).
- Neither app uses Lakebase or Databricks secrets. Open-Meteo requires no API key, so
  there are no secrets anywhere in this project.

## Weather API

**[Open-Meteo](https://open-meteo.com/)** — free, no signup, no API key. Used for:
- Geocoding (`https://geocoding-api.open-meteo.com/v1/search`) — resolves a free-text
  location (city name, "City, State", zip) to latitude/longitude. A `"lat,lon"` input
  skips geocoding entirely.
- Forecast (`https://api.open-meteo.com/v1/forecast`) — current conditions and daily
  forecast, in Fahrenheit/mph.

## Tools

| Tool | Signature | Description |
|---|---|---|
| `get_current_weather` | `(location: str) -> dict` | Current temperature, feels-like, humidity, wind, conditions. |
| `get_forecast` | `(location: str, days: int = 5) -> list[dict]` | Daily high/low, precipitation chance, conditions for 1-16 days. |
| `predict_umbrella_needed` | `(location: str, date: str) -> dict` | Derived judgment call: recommends an umbrella when that date's precipitation chance is above 40%, with the reasoning spelled out. |

All 3 tools return `{"error": "..."}` instead of raising if the location can't be
resolved, the date is out of forecast range, or Open-Meteo is unreachable.

## Setup / local run

No secrets to configure - Open-Meteo needs none.

```bash
cd homework_3/mcp_server && pip install -r requirements.txt && python weather_mcp_server.py   # serves MCP on :8000
```

In a second terminal:

```bash
cd homework_3/dashboard && pip install -r requirements.txt && python app.py                    # serves UI on :8001
```

Open `http://localhost:8001` and try a location lookup. Use an
[MCP Inspector](https://docs.databricks.com/aws/en/agents/mcp-tools/connect-clients)
or `curl` against `http://localhost:8000` to sanity-check the tools before deploying.

## Deploying to Databricks Apps

1. Create a Git folder for this repo (once), same as Day 3.
2. **Deploy the MCP server app**: Compute > Apps > Create app > Custom, point its
   source at this Git folder's `homework_3/mcp_server/` subfolder. Deploy it, then
   copy its app URL.
3. **Deploy the dashboard app**: repeat, pointing at `homework_3/dashboard/`. Deploy
   and open its URL to confirm it loads.
4. Register the MCP server as an external MCP: workspace **AI Gateway** > **MCPs** >
   **Add MCP**, paste the MCP server app's URL (streamable HTTP), name it (e.g.
   `weather-forecast`), and save. Databricks will introspect the server and list the
   3 tools.
5. Build the Agent Bricks agent: **Agents** > **Agent Bricks** > **Create agent**,
   choose **Custom LLM**, add the `weather-forecast` MCP server under **Tools**, and
   give it this system prompt:

   > You are a weather assistant with access to three tools: `get_current_weather`,
   > `get_forecast`, and `predict_umbrella_needed`. You have no built-in knowledge of
   > current or future weather — you must call a tool for every factual weather claim
   > you make. Never state a temperature, forecast, or precipitation chance that did
   > not come from a tool result in this conversation, and never guess or estimate
   > weather for a location or date you have not just looked up, even if you think
   > you know typical weather there.
   >
   > Use `get_current_weather` for "what's the weather now" questions, `get_forecast`
   > for multi-day questions, and `predict_umbrella_needed` when asked whether to
   > bring an umbrella or whether it will rain on a specific day — do not compute
   > that judgment yourself from `get_forecast` output, always call the dedicated
   > tool so the threshold logic stays consistent.
   >
   > If a tool call returns an `error` field (bad location, date out of range, or an
   > API outage), do not retry silently or invent a plausible-sounding answer — tell
   > the user what went wrong in plain language and ask them to clarify (e.g. a more
   > specific location, or a date within the next 16 days).
   >
   > Always state the specific numbers (temperature, precipitation chance) behind any
   > answer or recommendation, not just a bare yes/no or one-line summary.

6. Deploy the agent and chat with it. Capture at least 3 distinct natural-language
   questions and the agent's tool calls + final answers below.

## Demo transcript

_(Filled in after testing the deployed agent.)_

### Question 1

### Question 2

### Question 3
