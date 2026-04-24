"""Rich-based CLI display for the travel agent.

Two modes:
  - Live progress while Claude is researching (status line + optional verbose trace)
  - Final render: markdown synthesis + usage summary
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from .agent import AgentResult


@dataclass
class _ProgressState:
    last_tool: str = "starting"
    tool_count: int = 0
    thinking_chars: int = 0


class LiveDisplay:
    """Context manager that shows a live status line during research."""

    def __init__(self, console: Console, *, verbose: bool = False) -> None:
        self.console = console
        self.verbose = verbose
        self.state = _ProgressState()
        self._live: Live | None = None
        self._partial_tool_input = ""

    def __enter__(self) -> "LiveDisplay":
        spinner = Spinner("dots", text=Text("researching...", style="cyan"))
        self._live = Live(spinner, console=self.console, refresh_per_second=8, transient=True)
        self._live.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        assert self._live is not None
        self._live.__exit__(exc_type, exc, tb)

    def handle(self, event_type: str, payload: dict) -> None:
        if event_type == "tool_use":
            self.state.tool_count += 1
            self._partial_tool_input = ""
            name = payload.get("name", "?")
            inp = payload.get("input", {}) or {}
            query = inp.get("query") or inp.get("url") or ""
            label = f"{name}: {query}" if query else name
            self.state.last_tool = label
            self._update_status()
            if self.verbose:
                self.console.log(f"[dim]→ {label}[/dim]")
        elif event_type == "tool_input_delta":
            self._partial_tool_input += payload.get("partial", "")
        elif event_type == "tool_result":
            if self.verbose:
                self.console.log(f"[dim]← {payload.get('type', 'result')}[/dim]")
        elif event_type == "thinking_delta":
            self.state.thinking_chars += len(payload.get("text", ""))
            self._update_status()
        elif event_type == "text_delta":
            # We don't stream the final text live — too noisy in a table-based output.
            # Verbose mode shows a running char count.
            if self.verbose:
                pass
        elif event_type == "turn_complete":
            if self.verbose:
                self.console.log(
                    f"[dim]turn {payload.get('turn')} done: {payload.get('stop_reason')}[/dim]"
                )

    def _update_status(self) -> None:
        assert self._live is not None
        text = Text()
        text.append("researching ", style="cyan")
        text.append(f"[{self.state.tool_count} tool calls] ", style="dim")
        text.append(self.state.last_tool, style="white")
        self._live.update(Spinner("dots", text=text))


def render_final(console: Console, result: AgentResult, *, verbose: bool = False) -> None:
    """Render the agent's final synthesis + usage summary."""
    if not result.text:
        console.print(
            Panel(
                "[yellow]Claude returned no text output. This usually means the loop "
                "terminated without a final synthesis — try re-running.[/yellow]",
                title="No output",
                border_style="yellow",
            )
        )
        return

    console.print()
    console.print(Markdown(result.text))
    console.print()

    if result.citations:
        table = Table(title="Citations", show_header=True, header_style="bold")
        table.add_column("#", style="dim", width=3)
        table.add_column("Source")
        table.add_column("URL", overflow="fold")
        for i, c in enumerate(result.citations, 1):
            table.add_row(str(i), c.get("title", ""), c.get("url", ""))
        console.print(table)
        console.print()

    _render_usage(console, result, verbose=verbose)


def _render_usage(console: Console, result: AgentResult, *, verbose: bool) -> None:
    u = result.usage
    # Rough cost estimate at Opus 4.7 list pricing ($5/1M in, $25/1M out)
    # cached reads are $0.50/1M, cache writes $6.25/1M
    cost = (
        (u.input_tokens - u.cache_read_input_tokens - u.cache_creation_input_tokens) * 5 / 1_000_000
        + u.cache_creation_input_tokens * 6.25 / 1_000_000
        + u.cache_read_input_tokens * 0.50 / 1_000_000
        + u.output_tokens * 25 / 1_000_000
    )
    summary = (
        f"turns: {result.turns}  •  "
        f"input: {u.input_tokens:,}  •  "
        f"output: {u.output_tokens:,}  •  "
        f"cache r/w: {u.cache_read_input_tokens:,}/{u.cache_creation_input_tokens:,}  •  "
        f"~${cost:.2f}"
    )
    console.print(Text(summary, style="dim"))
    if verbose:
        console.print(
            Text(f"raw usage: {json.dumps(u.__dict__)}", style="dim"),
        )
