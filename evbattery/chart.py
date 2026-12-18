"""
chart.py - draws the battery health chart as an SVG image.

SVG ("Scalable Vector Graphics") is a picture described in text: lines,
circles and labels with coordinates. Any web browser can open it, so we
can make a chart with plain Python and no extra libraries to install.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from .analysis import HealthReport, state_of_health
from .data import Reading

# Size of the picture and of the empty margin around the plot area (pixels)
WIDTH, HEIGHT = 800, 450
LEFT, RIGHT, TOP, BOTTOM = 70, 30, 50, 60


def save_chart(readings: list[Reading], report: HealthReport,
               path: str | Path = "output/battery_health.svg") -> Path:
    """Build the chart and write it to `path`. Returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_svg(readings, report), encoding="utf-8")
    return path


def build_svg(readings: list[Reading], report: HealthReport) -> str:
    rated = report.rated_capacity_kwh
    points = [(r.day, state_of_health(r.capacity_kwh, rated)) for r in readings]

    # ---- Decide what range of dates (x) and health % (y) the chart covers ----
    start = points[0][0]
    future = [d for d in (report.date_at_threshold, report.date_range[1]) if d]
    end = max([points[-1][0], *future])
    if end == start:
        end = date(start.year + 1, start.month, 1)
    curve_end = report.model.health_at((end - start).days / 365.25)
    y_top = max(100.0, max(s for _, s in points)) + 1
    y_bottom = min(report.threshold_percent, curve_end, min(s for _, s in points)) - 2

    # ---- Helpers that turn a date / percentage into pixel positions ----
    plot_w = WIDTH - LEFT - RIGHT
    plot_h = HEIGHT - TOP - BOTTOM

    def x_of(d: date) -> float:
        return LEFT + (d - start).days / (end - start).days * plot_w

    def y_of(percent: float) -> float:          # SVG's y grows downwards, so flip it
        return TOP + (y_top - percent) / (y_top - y_bottom) * plot_h

    parts: list[str] = []          # we collect SVG pieces here, then join them

    # ---- Grid lines and y-axis labels every 5 % ----
    level = int(y_bottom // 5 * 5 + 5)
    while level <= y_top:
        y = y_of(level)
        parts.append(f'<line x1="{LEFT}" y1="{y:.1f}" x2="{WIDTH - RIGHT}" y2="{y:.1f}" stroke="#e5e5e5"/>')
        parts.append(f'<text x="{LEFT - 8}" y="{y + 4:.1f}" text-anchor="end">{level}%</text>')
        level += 5

    # ---- x-axis labels: one per year, or every 2/5/10 years if the span is long ----
    span_years = end.year - start.year
    step = next(s for s in (1, 2, 5, 10, 20, 50) if span_years / s <= 12)
    first_label = (start.year // step + 1) * step
    for year in range(first_label, end.year + 1, step):
        x = x_of(date(year, 1, 1))
        parts.append(f'<line x1="{x:.1f}" y1="{TOP}" x2="{x:.1f}" y2="{HEIGHT - BOTTOM}" stroke="#f0f0f0"/>')
        parts.append(f'<text x="{x:.1f}" y="{HEIGHT - BOTTOM + 20}" text-anchor="middle">{year}</text>')

    # ---- The "worn out" threshold line ----
    ty = y_of(report.threshold_percent)
    parts.append(f'<line x1="{LEFT}" y1="{ty:.1f}" x2="{WIDTH - RIGHT}" y2="{ty:.1f}" '
                 f'stroke="#d9534f" stroke-width="2" stroke-dasharray="8 5"/>')
    parts.append(f'<text x="{LEFT + 6}" y="{ty - 6:.1f}" text-anchor="start" fill="#d9534f">'
                 f'worn-out line ({report.threshold_percent:.0f}%)</text>')

    # ---- Likely range: a shaded band around the threshold line ----
    early, late = report.date_range
    if early and late:
        x1, x2 = x_of(early), x_of(late)
        parts.append(f'<rect x="{x1:.1f}" y="{ty - 10:.1f}" width="{max(x2 - x1, 2):.1f}" height="20" '
                     f'fill="#f0ad4e" fill-opacity="0.35"><title>likely range: {early:%b %Y} - '
                     f'{late:%b %Y}</title></rect>')

    # ---- The fitted ageing curve: solid over the data, dotted into the future ----
    def curve_points(d_from: date, d_to: date, steps: int = 60) -> str:
        pts = []
        for i in range(steps + 1):
            d = d_from + (d_to - d_from) * i / steps
            age = (d - start).days / 365.25
            pts.append(f"{x_of(d):.1f},{y_of(report.model.health_at(age)):.1f}")
        return " ".join(pts)

    parts.append(f'<polyline points="{curve_points(start, report.last_day)}" fill="none" '
                 f'stroke="#888" stroke-width="2"/>')
    if report.last_day < end:
        parts.append(f'<polyline points="{curve_points(report.last_day, end)}" fill="none" '
                     f'stroke="#888" stroke-width="2" stroke-dasharray="2 4"/>')
    if report.date_at_threshold and report.years_to_threshold:
        parts.append(f'<text x="{x_of(report.date_at_threshold):.1f}" y="{ty + 26:.1f}" '
                     f'text-anchor="end" fill="#555">predicted: {report.date_at_threshold:%b %Y}</text>')

    # ---- The measured readings: a line joining them, plus a dot for each ----
    odd_days = {r.day for r in report.outliers}
    good = [(d, s) for d, s in points if d not in odd_days]
    line = " ".join(f"{x_of(d):.1f},{y_of(s):.1f}" for d, s in good)
    parts.append(f'<polyline points="{line}" fill="none" stroke="#2b7bba" stroke-width="1.5"/>')
    for d, s in points:
        if d in odd_days:       # unusual readings: hollow red ring, not used in the fit
            parts.append(f'<circle cx="{x_of(d):.1f}" cy="{y_of(s):.1f}" r="5" fill="none" '
                         f'stroke="#d9534f" stroke-width="2"><title>{d}: {s:.1f}% (set aside as '
                         f'unusual)</title></circle>')
        else:
            parts.append(f'<circle cx="{x_of(d):.1f}" cy="{y_of(s):.1f}" r="3.5" fill="#2b7bba">'
                         f'<title>{d}: {s:.1f}%</title></circle>')   # <title> = hover tooltip

    # ---- Frame, title and axis names ----
    parts.append(f'<rect x="{LEFT}" y="{TOP}" width="{plot_w}" height="{plot_h}" fill="none" stroke="#999"/>')
    parts.append(f'<text x="{WIDTH / 2}" y="28" text-anchor="middle" font-size="18" font-weight="bold">'
                 f'Battery State of Health - now {report.current_soh:.1f}%</text>')
    parts.append(f'<text x="18" y="{TOP + plot_h / 2}" text-anchor="middle" '
                 f'transform="rotate(-90 18 {TOP + plot_h / 2})">State of Health</text>')

    body = "\n  ".join(parts)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
            f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="Segoe UI, Arial, sans-serif" font-size="12">\n'
            f'  <rect width="100%" height="100%" fill="white"/>\n  {body}\n</svg>\n')
