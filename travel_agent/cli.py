"""CLI entrypoint for travel-agent.

Usage:
    travel-agent "JFK to Tokyo mid-June under $1500"
    travel-agent --flights-only "LAX to Paris Dec 20-28"
    travel-agent --hotels-only "boutique hotel in Lisbon April 10-14 under $200/night"
    travel-agent --max-searches 10 --verbose "weekend in Mexico City from SFO"
"""

from __future__ import annotations

import argparse
import os
import sys

from anthropic import Anthropic, APIError
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel

from .agent import run_query
from .display import LiveDisplay, render_final


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="travel-agent",
        description="Natural-language travel research agent powered by Claude Opus 4.7.",
    )
    p.add_argument(
        "query",
        nargs="+",
        help='Natural-language query, e.g. "JFK to Tokyo mid-June under $1500"',
    )
    scope = p.add_mutually_exclusive_group()
    scope.add_argument("--flights-only", action="store_true", help="Skip hotel research")
    scope.add_argument("--hotels-only", action="store_true", help="Skip flight research")
    p.add_argument(
        "--max-searches",
        type=int,
        default=20,
        metavar="N",
        help="Max web_search tool calls (default: 20)",
    )
    p.add_argument(
        "--verbose",
        action="store_true",
        help="Show streamed thinking summaries and tool events",
    )
    return p


def _augment_query(query: str, *, flights_only: bool, hotels_only: bool) -> str:
    if flights_only:
        return f"{query}\n\n[Flights only — do NOT research hotels. Omit the Hotels section.]"
    if hotels_only:
        return f"{query}\n\n[Hotels only — do NOT research flights. Omit the Flights section.]"
    return query


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = _build_parser().parse_args(argv)
    console = Console()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        console.print(
            Panel(
                "[red]ANTHROPIC_API_KEY is not set.[/red]\n\n"
                "Export it in your shell, or put it in a [cyan].env[/cyan] file next to "
                "where you run this command:\n\n"
                "    [dim]ANTHROPIC_API_KEY=sk-ant-...[/dim]",
                title="Missing API Key",
                border_style="red",
            )
        )
        return 2

    query = _augment_query(
        " ".join(args.query),
        flights_only=args.flights_only,
        hotels_only=args.hotels_only,
    )

    console.print(Panel(query, title="Query", border_style="cyan"))

    client = Anthropic()
    try:
        with LiveDisplay(console, verbose=args.verbose) as live:
            result = run_query(
                query,
                max_searches=args.max_searches,
                on_event=live.handle,
                client=client,
            )
    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled.[/yellow]")
        return 130
    except APIError as e:
        console.print(
            Panel(
                f"[red]{type(e).__name__}: {e}[/red]",
                title="Anthropic API error",
                border_style="red",
            )
        )
        return 1
    except Exception as e:
        console.print(
            Panel(f"[red]{type(e).__name__}: {e}[/red]", title="Error", border_style="red")
        )
        return 1

    render_final(console, result, verbose=args.verbose)
    return 0


if __name__ == "__main__":
    sys.exit(main())
