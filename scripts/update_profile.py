#!/usr/bin/env python3
"""Generate minimal flat light/dark SVG charts for @thichankem's GitHub profile.

Designed to match GitHub's native typography and palette with zero glows,
gradients, or decorative chrome. Excludes private repos and .ipynb image bloat.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
import urllib.request
from pathlib import Path

USERNAME = "thichankem"
ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    repositories(first: 100, privacy: PUBLIC, isFork: false) {
      totalCount
      nodes {
        primaryLanguage { name color }
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
          }
        }
      }
    }
  }
}
"""

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "fg": "#e6edf3",
        "muted": "#8b949e",
        "rule": "#30363d",
        "bar": "#238636",
        "bar_dim": "#1f6feb",
        "bar_peak": "#3fb950",
        "track": "#21262d",
    },
    "light": {
        "bg": "#ffffff",
        "fg": "#1f2328",
        "muted": "#656d76",
        "rule": "#d0d7de",
        "bar": "#1a7f37",
        "bar_dim": "#0969da",
        "bar_peak": "#2da44e",
        "track": "#eaeef2",
    },
}

LANG_COLORS_DARK = {
    "Python": "#3572A5",
    "TypeScript": "#3178c6",
    "JavaScript": "#e3b341",
    "C": "#8b949e",
    "Java": "#b07219",
    "CSS": "#8957e5",
    "Kotlin": "#A97BFF",
}


def fetch_live_graphql(token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data


def compute_stats(raw: dict) -> dict:
    user = raw["data"]["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]

    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    longest = 0
    run = 0
    monthly: dict[str, int] = {}

    for d in days:
        c = int(d["contributionCount"])
        if c > 0:
            run += 1
            longest = max(longest, run)
        else:
            run = 0
        ym = d["date"][:7]
        monthly[ym] = monthly.get(ym, 0) + c

    months = sorted(monthly.keys())[-12:]
    series = [(ym, monthly[ym]) for ym in months]

    lang_bytes: dict[str, int] = {}
    for r in user["repositories"]["nodes"]:
        for edge in r.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            if name == "Jupyter Notebook":
                continue
            lang_bytes[name] = lang_bytes.get(name, 0) + int(edge["size"])

    total_bytes = sum(lang_bytes.values()) or 1
    top_langs = [
        {
            "name": name,
            "pct": round(size * 100 / total_bytes, 1),
            "color": LANG_COLORS_DARK.get(name, "#6e7681"),
        }
        for name, size in sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)[:6]
    ]

    return {
        "total": int(cal["totalContributions"]),
        "active_days": active_days,
        "longest_streak": longest,
        "series": series,
        "top_langs": top_langs,
    }


def render_svg(stats: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    series = stats["series"]
    max_v = max((v for _, v in series), default=1) or 1
    peak_i = max(range(len(series)), key=lambda i: series[i][1])

    # Left chart: 12 crisp vertical flat bars
    x0, base_y, max_h, slot, bar_w = 0, 128, 76, 36, 22
    bars = []
    for i, (ym, val) in enumerate(series):
        m_num = int(ym.split("-")[1])
        bx = x0 + i * slot
        bh = max(2, round((val / max_v) * max_h)) if val > 0 else 2
        by = base_y - bh
        if val == 0:
            fill = t["track"]
        elif i == peak_i:
            fill = t["bar_peak"]
        else:
            fill = t["bar"]
        bars.append(f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{bh}" rx="2" fill="{fill}"/>')
        bars.append(
            f'<text x="{bx + bar_w/2:.1f}" y="{base_y + 16}" text-anchor="middle" '
            f'font-family="{MONO}" font-size="10.5" fill="{t["muted"]}">T{m_num}</text>'
        )
        if i == peak_i:
            bars.append(
                f'<text x="{bx + bar_w/2:.1f}" y="{by - 6}" text-anchor="middle" '
                f'font-family="{MONO}" font-size="10.5" fill="{t["fg"]}">{val}</text>'
            )

    # Right chart: thin crisp language bars
    rx, r_bar_x, r_bar_w = 486, 578, 186
    max_pct = max((l["pct"] for l in stats["top_langs"]), default=1) or 1
    lang_rows = []
    for i, lang in enumerate(stats["top_langs"]):
        ry = 48 + i * 20
        lw = max(3, round((lang["pct"] / max_pct) * r_bar_w))
        lang_rows.append(
            f'<text x="{rx}" y="{ry + 4}" font-family="{FONT}" font-size="12" fill="{t["fg"]}">{html.escape(lang["name"])}</text>'
        )
        lang_rows.append(f'<rect x="{r_bar_x}" y="{ry - 3}" width="{r_bar_w}" height="6" rx="3" fill="{t["track"]}"/>')
        lang_rows.append(f'<rect x="{r_bar_x}" y="{ry - 3}" width="{lw}" height="6" rx="3" fill="{lang["color"]}"/>')
        lang_rows.append(
            f'<text x="826" y="{ry + 4}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{t["muted"]}">{lang["pct"]:.1f}%</text>'
        )

    subtitle = f"{stats['total']:,} đóng góp trong {stats['active_days']} ngày, chuỗi dài nhất {stats['longest_streak']} ngày"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="830" height="172" viewBox="0 0 830 172" role="img" aria-label="Thống kê hoạt động và ngôn ngữ của thichankem">
  <rect width="830" height="172" fill="{t['bg']}"/>

  <!-- Left: Monthly contributions -->
  <text x="0" y="18" font-family="{FONT}" font-size="12.5" font-weight="600" fill="{t['fg']}">Đóng góp 12 tháng qua</text>
  <text x="0" y="36" font-family="{FONT}" font-size="11.5" fill="{t['muted']}">{html.escape(subtitle)}</text>
  <line x1="0" y1="{base_y + 0.5}" x2="430" y2="{base_y + 0.5}" stroke="{t['rule']}" stroke-width="1"/>
  {''.join(bars)}

  <!-- Subtle vertical divider -->
  <line x1="458" y1="8" x2="458" y2="156" stroke="{t['rule']}" stroke-width="1"/>

  <!-- Right: Code breakdown excluding .ipynb -->
  <text x="{rx}" y="18" font-family="{FONT}" font-size="12.5" font-weight="600" fill="{t['fg']}">Ngôn ngữ viết thực</text>
  <text x="{rx}" y="35" font-family="{FONT}" font-size="11" fill="{t['muted']}">Không tính ảnh nhúng trong .ipynb</text>
  {''.join(lang_rows)}
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-snapshot", type=Path)
    args = parser.parse_args()

    if args.from_snapshot:
        raw = json.loads(args.from_snapshot.read_text(encoding="utf-8-sig"))
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            print("Missing GITHUB_TOKEN or --from-snapshot", file=sys.stderr)
            return 1
        raw = fetch_live_graphql(token)

    stats = compute_stats(raw)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for theme in ("dark", "light"):
        out = ASSETS_DIR / f"activity-{theme}.svg"
        out.write_text(render_svg(stats, theme), encoding="utf-8")
        print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
