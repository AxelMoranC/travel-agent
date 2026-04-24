# travel-agent

A CLI travel research agent powered by Claude Opus 4.7 with server-side web search. Give it a natural-language travel query and it returns ranked flight and hotel options with source citations.

## Install

```bash
cd travel-agent
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

## Configure

Copy `.env.example` to `.env` and fill in your Anthropic API key:

```bash
cp .env.example .env
# edit .env: ANTHROPIC_API_KEY=sk-ant-...
```

Or export it in your shell: `export ANTHROPIC_API_KEY=sk-ant-...`

## Use

```bash
travel-agent "JFK to Tokyo mid-June under $1500, prefer nonstop"
travel-agent --flights-only "LAX to Paris Dec 20-28"
travel-agent --hotels-only "boutique hotel in Lisbon under $200/night, April 10-14"
travel-agent --max-searches 10 "weekend in Mexico City from SFO next month"
travel-agent --verbose "cheapest flight SFO to NYC this Friday"
```

### Flags

| Flag | Default | Purpose |
|---|---|---|
| `--flights-only` | off | Skip hotel research |
| `--hotels-only` | off | Skip flight research |
| `--max-searches N` | 20 | Cap web_search tool calls (cost control) |
| `--verbose` | off | Show all streamed thinking summaries + tool events |

## Cost

A typical query uses 15–25 `web_search` calls, 5–10 `web_fetch` calls, and 5–15K output tokens. At Opus 4.7 list pricing ($5/1M input, $25/1M output) that's roughly **$0.50–$2 per query**. Use `--max-searches` to cap. Repeated queries benefit from prompt caching (system prompt is ~5K tokens and cached).

## Caveats

- Prices are observed at search time. Click the citation URL to re-confirm before booking — prices move hourly.
- This is a research tool, not a booking tool. It finds options; you book them.
- For dates far in the future or unusual routes, availability may be incomplete.
