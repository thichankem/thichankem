#!/usr/bin/env python3
"""Generate custom SVG dashboards for the @thichankem GitHub Profile README.

Works both offline (from a saved GitHub GraphQL JSON snapshot) and inside
GitHub Actions (using GITHUB_TOKEN to query the public GraphQL API).
Strictly excludes private repositories and embedded .ipynb image bloat.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = "thichankem"
ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    location
    followers { totalCount }
    repositories(first: 100, privacy: PUBLIC, isFork: false, orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      nodes {
        name
        stargazerCount
        primaryLanguage { name color }
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoryContributions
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

FONT_SANS = "'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fetch_live_graphql(token: str) -> dict:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-updater",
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
    peak_day = {"date": "", "contributionCount": 0}
    monthly: dict[str, int] = {}

    for d in days:
        c = int(d["contributionCount"])
        if c > 0:
            run += 1
            longest = max(longest, run)
        else:
            run = 0
        if c > peak_day["contributionCount"]:
            peak_day = {"date": d["date"], "contributionCount": c}
        ym = d["date"][:7]
        monthly[ym] = monthly.get(ym, 0) + c

    current_streak = 0
    for i in range(len(days) - 1, -1, -1):
        c = int(days[i]["contributionCount"])
        if c > 0:
            current_streak += 1
        elif i == len(days) - 1:
            continue
        else:
            break

    # Pick latest 12 full/current months
    all_months = sorted(monthly.keys())[-12:]
    month_series = [(ym, monthly[ym]) for ym in all_months]

    repos = user["repositories"]["nodes"]
    public_repos = int(user["repositories"]["totalCount"])
    total_stars = sum(int(r["stargazerCount"]) for r in repos)

    # Code bytes excluding Jupyter Notebook embedded base64 plots
    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    repo_langs: dict[str, int] = {}

    for r in repos:
        pl = r.get("primaryLanguage")
        if pl and pl.get("name"):
            pname = pl["name"]
            repo_langs[pname] = repo_langs.get(pname, 0) + 1
            lang_colors.setdefault(pname, pl.get("color") or "#64748b")
        for edge in r.get("languages", {}).get("edges", []):
            lname = edge["node"]["name"]
            if lname == "Jupyter Notebook":
                continue
            lang_bytes[lname] = lang_bytes.get(lname, 0) + int(edge["size"])
            lang_colors.setdefault(lname, edge["node"].get("color") or "#64748b")

    # Friendly vivid overrides for dark surface legibility
    color_overrides = {
        "Python": "#3b82f6",
        "TypeScript": "#38bdf8",
        "JavaScript": "#facc15",
        "C": "#94a3b8",
        "Java": "#f59e0b",
        "CSS": "#a78bfa",
        "Kotlin": "#c084fc",
        "HTML": "#fb7185",
        "Jupyter Notebook": "#fb923c",
        "MATLAB": "#2dd4bf",
    }

    total_bytes = sum(lang_bytes.values()) or 1
    top_bytes = [
        {
            "name": name,
            "pct": round(size * 100 / total_bytes, 1),
            "kb": round(size / 1024),
            "color": color_overrides.get(name, lang_colors.get(name, "#64748b")),
        }
        for name, size in sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)[:8]
    ]

    top_repos = [
        {
            "name": name,
            "count": count,
            "color": color_overrides.get(name, lang_colors.get(name, "#64748b")),
        }
        for name, count in sorted(repo_langs.items(), key=lambda x: x[1], reverse=True)[:8]
    ]

    last_date = days[-1]["date"] if days else datetime.now(timezone.utc).strftime("%Y-%m-%d")

    return {
        "total_contributions": int(cal["totalContributions"]),
        "commits": int(user["contributionsCollection"]["totalCommitContributions"]),
        "prs": int(user["contributionsCollection"]["totalPullRequestContributions"]),
        "issues": int(user["contributionsCollection"]["totalIssueContributions"]),
        "repos_created": int(user["contributionsCollection"]["totalRepositoryContributions"]),
        "active_days": active_days,
        "total_days": len(days),
        "longest_streak": longest,
        "current_streak": current_streak,
        "peak_count": peak_day["contributionCount"],
        "peak_date": peak_day["date"],
        "public_repos": public_repos,
        "total_stars": total_stars,
        "followers": int(user["followers"]["totalCount"]),
        "month_series": month_series,
        "top_bytes": top_bytes,
        "top_repos": top_repos,
        "last_date": last_date,
    }


def fmt_int(n: int) -> str:
    return f"{n:,}"


def fmt_short_date(iso: str) -> str:
    if len(iso) < 10:
        return iso
    y, m, d = iso[:10].split("-")
    return f"{d} {MONTH_LABELS[int(m) - 1]} {y}"


def render_hero_banner(s: dict) -> str:
    # Subtle animated orbital constellation on the right representing 4 domains
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="310" viewBox="0 0 1200 310" role="img" aria-label="thichankem GitHub Profile Banner">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#070d1f"/>
      <stop offset="52%" stop-color="#0d1838"/>
      <stop offset="100%" stop-color="#132654"/>
    </linearGradient>
    <radialGradient id="glowBlue" cx="76%" cy="50%" r="42%">
      <stop offset="0%" stop-color="#2563eb" stop-opacity="0.48"/>
      <stop offset="55%" stop-color="#1d4ed8" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#0d1838" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glowAmber" cx="14%" cy="90%" r="36%">
      <stop offset="0%" stop-color="#f5b014" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#070d1f" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="accentBar" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="55%" stop-color="#3b82f6"/>
      <stop offset="100%" stop-color="#f5b014"/>
    </linearGradient>
    <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
      <path d="M 40 0 L 0 0 0 40" fill="none" stroke="#93b4f0" stroke-opacity="0.065" stroke-width="1"/>
    </pattern>
    <clipPath id="clip">
      <rect x="0.5" y="0.5" width="1199" height="309" rx="18"/>
    </clipPath>
    <style>
      .pulse {{ animation: pulse 3.2s ease-in-out infinite; }}
      .pulse-delay {{ animation: pulse 3.2s ease-in-out 1.4s infinite; }}
      .orbit-slow {{ transform-origin: 930px 155px; animation: spin 38s linear infinite; }}
      .orbit-rev {{ transform-origin: 930px 155px; animation: spinRev 28s linear infinite; }}
      .signal {{ stroke-dasharray: 8 10; animation: flow 10s linear infinite; }}
      @keyframes pulse {{ 0%, 100% {{ opacity: 0.72; }} 50% {{ opacity: 1; }} }}
      @keyframes spin {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
      @keyframes spinRev {{ from {{ transform: rotate(360deg); }} to {{ transform: rotate(0deg); }} }}
      @keyframes flow {{ from {{ stroke-dashoffset: 36; }} to {{ stroke-dashoffset: 0; }} }}
    </style>
  </defs>

  <g clip-path="url(#clip)">
    <rect width="1200" height="310" fill="url(#bg)"/>
    <rect width="1200" height="310" fill="url(#grid)"/>
    <rect width="1200" height="310" fill="url(#glowBlue)"/>
    <rect width="1200" height="310" fill="url(#glowAmber)"/>

    <!-- Orbital Blueprint Constellation -->
    <g opacity="0.9">
      <circle cx="930" cy="155" r="118" fill="none" stroke="#38bdf8" stroke-opacity="0.18" stroke-width="1.2"/>
      <circle cx="930" cy="155" r="82" fill="none" stroke="#60a5fa" stroke-opacity="0.22" stroke-width="1" stroke-dasharray="5 6"/>
      <circle cx="930" cy="155" r="46" fill="none" stroke="#f5b014" stroke-opacity="0.25" stroke-width="1.1"/>

      <!-- Crosshair drafting lines -->
      <line x1="780" y1="155" x2="1080" y2="155" stroke="#93b4f0" stroke-opacity="0.12" stroke-width="1"/>
      <line x1="930" y1="22" x2="930" y2="288" stroke="#93b4f0" stroke-opacity="0.12" stroke-width="1"/>

      <!-- Connecting data edges -->
      <g class="signal" fill="none" stroke-width="1.3">
        <path d="M 930 155 L 845 88 L 998 78 Z" stroke="#38bdf8" stroke-opacity="0.45"/>
        <path d="M 930 155 L 1034 198 L 870 232 Z" stroke="#f5b014" stroke-opacity="0.42"/>
      </g>

      <!-- Rotating orbit rings with nodes -->
      <g class="orbit-slow">
        <circle cx="1048" cy="155" r="5" fill="#38bdf8"/>
        <circle cx="812" cy="155" r="4" fill="#2dd4bf"/>
        <circle cx="930" cy="37" r="4.5" fill="#f5b014"/>
      </g>
      <g class="orbit-rev">
        <circle cx="930" cy="73" r="3.5" fill="#60a5fa"/>
        <circle cx="1002" cy="196" r="4" fill="#38bdf8"/>
      </g>

      <!-- Core Hub -->
      <circle cx="930" cy="155" r="24" fill="#0d1838" stroke="#38bdf8" stroke-width="2"/>
      <circle class="pulse" cx="930" cy="155" r="10" fill="#f5b014"/>

      <!-- Floating Domain Pills -->
      <g font-family="{FONT_MONO}" font-size="11" font-weight="600">
        <rect x="752" y="64" width="114" height="24" rx="12" fill="#0b1530" stroke="#38bdf8" stroke-opacity="0.55"/>
        <circle cx="766" cy="76" r="3.5" fill="#38bdf8"/>
        <text x="776" y="80" fill="#e0f2fe">AI &amp; RAG</text>

        <rect x="990" y="54" width="132" height="24" rx="12" fill="#0b1530" stroke="#60a5fa" stroke-opacity="0.55"/>
        <circle cx="1004" cy="66" r="3.5" fill="#60a5fa"/>
        <text x="1014" y="70" fill="#dbeafe">Full-Stack</text>

        <rect x="758" y="220" width="128" height="24" rx="12" fill="#0b1530" stroke="#f5b014" stroke-opacity="0.6"/>
        <circle cx="772" cy="232" r="3.5" fill="#f5b014"/>
        <text x="782" y="236" fill="#fef3c7">ML &amp; Research</text>

        <rect x="996" y="206" width="132" height="24" rx="12" fill="#0b1530" stroke="#2dd4bf" stroke-opacity="0.55"/>
        <circle cx="1010" cy="218" r="3.5" fill="#2dd4bf"/>
        <text x="1020" y="222" fill="#ccfbf1">C / Kotlin</text>
      </g>
    </g>

    <!-- Left Content -->
    <g>
      <rect x="56" y="48" width="234" height="28" rx="14" fill="#13244c" stroke="#38bdf8" stroke-opacity="0.38"/>
      <circle class="pulse" cx="73" cy="62" r="4" fill="#2dd4bf"/>
      <text x="86" y="66" font-family="{FONT_MONO}" font-size="11.5" fill="#cbd5e8">HANOI, VN  |  21.03N 105.85E</text>

      <text x="56" y="142" font-family="{FONT_SANS}" font-size="68" font-weight="800" fill="#ffffff" letter-spacing="-2.5">thichankem</text>

      <text x="56" y="184" font-family="{FONT_SANS}" font-size="20" font-weight="500" fill="#cbd5e8">
        Xây hệ thống từ trợ lý Agentic RAG đến trình biên dịch C
      </text>

      <rect x="56" y="208" width="380" height="3" rx="1.5" fill="url(#accentBar)"/>

      <!-- Compact live chips -->
      <g font-family="{FONT_MONO}" font-size="12.5" font-weight="600">
        <rect x="56" y="232" width="182" height="32" rx="8" fill="#0f1d40" stroke="#2c457d"/>
        <text x="72" y="253" fill="#38bdf8">{fmt_int(s['total_contributions'])}</text>
        <text x="122" y="253" fill="#94a3b8" font-weight="400">contribs / yr</text>

        <rect x="250" y="232" width="142" height="32" rx="8" fill="#0f1d40" stroke="#2c457d"/>
        <text x="266" y="253" fill="#f5b014">{s['public_repos']}</text>
        <text x="292" y="253" fill="#94a3b8" font-weight="400">public repos</text>

        <rect x="404" y="232" width="108" height="32" rx="8" fill="#0f1d40" stroke="#2c457d"/>
        <text x="420" y="253" fill="#2dd4bf">{s['total_stars']}</text>
        <text x="446" y="253" fill="#94a3b8" font-weight="400">stars</text>
      </g>
    </g>

    <!-- Crisp bottom hairline -->
    <rect x="0" y="307" width="1200" height="3" fill="url(#accentBar)" opacity="0.65"/>
  </g>
  <rect x="0.5" y="0.5" width="1199" height="309" rx="18" fill="none" stroke="#27407a" stroke-width="1"/>
</svg>
"""


def render_stats_dashboard(s: dict) -> str:
    cards = [
        ("ĐÓNG GÓP NĂM QUA", fmt_int(s["total_contributions"]), f"{s['active_days']} / {s['total_days']} ngày hoạt động", "#38bdf8", "100%"),
        ("COMMITS ĐÃ ĐẨY", fmt_int(s["commits"]), f"{s['prs']} PRs  •  {s['repos_created']} repo mới", "#60a5fa", "74%"),
        ("CHUỖI DÀI NHẤT", f"{s['longest_streak']}d", f"Chuỗi hiện tại: {s['current_streak']} ngày", "#2dd4bf", f"{min(100, round(s['longest_streak']*2.8))}%"),
        ("NGÀY ĐỈNH ĐIỂM", fmt_int(s["peak_count"]), fmt_short_date(s["peak_date"]), "#f5b014", "86%"),
    ]
    parts = []
    for i, (label, val, sub, color, bar_pct) in enumerate(cards):
        x = 24 + i * 291
        bar_w = int(226 * (int(bar_pct[:-1]) / 100))
        parts.append(f"""
    <g transform="translate({x}, 24)">
      <rect width="279" height="140" rx="14" fill="#101b38" stroke="#233765" stroke-width="1"/>
      <rect x="0" y="0" width="279" height="3" rx="1.5" fill="{color}" opacity="0.85"/>
      <text x="22" y="34" font-family="{FONT_MONO}" font-size="11" font-weight="600" fill="#94a3b8" letter-spacing="0.8">{html.escape(label)}</text>
      <text x="22" y="84" font-family="{FONT_SANS}" font-size="44" font-weight="800" fill="#ffffff" letter-spacing="-1.2">{html.escape(val)}</text>
      <rect x="22" y="99" width="226" height="5" rx="2.5" fill="#1d2e57"/>
      <rect x="22" y="99" width="{bar_w}" height="5" rx="2.5" fill="{color}"/>
      <text x="22" y="124" font-family="{FONT_SANS}" font-size="12.5" fill="#cbd5e8">{html.escape(sub)}</text>
    </g>""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="188" viewBox="0 0 1200 188" role="img" aria-label="GitHub Stats Dashboard">
  <rect x="0.5" y="0.5" width="1199" height="187" rx="16" fill="#0b132b" stroke="#233765" stroke-width="1"/>
  {''.join(parts)}
</svg>
"""


def render_momentum_chart(s: dict) -> str:
    series = s["month_series"]
    max_val = max((v for _, v in series), default=1) or 1
    peak_idx = max(range(len(series)), key=lambda i: series[i][1])

    # Horizontal padding so peak callout pill has generous room above peak dot
    left, top, chart_w, chart_h = 62, 92, 1080, 120
    bottom = top + chart_h
    step = chart_w / max(len(series) - 1, 1)

    pts = []
    for i, (ym, val) in enumerate(series):
        px = left + i * step
        py = bottom - (val / max_val) * chart_h
        pts.append((px, py, ym, val))

    line_d = " ".join(f"{'M' if i == 0 else 'L'} {x:.1f} {y:.1f}" for i, (x, y, _, _) in enumerate(pts))
    area_d = f"{line_d} L {pts[-1][0]:.1f} {bottom} L {pts[0][0]:.1f} {bottom} Z"

    # Horizontal gridlines
    grid = []
    for frac in (0, 0.5, 1.0):
        gy = bottom - frac * chart_h
        gv = round(max_val * frac)
        grid.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{left+chart_w}" y2="{gy:.1f}" stroke="#233765" stroke-dasharray="4 5" stroke-width="1"/>')
        grid.append(f'<text x="{left-12}" y="{gy+4:.1f}" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="#8296ba">{gv}</text>')

    dots = []
    # Also verify peak label doesn't collide with title text at left
    for i, (x, y, ym, val) in enumerate(pts):
        m_num = int(ym.split("-")[1])
        m_lbl = MONTH_LABELS[m_num - 1]
        is_peak = i == peak_idx
        fill = "#f5b014" if is_peak else "#38bdf8"
        r = 6.5 if is_peak else 4
        if is_peak:
            dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="14" fill="#f5b014" opacity="0.22"/>')
            # Peak callout pill positioned cleanly below top title band
            pill_x = max(left, min(left + chart_w - 124, x - 62))
            pill_y = max(42, y - 36)
            dots.append(f'<rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="124" height="23" rx="11.5" fill="#f5b014"/>')
            dots.append(f'<text x="{pill_x+62:.1f}" y="{pill_y+15.5:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" fill="#0b132b">Peak: {val} ({m_lbl})</text>')
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="#0b132b" stroke-width="2"/>')
        dots.append(f'<text x="{x:.1f}" y="{bottom+22}" text-anchor="middle" font-family="{FONT_MONO}" font-size="11.5" fill="{"#f8fafc" if is_peak else "#94a3b8"}" font-weight="{"700" if is_peak else "400"}">{m_lbl}</text>')
        if val > 0 and not is_peak:
            val_y = max(54, y - 14)
            dots.append(f'<text x="{x:.1f}" y="{val_y:.1f}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.5" fill="#cbd5e8">{val}</text>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="252" viewBox="0 0 1200 252" role="img" aria-label="Monthly Contribution Trajectory">
  <defs>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="#2563eb" stop-opacity="0.02"/>
    </linearGradient>
    <linearGradient id="strokeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#3b82f6"/>
      <stop offset="65%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#f5b014"/>
    </linearGradient>
  </defs>
  <rect x="0.5" y="0.5" width="1199" height="251" rx="16" fill="#0b132b" stroke="#233765" stroke-width="1"/>
  <text x="32" y="34" font-family="{FONT_SANS}" font-size="17" font-weight="700" fill="#ffffff">Nhịp đóng góp 12 tháng gần nhất</text>
  <text x="1168" y="34" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="#94a3b8">Updated {html.escape(s['last_date'])}</text>
  {''.join(grid)}
  <path d="{area_d}" fill="url(#areaGrad)"/>
  <path d="{line_d}" fill="none" stroke="url(#strokeGrad)" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>
  {''.join(dots)}
</svg>
"""


def render_languages_card(s: dict) -> str:
    # Left column: Stacked proportional bar (real code share excl. .ipynb)
    bar_x, bar_y, bar_w = 32, 80, 520
    segments = []
    cx = bar_x
    total_pct = sum(item["pct"] for item in s["top_bytes"]) or 100
    for i, item in enumerate(s["top_bytes"]):
        w = max(4, (item["pct"] / total_pct) * bar_w)
        if i == len(s["top_bytes"]) - 1:
            w = max(4, bar_x + bar_w - cx)
        segments.append(f'<rect x="{cx:.1f}" y="{bar_y}" width="{w:.1f}" height="18" fill="{item["color"]}"/>')
        cx += w

    legend = []
    for i, item in enumerate(s["top_bytes"]):
        col = i % 2
        row = i // 2
        lx = 32 + col * 265
        ly = 128 + row * 26
        legend.append(f'<rect x="{lx}" y="{ly-10}" width="11" height="11" rx="3" fill="{item["color"]}"/>')
        legend.append(f'<text x="{lx+20}" y="{ly}" font-family="{FONT_SANS}" font-size="13.5" font-weight="600" fill="#e2e8f0">{html.escape(item["name"])}</text>')
        legend.append(f'<text x="{lx+236}" y="{ly}" text-anchor="end" font-family="{FONT_MONO}" font-size="12.5" fill="#94a3b8">{item["pct"]:.1f}%</text>')

    # Right column: Repo count bars (all 26 public repos)
    max_rc = max((item["count"] for item in s["top_repos"]), default=1) or 1
    repo_bars = []
    for i, item in enumerate(s["top_repos"][:6]):
        ry = 84 + i * 24
        bw = max(12, int((item["count"] / max_rc) * 260))
        repo_bars.append(f'<text x="640" y="{ry+4}" font-family="{FONT_SANS}" font-size="12.5" font-weight="600" fill="#e2e8f0">{html.escape(item["name"])}</text>')
        repo_bars.append(f'<rect x="802" y="{ry-7}" width="260" height="11" rx="5.5" fill="#1a294d"/>')
        repo_bars.append(f'<rect x="802" y="{ry-7}" width="{bw}" height="11" rx="5.5" fill="{item["color"]}"/>')
        unit = "repo" if item["count"] == 1 else "repos"
        repo_bars.append(f'<text x="1164" y="{ry+4}" text-anchor="end" font-family="{FONT_MONO}" font-size="12" fill="#94a3b8">{item["count"]} {unit}</text>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="238" viewBox="0 0 1200 238" role="img" aria-label="Language Breakdown">
  <defs>
    <clipPath id="stackClip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="18" rx="9"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="1199" height="237" rx="16" fill="#0b132b" stroke="#233765" stroke-width="1"/>
  <!-- Left -->
  <text x="32" y="38" font-family="{FONT_SANS}" font-size="17" font-weight="700" fill="#ffffff">Tỷ trọng mã nguồn thực viết</text>
  <text x="32" y="59" font-family="{FONT_SANS}" font-size="12" fill="#94a3b8">Đã loại ảnh base64 nhúng trong file .ipynb</text>
  <g clip-path="url(#stackClip)">{''.join(segments)}</g>
  {''.join(legend)}

  <!-- Divider -->
  <line x1="598" y1="26" x2="598" y2="212" stroke="#233765" stroke-width="1"/>

  <!-- Right -->
  <text x="640" y="38" font-family="{FONT_SANS}" font-size="17" font-weight="700" fill="#ffffff">Phân bố theo ngôn ngữ chính ({s['public_repos']} repo)</text>
  <text x="640" y="59" font-family="{FONT_SANS}" font-size="12" fill="#94a3b8">Bao gồm repo ML/DL notebook &amp; hệ thống học thuật</text>
  {''.join(repo_bars)}
</svg>
"""


def render_pillars() -> str:
    pillars = [
        ("AGENTIC RAG & DOC AI", "#38bdf8", "AI-Banking-Assistant", "Doc2csv  •  SynthaData", "pdf-table-flattener", "indexing-document"),
        ("FULL-STACK & DESKTOP", "#60a5fa", "ticketflow (Vercel Live)", "UI-Navigation-Map", "DriveSync (Electron)", "Patient-hub  •  SpreadProfit"),
        ("ML, NLP & RESEARCH", "#f5b014", "recsAmazon (Vercel Live)", "IT3190 TrashNet", "GR1-NLPwithDL  •  GR1-ML-DL", "SIM-1-MIMO-GWO (MATLAB)"),
        ("SYSTEMS & CS CORE", "#2dd4bf", "IT3323 Compilers (C)", "IT4062 Networks (C)", "IT4785 Android (Kotlin)", "IT3103 OOP (Java)"),
    ]
    boxes = []
    for i, (title, color, l1, l2, l3, l4) in enumerate(pillars):
        x = 24 + i * 291
        boxes.append(f"""
    <g transform="translate({x}, 20)">
      <rect width="279" height="176" rx="14" fill="#101b38" stroke="#233765" stroke-width="1"/>
      <rect x="20" y="20" width="38" height="4" rx="2" fill="{color}"/>
      <text x="20" y="48" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" fill="{color}" letter-spacing="0.5">{html.escape(title)}</text>
      <g font-family="{FONT_SANS}" font-size="13.5" fill="#e2e8f0">
        <text x="20" y="80">{html.escape(l1)}</text>
        <text x="20" y="106" fill="#cbd5e8">{html.escape(l2)}</text>
        <text x="20" y="132" fill="#cbd5e8">{html.escape(l3)}</text>
        <text x="20" y="158" fill="#94a3b8">{html.escape(l4)}</text>
      </g>
    </g>""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="216" viewBox="0 0 1200 216" role="img" aria-label="Four Engineering Pillars">
  <rect x="0.5" y="0.5" width="1199" height="215" rx="16" fill="#0b132b" stroke="#233765" stroke-width="1"/>
  {''.join(boxes)}
</svg>
"""


def render_footer_wave() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="90" viewBox="0 0 1200 90" role="img" aria-label="Footer wave">
  <defs>
    <linearGradient id="fw" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#0b132b"/>
      <stop offset="50%" stop-color="#1d4ed8"/>
      <stop offset="100%" stop-color="#0b132b"/>
    </linearGradient>
    <linearGradient id="fw2" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.1"/>
      <stop offset="50%" stop-color="#38bdf8" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#f5b014" stop-opacity="0.35"/>
    </linearGradient>
  </defs>
  <rect width="1200" height="90" rx="14" fill="#0b132b" stroke="#233765" stroke-width="1"/>
  <path d="M 0 58 C 180 18, 360 88, 600 44 C 840 0, 1020 74, 1200 32 L 1200 90 L 0 90 Z" fill="url(#fw)" opacity="0.55"/>
  <path d="M 0 60 C 200 24, 380 84, 600 46 C 820 8, 1000 70, 1200 36" fill="none" stroke="url(#fw2)" stroke-width="2.2"/>
  <text x="600" y="64" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" fill="#cbd5e8">
    @thichankem  |  Hanoi, Vietnam  |  Open to AI, RAG &amp; Full-Stack collaboration
  </text>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-snapshot", type=Path, help="Read GraphQL JSON from local file instead of API")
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

    outputs = {
        "hero-banner.svg": render_hero_banner(stats),
        "stats-dashboard.svg": render_stats_dashboard(stats),
        "momentum-chart.svg": render_momentum_chart(stats),
        "languages-card.svg": render_languages_card(stats),
        "architecture-pillars.svg": render_pillars(),
        "footer-wave.svg": render_footer_wave(),
    }

    for name, content in outputs.items():
        (ASSETS_DIR / name).write_text(content, encoding="utf-8")
        print(f"Wrote {ASSETS_DIR / name} ({len(content)} bytes)")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
