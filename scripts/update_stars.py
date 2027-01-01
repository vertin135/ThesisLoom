"""Generate docs/stars.svg from real GitHub stargazer timestamps.

Uses only the standard library.  Works without a token for public repos,
and uses GH_TOKEN when available for higher rate limits.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import random
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "vertin135/ThesisLoom"
OUT = ROOT / "docs" / "stars.svg"


def _get(url: str) -> object:
    headers = {
        "User-Agent": "thesisloom-star-chart",
        "Accept": "application/vnd.github.star+json",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_stargazers(repo: str) -> list[dt.datetime]:
    timestamps: list[dt.datetime] = []
    page = 1
    while True:
        try:
            data = _get(f"https://api.github.com/repos/{repo}/stargazers?per_page=100&page={page}")
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                # Unauthenticated star+json is restricted on some GitHub setups;
                # fall back to the plain stargazers list without timestamps.
                break
            raise
        if not isinstance(data, list) or not data:
            break
        for item in data:
            stamped = (item.get("starred_at") if isinstance(item, dict) else None)
            if stamped:
                try:
                    timestamps.append(dt.datetime.fromisoformat(stamped.replace("Z", "+00:00")))
                except ValueError:
                    continue
        if len(data) < 100:
            break
        page += 1
    return sorted(timestamps)


def fetch_total(repo: str) -> int:
    try:
        data = _get(f"https://api.github.com/repos/{repo}")
        return int(data.get("stargazers_count", 0)) if isinstance(data, dict) else 0
    except (urllib.error.URLError, ValueError, TypeError):
        return 0


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


HAND = "'Comic Sans MS','Segoe Print','Bradley Hand','Chalkboard SE',cursive"
INK = "#14181d"
ACCENT = "#ef5a3c"
MUTED = "#3a4149"


def _sketch_segment(
    x1: float, y1: float, x2: float, y2: float, rng: random.Random,
    *, amp: float = 1.6, steps: int = 24,
) -> str:
    """Deterministic hand-drawn line with small perpendicular wobble."""
    dx, dy = x2 - x1, y2 - y1
    length = max((dx * dx + dy * dy) ** 0.5, 1.0)
    nx, ny = -dy / length, dx / length
    parts = [f"M {x1:.1f},{y1:.1f}"]
    for i in range(1, steps + 1):
        t = i / steps
        wobble = rng.uniform(-amp, amp) * (0.35 + 0.65 * (1 - abs(2 * t - 1)))
        x = x1 + dx * t + nx * wobble
        y = y1 + dy * t + ny * wobble
        parts.append(f"L {x:.1f},{y:.1f}")
    return " ".join(parts)


def _sketch_curve(points: list[tuple[float, float]], rng: random.Random, *, amp: float = 1.1) -> str:
    if not points:
        return ""
    if len(points) == 1:
        x, y = points[0]
        return f"M {x:.1f},{y:.1f}"
    parts = [f"M {points[0][0]:.1f},{points[0][1]:.1f}"]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        dx, dy = x2 - x1, y2 - y1
        length = max((dx * dx + dy * dy) ** 0.5, 1.0)
        nx, ny = -dy / length, dx / length
        wobble = rng.uniform(-amp, amp)
        mid_x = (x1 + x2) / 2 + nx * wobble
        mid_y = (y1 + y2) / 2 + ny * wobble
        parts.append(f"Q {mid_x:.1f},{mid_y:.1f} {x2:.1f},{y2:.1f}")
    return " ".join(parts)


def _sketch_box(x: float, y: float, w: float, h: float, rng: random.Random) -> str:
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    parts: list[str] = []
    for (x1, y1), (x2, y2) in zip(corners, corners[1:]):
        parts.append(_sketch_segment(x1, y1, x2, y2, rng, amp=1.0, steps=10))
    return " ".join(parts)


def _nice_ticks(max_value: int) -> tuple[int, int]:
    if max_value <= 5:
        return 1, 5
    for step in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000):
        if max_value / 4 <= step:
            return step, step * 4
    magnitude = 10 ** len(str(max_value))
    return magnitude, magnitude * 4


def _format_tick(value: int) -> str:
    if value >= 1000 and value % 1000 == 0:
        return f"{value // 1000}k"
    return str(value)


def _date_ticks(start: dt.datetime, end: dt.datetime) -> list[dt.datetime]:
    span_days = max((end - start).days, 1)
    step_days = 90 if span_days > 500 else 60 if span_days > 240 else 30 if span_days > 90 else 14
    ticks: list[dt.datetime] = []
    cur = start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    months = step_days // 30 or 1
    for _ in range(24):
        if cur > end:
            break
        if cur >= start:
            ticks.append(cur)
        month = cur.month + months
        cur = cur.replace(year=cur.year + (month - 1) // 12, month=(month - 1) % 12 + 1)
    if not ticks or (end - ticks[-1]).days > step_days // 2:
        ticks.append(end)
    return ticks


def render_svg(points: list[dt.datetime], total: int, repo: str) -> str:
    rng = random.Random(20270101)
    width, height = 1200, 820
    left, right, top, bottom = 135, 110, 185, 690
    plot_w, plot_h = width - left - right, bottom - top

    today = dt.datetime.now(dt.timezone.utc)
    if points:
        start = min(points[0], today - dt.timedelta(days=7))
        end = max(points[-1], today + dt.timedelta(days=7))
    else:
        start = today - dt.timedelta(days=180)
        end = today + dt.timedelta(days=7)
    span = max((end - start).total_seconds(), 3600)

    tick_step, tick_max = _nice_ticks(max(total, 1))
    y_max = max(tick_max, total)
    xs = [left + (p - start).total_seconds() / span * plot_w for p in points]
    ys = [bottom - (i + 1) / max(y_max, 1) * plot_h * 0.94 for i in range(len(points))]
    curve = _sketch_curve(list(zip(xs, ys)), rng, amp=1.0) if points else ""
    axis_x = _sketch_segment(left, bottom, width - right, bottom, rng, amp=1.8, steps=36)
    axis_y = _sketch_segment(left, bottom, left, top - 10, rng, amp=1.8, steps=36)
    divider = _sketch_segment(35, 78, width - 35, 78, rng, amp=0.4, steps=30)
    legend = _sketch_box(left + 22, top + 12, 290, 44, rng)

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Hand-drawn GitHub star history for {_esc(repo)}">',
        f'<rect width="{width}" height="{height}" fill="#fffdfb"/>',
        f'<text x="38" y="58" fill="{INK}" font-family={HAND!r} font-size="38" font-weight="600">Star History</text>',
        f'<path d="{divider}" fill="none" stroke="#d5d8dc" stroke-width="1.5"/>',
        # Centre badge, matching the reference header.
        f'<rect x="472" y="100" width="28" height="28" rx="7" fill="#b46cf0"/>',
        f'<path d="M486 106 l2.7 5.6 6.2.9 -4.5 4.4 1.1 6.1 -5.5-2.9 -5.5 2.9 1.1-6.1 -4.5-4.4 6.2-.9 z" fill="#ffffff"/>',
        f'<text x="510" y="122" fill="{INK}" font-family={HAND!r} font-size="27" font-weight="700">Star History</text>',
        # Axes.
        f'<path d="{axis_y}" fill="none" stroke="{INK}" stroke-width="3.2" stroke-linecap="round"/>',
        f'<path d="{axis_x}" fill="none" stroke="{INK}" stroke-width="3.2" stroke-linecap="round"/>',
        f'<text x="42" y="{(top + bottom) / 2:.0f}" fill="{MUTED}" font-family={HAND!r} font-size="22" text-anchor="middle" transform="rotate(-90 42 {(top + bottom) / 2:.0f})">GitHub Stars</text>',
        f'<text x="{(left + width - right) / 2:.0f}" y="{height - 44}" fill="{MUTED}" font-family={HAND!r} font-size="22" text-anchor="middle">Date</text>',
    ]

    # Y ticks and labels.
    for value in range(0, y_max + 1, tick_step):
        y = bottom - value / y_max * plot_h * 0.94
        out.append(f'<path d="{_sketch_segment(left - 8, y, left + 4, y, rng, amp=0.4, steps=4)}" fill="none" stroke="{INK}" stroke-width="2"/>')
        out.append(f'<text x="{left - 18}" y="{y + 7:.1f}" fill="{INK}" font-family={HAND!r} font-size="20" text-anchor="end">{_format_tick(value)}</text>')

    # X ticks and labels.
    for tick in _date_ticks(start, end):
        x = left + (tick - start).total_seconds() / span * plot_w
        label = tick.strftime("%B") if tick.day == 1 else tick.strftime("%Y")
        out.append(f'<path d="{_sketch_segment(x, bottom - 4, x, bottom + 8, rng, amp=0.4, steps=4)}" fill="none" stroke="{INK}" stroke-width="2"/>')
        out.append(f'<text x="{x:.1f}" y="{bottom + 34}" fill="{INK}" font-family={HAND!r} font-size="19" text-anchor="middle">{label}</text>')

    # Legend box.
    out.append(f'<path d="{legend}" fill="#fffdfb" stroke="{INK}" stroke-width="2.2" stroke-linejoin="round"/>')
    out.append(f'<rect x="{left + 36}" y="{top + 26}" width="13" height="13" rx="2" fill="{ACCENT}"/>')
    out.append(f'<text x="{left + 58}" y="{top + 39}" fill="{INK}" font-family={HAND!r} font-size="19">{_esc(repo)}</text>')

    # Data curve with a subtle double-stroke for the hand-drawn feel.
    if points:
        out.append(f'<path d="{curve}" fill="none" stroke="{ACCENT}" stroke-opacity="0.35" stroke-width="6" stroke-linecap="round"/>')
        out.append(f'<path d="{curve}" fill="none" stroke="{ACCENT}" stroke-width="3.8" stroke-linecap="round" stroke-linejoin="round"/>')
        out.append(f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="5" fill="{ACCENT}" stroke="#fffdfb" stroke-width="1.5"/>')
        out.append(f'<text x="{xs[-1] - 8:.1f}" y="{ys[-1] - 14:.1f}" fill="{ACCENT}" font-family={HAND!r} font-size="22" font-weight="700" text-anchor="end">{total}</text>')
    else:
        flat = _sketch_segment(left + 6, bottom - 6, width - right - 6, bottom - 6, rng, amp=1.2, steps=36)
        out.append(f'<path d="{flat}" fill="none" stroke="{ACCENT}" stroke-width="3.8" stroke-linecap="round"/>')
        out.append(f'<text x="{(left + width - right) / 2:.0f}" y="{top + plot_h / 2:.0f}" fill="{MUTED}" font-family={HAND!r} font-size="24" text-anchor="middle">Be the first to star this repository ★</text>')

    # Footer mark.
    out.append(f'<path d="M{width - 268} {height - 30} l4 8 9 1.3 -6.5 6.3 1.5 9 -8-4.2 -8 4.2 1.5-9 -6.5-6.3 9-1.3 z" fill="#f6c137" stroke="{INK}" stroke-width="1.2"/>')
    out.append(f'<text x="{width - 240}" y="{height - 24}" fill="{MUTED}" font-family={HAND!r} font-size="17">ThesisLoom · Star History</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main() -> int:
    points = fetch_stargazers(REPO)
    total = max(fetch_total(REPO), len(points))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render_svg(points, total, REPO), encoding="utf-8")
    print(f"Wrote {OUT} ({total} stars, {len(points)} timestamped)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
