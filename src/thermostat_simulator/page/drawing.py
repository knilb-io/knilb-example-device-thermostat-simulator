"""The pieces the page's images are drawn from: text, boxes, arrows and the image."""

from __future__ import annotations

from html import escape

# Drawing. Fixed colors on a white background, so the image reads the same on a
# light or dark page.

WIDTH = 900
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
INK = "#1a1a1a"
MUTED = "#5f5e5a"
LINE = "#888780"
GRID = "#e7e7e7"
FAINT = "#d3d1c7"
BLUE = "#185fa5"
PURPLE = "#534ab7"
PURPLE_FILL = "#eeedfe"
GRAY_FILL = "#f1efe8"
TEAL = "#0f6e56"
TEAL_FILL = "#e1f5ee"
AMBER = "#8a5a00"
AMBER_FILL = "#fdf3dc"
RED = "#a32d2d"


def text(
    x: float,
    y: float,
    words: str,
    *,
    size: int = 13,
    anchor: str = "start",
    weight: int = 400,
    color: str = INK,
    mono: bool = False,
) -> str:
    """One line of text."""
    family = MONO if mono else SANS
    return (
        f'<text x="{x:g}" y="{y:g}" font-family="{family}" font-size="{size}" '
        f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}">'
        f"{escape(words)}</text>"
    )


def halo(line: str) -> str:
    """Give a ``<text>`` a white outline, so it reads over the lines under it."""
    return line.replace(
        "<text ", '<text stroke="#ffffff" stroke-width="3" paint-order="stroke" ', 1
    )


def box(
    x: float, y: float, w: float, h: float, fill: str, stroke: str, dash: bool = False
) -> str:
    """A rounded box."""
    dashes = ' stroke-dasharray="5 3"' if dash else ""
    return (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="6" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1"{dashes}/>'
    )


def arrow(x1: float, y: float, x2: float, color: str = INK, dash: bool = False) -> str:
    """An arrow along a row, from ``x1`` to ``x2``."""
    head = -8 if x2 > x1 else 8
    dashes = ' stroke-dasharray="6 4"' if dash else ""
    return (
        f'<line x1="{x1:g}" y1="{y:g}" x2="{x2:g}" y2="{y:g}" stroke="{color}" '
        f'stroke-width="1.5"{dashes}/>'
        f'<path d="M{x2 + head:g} {y - 5:g} L{x2:g} {y:g} L{x2 + head:g} {y + 5:g}" '
        f'fill="none" stroke="{color}" stroke-width="1.5"/>'
    )


def down(x: float, y1: float, y2: float, color: str) -> str:
    """An arrow down a column, from ``y1`` to ``y2``."""
    return (
        f'<line x1="{x:g}" y1="{y1:g}" x2="{x:g}" y2="{y2:g}" stroke="{color}" '
        f'stroke-width="1.5"/>'
        f'<path d="M{x - 5:g} {y2 - 8:g} L{x:g} {y2:g} L{x + 5:g} {y2 - 8:g}" '
        f'fill="none" stroke="{color}" stroke-width="1.5"/>'
    )


def image(body: list[str], height: float, label: str, width: float = WIDTH) -> str:
    """Wrap ``body`` in an SVG image, on white, with ``label`` for screen readers."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}" role="img" aria-label="{escape(label)}">\n'
        f'<rect width="{width:g}" height="{height:g}" fill="#ffffff"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )
