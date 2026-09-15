"""On-demand answer rendering with bounded live render construction."""

from __future__ import annotations

import time
from typing import Any, Callable, Iterator


def answer_panel(answer: str, header: str, title: str, mode: str) -> Any:
    from rich import box
    from rich.panel import Panel

    if mode == "code":
        from rich.syntax import Syntax

        clean = answer.strip()
        if clean.startswith("```") and clean.endswith("```"):
            lines = clean.splitlines()
            lang = lines[0].lstrip("`").strip() or "bash"
            clean = "\n".join(lines[1:-1]).strip()
        else:
            lang = "bash"
        return Panel(
            Syntax(clean, lang, theme="monokai", line_numbers=False),
            title="💻 Code / Command", border_style="cyan", box=box.ROUNDED,
        )

    from rich.console import Group
    from rich.markdown import Markdown
    from rich.text import Text

    return Panel(
        Group(Text.from_markup(header + "\n\n"), Markdown(answer)),
        title=title, border_style="bright_blue", box=box.ROUNDED,
    )


def stream_answer(
    tokens: Iterator[str], first: str, *, console: Any,
    render: Callable[[str], Any],
) -> str:
    from rich.live import Live

    accumulated = [first]
    last_render = time.perf_counter()
    rendered_count = 1
    with Live(console=console, refresh_per_second=15, transient=False) as live:
        live.update(render(first))
        try:
            for token in tokens:
                accumulated.append(token)
                now = time.perf_counter()
                # Throttle construction, not just Rich's terminal refresh thread.
                if now - last_render >= 1 / 15:
                    live.update(render("".join(accumulated)))
                    last_render = now
                    rendered_count = len(accumulated)
        finally:
            if rendered_count != len(accumulated):
                live.update(render("".join(accumulated)), refresh=True)
    return "".join(accumulated)
