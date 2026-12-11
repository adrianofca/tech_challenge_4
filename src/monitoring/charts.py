"""Gráficos de linha em SVG puro, sem bibliotecas externas.

O painel precisa abrir offline e sem CDN, então os gráficos são desenhados à mão.
"""

from html import escape

PALETTE = ("#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c", "#0891b2")
GREY = "#6b7280"
WIDTH, HEIGHT = 680, 340
LEFT, RIGHT, TOP, BOTTOM = 70, 20, 40, 90
TICKS = 4
LEGEND_COLUMNS = 3
LEGEND_STEP_X, LEGEND_STEP_Y = 200, 18


def line_chart(
    title: str,
    x_labels: list[str],
    series: dict[str, list[float]],
    thresholds: list[tuple[float, str]] | None = None,
    value_format: str = "{:.2f}",
) -> str:
    """Gráfico de linhas com séries nomeadas e linhas horizontais de referência."""
    thresholds = thresholds or []
    values = [v for line in series.values() for v in line] + [t for t, _ in thresholds]
    low, high = _domain(values)
    body = [
        f'<text x="{LEFT}" y="22" class="chart-title">{escape(title)}</text>',
        *_grid(low, high, value_format),
        *_x_axis(x_labels),
        *_threshold_lines(thresholds, low, high),
    ]
    for index, (_, line) in enumerate(series.items()):
        color = PALETTE[index % len(PALETTE)]
        body.append(_polyline(line, x_labels, low, high, color))
    entries = [(name, PALETTE[i % len(PALETTE)]) for i, name in enumerate(series)]
    entries += [(label, GREY) for _, label in thresholds]
    body.append(_legend(entries))
    return (
        f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{escape(title)}" '
        'xmlns="http://www.w3.org/2000/svg">' + "".join(body) + "</svg>"
    )


def _domain(values: list[float]) -> tuple[float, float]:
    low, high = min(values), max(values)
    if high == low:
        high = low + 1.0
    padding = (high - low) * 0.08
    return max(0.0, low - padding), high + padding


def _x(index: int, count: int) -> float:
    span = WIDTH - LEFT - RIGHT
    return LEFT + (span / 2 if count == 1 else span * index / (count - 1))


def _y(value: float, low: float, high: float) -> float:
    span = HEIGHT - TOP - BOTTOM
    return TOP + span * (1 - (value - low) / (high - low))


def _hline(y: float, css_class: str) -> str:
    return f'<line x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" class="{css_class}"/>'


def _grid(low: float, high: float, value_format: str) -> list[str]:
    parts = []
    for step in range(TICKS + 1):
        value = low + (high - low) * step / TICKS
        y = _y(value, low, high)
        parts.append(_hline(y, "grid"))
        label = escape(value_format.format(value))
        parts.append(
            f'<text x="{LEFT - 8}" y="{y + 4:.1f}" class="tick" text-anchor="end">{label}</text>'
        )
    return parts


def _x_axis(x_labels: list[str]) -> list[str]:
    baseline = HEIGHT - BOTTOM
    parts = [_hline(baseline, "axis")]
    for index, label in enumerate(x_labels):
        x = _x(index, len(x_labels))
        parts.append(
            f'<text x="{x:.1f}" y="{baseline + 18}" class="tick" '
            f'text-anchor="middle">{escape(label)}</text>'
        )
    return parts


def _threshold_lines(thresholds: list[tuple[float, str]], low: float, high: float) -> list[str]:
    parts = []
    for value, _ in thresholds:
        parts.append(_hline(_y(value, low, high), "threshold"))
    return parts


def _polyline(line: list[float], x_labels: list[str], low: float, high: float, color: str) -> str:
    count = len(x_labels)
    points = " ".join(f"{_x(i, count):.1f},{_y(v, low, high):.1f}" for i, v in enumerate(line))
    dots = "".join(
        f'<circle cx="{_x(i, count):.1f}" cy="{_y(v, low, high):.1f}" r="3.5" fill="{color}"/>'
        for i, v in enumerate(line)
    )
    stroke = f'fill="none" stroke="{color}" stroke-width="2.2"'
    return f'<polyline points="{points}" {stroke}/>' + dots


def _legend(entries: list[tuple[str, str]]) -> str:
    parts = []
    base_y = HEIGHT - BOTTOM + 34
    for index, (name, color) in enumerate(entries):
        x = LEFT + (index % LEGEND_COLUMNS) * LEGEND_STEP_X
        y = base_y + (index // LEGEND_COLUMNS) * LEGEND_STEP_Y
        parts.append(f'<rect x="{x}" y="{y - 10}" width="12" height="12" fill="{color}"/>')
        parts.append(f'<text x="{x + 18}" y="{y}" class="tick">{escape(name)}</text>')
    return "".join(parts)
