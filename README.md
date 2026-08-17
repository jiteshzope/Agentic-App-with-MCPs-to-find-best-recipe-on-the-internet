# MCP Recipe Research Agent

An autonomous agent that researches a dish on the live web and returns it as structured, validated data.

## What it does

Hands **three local MCP servers to a single agent**, gives it a dish, and gets out of the way:

- **Playwright** (`@playwright/mcp@latest`) — a real Chrome browser the agent can open pages in and click around
- **Filesystem** (`@modelcontextprotocol/server-filesystem`) — scoped to the `sandbox/` folder created next to `main.py`, so the agent can only read and write there
- **Memory** (`@modelcontextprotocol/server-memory`) — a knowledge graph persisted to `sandbox/memory.json`, so a dish researched once is recognised on later runs instead of being browsed again

The agent decides on its own which server to reach for, within a turn budget. The run is wrapped in a `trace()`, so you can replay every tool call afterwards at [platform.openai.com/traces](https://platform.openai.com/traces).

**The agent returns structured data, not prose.** Its `output_type` is a `Recipe` pydantic model (title, source URL, servings, total time, ingredients, steps, notes), and the markdown is rendered from that model by `render_markdown()`. The model extracts; the formatting is deterministic, so every run produces the same shape of document and the result is usable as data rather than only as text.

## Setup

1. **Node 22+** — required by all three `npx` servers.
2. **Chrome** — Playwright launches its own instance, so Chrome need not be running, but it must be installed. If Playwright reports it is missing: `npx playwright install chrome`.
3. Copy `.env.example` to `.env` and fill in:
   ```
   OPENAI_API_KEY=sk-...
   ```
4. Install dependencies:
   ```
   uv sync
   ```

## Usage

```
uv run main.py [dish ...] [--max-turns N] [--out PATH]
```

Run with no arguments and it researches the default dish, Chicken Biryani:

```
uv run main.py
```

Pass any dish. Multi-word names work with or without quotes:

```
uv run main.py Chicken Biryani
uv run main.py "Coq au Vin"
```

Give a stubborn dish a bigger turn budget, or send the output somewhere specific:

```
uv run main.py Beef Wellington --max-turns 40
uv run main.py Pad Thai --out recipes/pad-thai.md
```

| Flag | Default | What it does |
| --- | --- | --- |
| `dish` | `Chicken Biryani` | Dish to research; bare words are joined into one name |
| `--max-turns` | `20` | Agent turns allowed before it gives up |
| `--out` | `sandbox/<dish>.md` | Where the markdown is written |

A browser window opens and drives itself. On success you get a one-line summary and the output path; output defaults to a slug of the dish name, so `Coq au Vin` lands in `sandbox/coq-au-vin.md`.

**When it runs out of turns**, the SDK raises `MaxTurnsExceeded`. That is caught rather than left to crash: the run reports how many turns it spent, suggests a larger budget, and exits `1` — so it composes in a shell script instead of dumping a traceback.

```
$ uv run main.py Beef Wellington --max-turns 4
Researching Beef Wellington (up to 4 turns)...
Gave up after 4 turns without a complete recipe.
Retry with a larger budget (--max-turns 8) or a more specific dish name.
$ echo $?
1
```

## Notes

- **Windows, paths with spaces:** if the launch fails because `npx` resolves to something like `C:\Program Files\nodejs\npx.ps1`, swap the params to `{"command": "powershell", "args": ["/c", "npx", ...]}`.
- First run is slower while `npx` downloads all three servers.
- `sandbox/` is created on first run. Delete `sandbox/memory.json` to make the agent forget what it has researched.
