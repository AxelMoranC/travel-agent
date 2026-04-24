"""Anthropic client + manual agentic loop for travel research.

The loop handles two stop reasons:
  - `pause_turn`: server-side tool hit the 10-call iteration cap; re-send to continue
  - `end_turn`: Claude is done; extract the final text

Streaming is used on every request so that long research calls don't time out and so
the caller can render thinking summaries + tool events live.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable

from anthropic import Anthropic

from .prompts import SYSTEM_PROMPT

MODEL = "claude-opus-4-7"
MAX_TOKENS = 16_000


@dataclass
class UsageTotals:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    server_tool_uses: int = 0

    def add(self, usage) -> None:
        self.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.cache_creation_input_tokens += getattr(usage, "cache_creation_input_tokens", 0) or 0
        self.cache_read_input_tokens += getattr(usage, "cache_read_input_tokens", 0) or 0
        server_use = getattr(usage, "server_tool_use", None)
        if server_use is not None:
            self.server_tool_uses += getattr(server_use, "web_search_requests", 0) or 0


@dataclass
class AgentResult:
    text: str
    citations: list[dict] = field(default_factory=list)
    usage: UsageTotals = field(default_factory=UsageTotals)
    turns: int = 0


EventHandler = Callable[[str, dict], None]


def run_query(
    query: str,
    *,
    max_searches: int = 20,
    on_event: EventHandler | None = None,
    client: Anthropic | None = None,
) -> AgentResult:
    """Run the travel research agent until Claude returns `end_turn`.

    `on_event` is called with (event_type, payload) so the display layer can render
    live progress. Event types: "thinking_delta", "text_delta", "tool_use",
    "tool_result", "turn_complete".
    """
    client = client or Anthropic()
    messages: list[dict] = [{"role": "user", "content": query}]
    totals = UsageTotals()
    turns = 0

    tools = [
        {
            "type": "web_search_20260209",
            "name": "web_search",
            "max_uses": max_searches,
        },
        {
            "type": "web_fetch_20260209",
            "name": "web_fetch",
        },
    ]

    while True:
        turns += 1
        with client.messages.stream(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            thinking={"type": "adaptive", "display": "summarized"},
            output_config={"effort": "xhigh"},
            tools=tools,
            messages=messages,
        ) as stream:
            if on_event is not None:
                _relay_events(stream, on_event)
            else:
                # Drain the stream even when no handler; required by the SDK.
                for _ in stream:
                    pass
            response = stream.get_final_message()

        totals.add(response.usage)
        messages.append({"role": "assistant", "content": response.content})

        if on_event is not None:
            on_event("turn_complete", {"stop_reason": response.stop_reason, "turn": turns})

        if response.stop_reason == "pause_turn":
            continue
        if response.stop_reason == "end_turn":
            text = _extract_text(response.content)
            citations = _extract_citations(response.content)
            return AgentResult(text=text, citations=citations, usage=totals, turns=turns)
        raise RuntimeError(
            f"Unexpected stop_reason: {response.stop_reason!r}. "
            "Expected 'pause_turn' or 'end_turn'."
        )


def _relay_events(stream: Iterable, on_event: EventHandler) -> None:
    """Translate SDK stream events into the small set our display cares about."""
    for event in stream:
        etype = getattr(event, "type", None)
        if etype == "content_block_start":
            block = getattr(event, "content_block", None)
            btype = getattr(block, "type", None)
            if btype == "server_tool_use":
                on_event(
                    "tool_use",
                    {
                        "name": getattr(block, "name", "?"),
                        "input": getattr(block, "input", {}),
                    },
                )
            elif btype in ("web_search_tool_result", "web_fetch_tool_result"):
                on_event("tool_result", {"type": btype})
        elif etype == "content_block_delta":
            delta = getattr(event, "delta", None)
            dtype = getattr(delta, "type", None)
            if dtype == "thinking_delta":
                on_event("thinking_delta", {"text": getattr(delta, "thinking", "")})
            elif dtype == "text_delta":
                on_event("text_delta", {"text": getattr(delta, "text", "")})
            elif dtype == "input_json_delta":
                on_event("tool_input_delta", {"partial": getattr(delta, "partial_json", "")})


def _extract_text(content_blocks) -> str:
    parts = []
    for block in content_blocks:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "".join(parts).strip()


def _extract_citations(content_blocks) -> list[dict]:
    """Pull any citations the server-side tools attached to text blocks."""
    out: list[dict] = []
    for block in content_blocks:
        if getattr(block, "type", None) != "text":
            continue
        citations = getattr(block, "citations", None) or []
        for c in citations:
            url = getattr(c, "url", None)
            title = getattr(c, "title", None)
            if url:
                out.append({"url": url, "title": title or url})
    # De-dup by URL while preserving order
    seen = set()
    unique = []
    for c in out:
        if c["url"] in seen:
            continue
        seen.add(c["url"])
        unique.append(c)
    return unique
