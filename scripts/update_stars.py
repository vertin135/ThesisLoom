"""Generate docs/stars.svg from real GitHub stargazer timestamps.

Uses only the standard library.  Works without a token for public repos,
and uses GH_TOKEN when available for higher rate limits.
"""

from __future__ import annotations

import datetime as dt
import json
import os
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


def render_svg(points: list[dt.datetime], total: int, repo: str) -> str:
    width, height = 640, 200
    left, right, top, bottom = 56, 24, 42, 36
    plot_w, plot_h = width - left - right, height - top - bottom
    accent = "#b6452c"
    muted = "#8b949e"
    grid = "#30363d"

    today = dt.datetime.now(dt.timezone.utc)
    if points:
        start = min(points[0], today - dt.timedelta(days=1))
        end = max(points[-1], today)
        span = max((end - start).total_seconds(), 3600)
        xs = [left + (p - start).total_seconds() / span * plot_w for p in points]
        ys = [top + plot_h - (i + 1) / max(total, len(points)) * plot_h for i in range(len(points))]
        polyline = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
        area = f"M {xs[0]:.1f},{top + plot_h:.1f} " + " ".join(
            f"L {x:.1f},{y:.1f}" for x, y in zip(xs, ys)
        ) + f" L {xs[-1]:.1f},{top + plot_h:.1f} Z"
        first_date = start.strftime("%Y-%m-%d")
        last_date = end.strftime("%Y-%m-%d")
    else:
        polyline = ""
        area = ""
        first_date = today.strftime("%Y-%m-%d")
        last_date = first_date

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="GitHub star trend for {_esc(repo)}">',
        f'<rect width="{width}" height="{height}" fill="none"/>',
        f'<text x="{left}" y="24" fill="{muted}" font-family="system-ui, -apple-system, sans-serif" font-size="13">GitHub Stars · {_esc(repo)}</text>',
        f'<text x="{width - right}" y="24" text-anchor="end" fill="{accent}" font-family="system-ui, -apple-system, sans-serif" font-size="20" font-weight="700">{total}</text>',
    ]
    for i in range(3):
        y = top + plot_h * i / 2
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" stroke="{grid}" stroke-width="1" stroke-dasharray="3 3"/>')
        value = max(total, 1) * (2 - i) / 2
        lines.append(f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{muted}" font-family="system-ui, sans-serif" font-size="11">{value:.0f}</text>')
    if area:
        lines.append(f'<path d="{area}" fill="{accent}" fill-opacity="0.14"/>')
        lines.append(f'<polyline points="{polyline}" fill="none" stroke="{accent}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
        lines.append(f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="3.5" fill="{accent}"/>')
    else:
        lines.append(f'<text x="{width / 2:.0f}" y="{top + plot_h / 2 + 4:.0f}" text-anchor="middle" fill="{muted}" font-family="system-ui, sans-serif" font-size="13">Be the first to star this repository</text>')
    lines.append(f'<text x="{left}" y="{height - 12}" fill="{muted}" font-family="system-ui, sans-serif" font-size="11">{first_date}</text>')
    lines.append(f'<text x="{width - right}" y="{height - 12}" text-anchor="end" fill="{muted}" font-family="system-ui, sans-serif" font-size="11">{last_date}</text>')
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def main() -> int:
    points = fetch_stargazers(REPO)
    total = max(fetch_total(REPO), len(points))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render_svg(points, total, REPO), encoding="utf-8")
    print(f"Wrote {OUT} ({total} stars, {len(points)} timestamped)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
