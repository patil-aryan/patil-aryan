import base64
import json
import os
import sys
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

USER = os.environ.get("GH_USER", "patil-aryan")
TOKEN = os.environ["GITHUB_TOKEN"]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
FONTS = Path(__file__).parent / "fonts"
HIDDEN_LANGS = {"Jupyter Notebook", "HTML", "CSS", "SCSS", "Dockerfile", "Makefile", "Procfile", "Shell"}
GH_MARK = (
    "M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 "
    "0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13"
    "-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66"
    ".07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15"
    "-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 "
    "2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 "
    "2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 "
    "2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"
)


def gql(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "User-Agent": "profile-stats"},
    )
    body = json.load(urllib.request.urlopen(req))
    if body.get("errors"):
        raise SystemExit(body["errors"])
    return body["data"]["user"]


overview = gql(
    """query($login: String!) { user(login: $login) {
      contributionsCollection {
        contributionYears
        contributionCalendar { totalContributions weeks { contributionDays { date contributionCount weekday } } }
      }
      repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
        nodes { languages(first: 10, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } } }
      }
    } }""",
    login=USER,
)

days = {}
for year in overview["contributionsCollection"]["contributionYears"]:
    cal = gql(
        """query($login: String!, $from: DateTime!, $to: DateTime!) { user(login: $login) {
          contributionsCollection(from: $from, to: $to) { contributionCalendar { weeks { contributionDays { date contributionCount } } } }
        } }""",
        login=USER,
        **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
    )
    for week in cal["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for d in week["contributionDays"]:
            days[d["date"]] = d["contributionCount"]

today = datetime.now(timezone.utc).date()
series = sorted((date.fromisoformat(k), v) for k, v in days.items() if date.fromisoformat(k) <= today)
total = sum(v for _, v in series)
first_day = next((d for d, v in series if v), today)

longest, longest_range, run, run_start = 0, None, 0, None
for d, v in series:
    if v:
        run_start = run_start if run else d
        run += 1
        if run > longest:
            longest, longest_range = run, (run_start, d)
    else:
        run = 0

tail = series[:-1] if series and series[-1][1] == 0 else series
current, current_range = 0, None
for d, v in reversed(tail):
    if not v:
        break
    current += 1
    current_range = (d, current_range[1] if current_range else d)

calendar = overview["contributionsCollection"]["contributionCalendar"]
weeks = calendar["weeks"]
year_days = [d for w in weeks for d in w["contributionDays"]]
active_days = sum(1 for d in year_days if d["contributionCount"])
active_pct = round(active_days / max(len(year_days), 1) * 100)

monthly = defaultdict(int)
for d in year_days:
    monthly[d["date"][:7]] += d["contributionCount"]
spark_vals = [v for _, v in sorted(monthly.items())[-12:]]

# Mon..Sun order (GitHub weekday: 0=Sun, 1=Mon .. 6=Sat)
by_wd_raw = [0] * 7
for d in year_days:
    by_wd_raw[d["weekday"]] += d["contributionCount"]
wd_order = [(1, "M", "Mon"), (2, "T", "Tue"), (3, "W", "Wed"), (4, "T", "Thu"), (5, "F", "Fri"), (6, "S", "Sat"), (0, "S", "Sun")]
wd_series = [(short, full, by_wd_raw[idx]) for idx, short, full in wd_order]
wd_max = max((v for _, _, v in wd_series), default=1) or 1
wd_avg = sum(v for _, _, v in wd_series) / 7
peak_idx = max(range(7), key=lambda i: wd_series[i][2])

lang_sizes = {}
for repo in overview["repositories"]["nodes"]:
    for edge in repo["languages"]["edges"]:
        name = edge["node"]["name"]
        if name not in HIDDEN_LANGS:
            lang_sizes[name] = lang_sizes.get(name, 0) + edge["size"]
all_langs = sum(lang_sizes.values()) or 1
top_langs = [kv for kv in sorted(lang_sizes.items(), key=lambda kv: -kv[1]) if kv[1] / all_langs >= 0.01][:5]
lang_total = sum(s for _, s in top_langs) or 1


def fmt_range(r):
    if not r:
        return "—"
    a, b = r
    if a == b:
        return a.strftime("%b %-d" if a.year == today.year else "%b %-d, %Y")
    if a.year == b.year:
        end = b.strftime("%b %-d" if b.year == today.year else "%b %-d, %Y")
        return f"{a.strftime('%b %-d')} – {end}"
    return f"{a.strftime('%b %-d, %Y')} – {b.strftime('%b %-d, %Y')}"


def monotone_curve(values, x0, y0, w, h):
    """Fritsch-Carlson monotone cubic spline so the sparkline never overshoots."""
    n = len(values)
    if n < 2:
        return "", "", (x0, y0 + h)
    vmax = max(values) or 1
    xs = [x0 + i * w / (n - 1) for i in range(n)]
    ys = [y0 + h - (v / vmax) * (h - 8) - 4 for v in values]

    dx = [xs[i + 1] - xs[i] for i in range(n - 1)]
    sec = [(ys[i + 1] - ys[i]) / dx[i] for i in range(n - 1)]
    m = [sec[0]] + [
        0.0 if sec[i - 1] * sec[i] <= 0 else (sec[i - 1] + sec[i]) / 2
        for i in range(1, n - 1)
    ] + [sec[-1]]
    for i in range(n - 1):
        if sec[i] == 0:
            m[i] = m[i + 1] = 0.0
        else:
            a, b = m[i] / sec[i], m[i + 1] / sec[i]
            s = a * a + b * b
            if s > 9:
                t = 3 / (s ** 0.5)
                m[i], m[i + 1] = t * a * sec[i], t * b * sec[i]

    segs = [f"M {xs[0]:.1f} {ys[0]:.1f}"]
    for i in range(n - 1):
        step = dx[i] / 3
        segs.append(
            f"C {xs[i] + step:.1f} {ys[i] + m[i] * step:.1f} "
            f"{xs[i + 1] - step:.1f} {ys[i + 1] - m[i + 1] * step:.1f} "
            f"{xs[i + 1]:.1f} {ys[i + 1]:.1f}"
        )
    line = " ".join(segs)
    area = f"{line} L {xs[-1]:.1f} {y0 + h:.1f} L {xs[0]:.1f} {y0 + h:.1f} Z"
    return line, area, (xs[-1], ys[-1])


THEMES = {
    "light": dict(
        card_top="#F5F5F7", card_bot="#F5F5F7",
        stroke_top="#E2E2E7", stroke_bot="#E6E6EB", stroke_op_top=0.95, stroke_op_bot=0.95,
        primary="#1D1D1F", secondary="#6E6E73", tertiary="#86868B",
        accent="#007AFF", accent_top="#2997FF",
        green="#34C759", green_end="#28B44C", track="#E5E5EA",
        bar_top="#D6D6DC", bar_bot="#C9C9D0", bar_zero="#E5E5EA", avg_line="#C7C7CC",
        heat=["#E8E8ED", "#B8EFC6", "#6DDD8B", "#34C759", "#1E8E3E"],
        langs=["#007AFF", "#34C759", "#FF9500", "#30B0C7", "#8E8E93"],
    ),
    "dark": dict(
        card_top="#1D1D20", card_bot="#161618",
        stroke_top="#FFFFFF", stroke_bot="#FFFFFF", stroke_op_top=0.15, stroke_op_bot=0.05,
        primary="#F5F5F7", secondary="#98989D", tertiary="#636366",
        accent="#0A84FF", accent_top="#409CFF",
        green="#30D158", green_end="#63E884", track="#2B2B30",
        bar_top="#44444A", bar_bot="#323237", bar_zero="#252528", avg_line="#48484A",
        heat=["#26262A", "#153F25", "#1F6E3C", "#2AB853", "#5CE682"],
        langs=["#0A84FF", "#30D158", "#FF9F0A", "#64D2FF", "#8E8E93"],
    ),
}

W, GAP, R = 900, 14, 22
SPLIT = 516
EASE = "cubic-bezier(.22,1,.36,1)"

nonzero = sorted(d["contributionCount"] for d in year_days if d["contributionCount"])
quart = [nonzero[int(len(nonzero) * q)] for q in (0.25, 0.5, 0.75)] if nonzero else [1, 2, 3]


def font_face(file, weight):
    data = base64.b64encode((FONTS / file).read_bytes()).decode()
    return f"@font-face{{font-family:'Geist';font-weight:{weight};src:url(data:font/woff2;base64,{data}) format('woff2')}}"


FONT_CSS = font_face("Geist-Regular.woff2", 400) + font_face("Geist-Medium.woff2", 500)


def card_rect(x, y, w, h):
    return (
        f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{w - 1}" height="{h - 1}" rx="{R}" '
        f'fill="url(#cardBg)" stroke="url(#cardStroke)"/>'
    )


def render(c):
    out = []
    add = out.append

    # Row 1: Identity (516) + Total Contributions & Activity Ring (370)
    r1_h = 148
    tot_x, tot_w = SPLIT + GAP, W - SPLIT - GAP

    add(
        f'<g class="in" style="animation-delay:.03s">{card_rect(0, 0, SPLIT, r1_h)}'
        f'<g transform="translate(28,27) scale(0.84)"><path d="{GH_MARK}" fill="{c["tertiary"]}"/></g>'
        f'<text x="47" y="38.5" class="text meta-reg" fill="{c["tertiary"]}">@{USER}</text>'
        f'<text x="26.5" y="91" class="display name" fill="{c["primary"]}">Aryan Patil</text>'
        f'<text x="28" y="121" class="text role" fill="{c["secondary"]}">Software Engineer</text></g>'
    )

    ring_cx, ring_cy, ring_r = tot_x + tot_w - 66, 76, 37
    add(
        f'<g class="in" style="animation-delay:.08s">{card_rect(tot_x, 0, tot_w, r1_h)}'
        f'<text x="{tot_x + 28}" y="38.5" class="text meta" fill="{c["secondary"]}">Total Contributions</text>'
        f'<text x="{tot_x + 27}" y="91" class="display hero-num" fill="{c["primary"]}">{total:,}</text>'
        f'<text x="{tot_x + 28}" y="121" class="text caption" fill="{c["tertiary"]}">Since {first_day.strftime("%b %Y")}</text>'
        f'<circle cx="{ring_cx}" cy="{ring_cy}" r="{ring_r}" fill="none" stroke="{c["track"]}" stroke-width="6.5"/>'
        f'<circle cx="{ring_cx}" cy="{ring_cy}" r="{ring_r}" fill="none" stroke="url(#ringGrad)" stroke-width="6.5" '
        f'stroke-linecap="round" pathLength="100" stroke-dasharray="100" stroke-dashoffset="100" '
        f'transform="rotate(-90 {ring_cx} {ring_cy})" class="ring" style="--ring-to:{100 - active_pct}"/>'
        f'<text x="{ring_cx}" y="{ring_cy + 1}" text-anchor="middle" class="display ring-val" fill="{c["primary"]}">{active_pct}%</text>'
        f'<text x="{ring_cx}" y="{ring_cy + 15}" text-anchor="middle" class="text ring-sub" fill="{c["tertiary"]}">active</text></g>'
    )

    # Row 2: Past 12 Months + 12-Month Trend | Current Streak | Longest Streak
    r2_y, r2_h = r1_h + GAP, 126
    yr_w = 408
    st1_x, st_w = yr_w + GAP, (W - yr_w - GAP * 2) / 2
    st2_x = st1_x + st_w + GAP

    sp_x, sp_y, sp_w, sp_h = 198, r2_y + 28, 182, 56
    sp_line, sp_area, sp_end = monotone_curve(spark_vals, sp_x, sp_y, sp_w, sp_h)
    add(
        f'<g class="in" style="animation-delay:.13s">{card_rect(0, r2_y, yr_w, r2_h)}'
        f'<text x="28" y="{r2_y + 34}" class="text meta" fill="{c["secondary"]}">Past 12 Months</text>'
        f'<text x="27" y="{r2_y + 78}" class="display num" fill="{c["primary"]}">{calendar["totalContributions"]:,}</text>'
        f'<text x="28" y="{r2_y + 102}" class="text caption" fill="{c["tertiary"]}">{active_days:,} active days</text>'
        f'<path d="{sp_area}" fill="url(#sparkFill)" class="area-in"/>'
        f'<path d="{sp_line}" fill="none" stroke="{c["accent"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
        f'pathLength="100" stroke-dasharray="100" stroke-dashoffset="100" class="draw"/>'
        f'<circle cx="{sp_end[0]:.1f}" cy="{sp_end[1]:.1f}" r="6.5" fill="{c["accent"]}" fill-opacity=".18" class="dot-halo" '
        f'style="transform-origin:{sp_end[0]:.1f}px {sp_end[1]:.1f}px"/>'
        f'<circle cx="{sp_end[0]:.1f}" cy="{sp_end[1]:.1f}" r="3.2" fill="{c["accent"]}" class="dot-in" '
        f'style="transform-origin:{sp_end[0]:.1f}px {sp_end[1]:.1f}px"/>'
        f'<text x="{sp_x + sp_w}" y="{r2_y + 102}" text-anchor="end" class="text tiny" fill="{c["tertiary"]}">12-month trend</text></g>'
    )

    sx, sy = st1_x + st_w - 28, r2_y + 30
    streak_dot = (
        f'<circle cx="{sx:.1f}" cy="{sy}" r="3.5" fill="{c["green"]}" class="ping" style="transform-origin:{sx:.1f}px {sy}px"/>'
        f'<circle cx="{sx:.1f}" cy="{sy}" r="3.5" fill="{c["green"]}"/>'
        if current
        else ""
    )
    add(
        f'<g class="in" style="animation-delay:.18s">{card_rect(st1_x, r2_y, st_w, r2_h)}'
        f'<text x="{st1_x + 28:.1f}" y="{r2_y + 34}" class="text meta" fill="{c["secondary"]}">Current Streak</text>{streak_dot}'
        f'<text x="{st1_x + 27:.1f}" y="{r2_y + 78}" class="display num" fill="{c["primary"]}">{current}'
        f'<tspan class="unit" fill="{c["secondary"]}" dx="5">{"day" if current == 1 else "days"}</tspan></text>'
        f'<text x="{st1_x + 28:.1f}" y="{r2_y + 102}" class="text caption" fill="{c["tertiary"]}">{fmt_range(current_range)}</text></g>'
    )

    add(
        f'<g class="in" style="animation-delay:.23s">{card_rect(st2_x, r2_y, st_w, r2_h)}'
        f'<text x="{st2_x + 28:.1f}" y="{r2_y + 34}" class="text meta" fill="{c["secondary"]}">Longest Streak</text>'
        f'<text x="{st2_x + 27:.1f}" y="{r2_y + 78}" class="display num" fill="{c["primary"]}">{longest}'
        f'<tspan class="unit" fill="{c["secondary"]}" dx="5">days</tspan></text>'
        f'<text x="{st2_x + 28:.1f}" y="{r2_y + 102}" class="text caption" fill="{c["tertiary"]}">{fmt_range(longest_range)}</text></g>'
    )

    # Row 3: Activity Heatmap (900)
    r3_y, r3_h = r2_y + r2_h + GAP, 208
    pad_x = 28
    inner_w = W - pad_x * 2
    gap = 3.2
    cell = (inner_w - gap * (len(weeks) - 1)) / len(weeks)
    grid_y = r3_y + 74

    lx = W - pad_x - 5 * 13 - 30
    legend = [f'<text x="{lx - 7}" y="{r3_y + 34}" text-anchor="end" class="text tiny" fill="{c["tertiary"]}">Less</text>']
    for i in range(5):
        legend.append(f'<rect x="{lx + i * 13}" y="{r3_y + 25}" width="9.5" height="9.5" rx="2.5" fill="{c["heat"][i]}"/>')
    legend.append(f'<text x="{lx + 5 * 13 + 3}" y="{r3_y + 34}" class="text tiny" fill="{c["tertiary"]}">More</text>')

    last_month, last_label_x, months, cells = None, -99, [], []
    for wi, week in enumerate(weeks):
        x = pad_x + wi * (cell + gap)
        month = date.fromisoformat(week["contributionDays"][0]["date"]).month
        if month != last_month:
            if x - last_label_x > 42 and wi < len(weeks) - 2:
                months.append(f'<text x="{x:.1f}" y="{grid_y - 10}" class="text tiny" fill="{c["tertiary"]}">{date(2000, month, 1).strftime("%b")}</text>')
                last_label_x = x
            last_month = month
        offset = 7 - len(week["contributionDays"]) if wi == 0 else 0
        for di, d in enumerate(week["contributionDays"]):
            n = d["contributionCount"]
            lv = 0 if n == 0 else 1 + sum(n > q for q in quart)
            y = grid_y + (di + offset) * (cell + gap)
            delay = 0.28 + wi * 0.009 + (di + offset) * 0.015
            if lv == 4:
                shimmer_delay = delay + 1.2 + ((wi * 5 + di * 3) % 19) * 0.28
                cls, style = "cell peak", f"animation-delay:{delay:.3f}s,{shimmer_delay:.2f}s"
            else:
                cls, style = "cell", f"animation-delay:{delay:.3f}s"
            cells.append(
                f'<rect x="{x:.2f}" y="{y:.2f}" width="{cell:.2f}" height="{cell:.2f}" rx="3" '
                f'fill="{c["heat"][lv]}" class="{cls}" style="{style}"/>'
            )

    add(
        f'<g class="in" style="animation-delay:.27s">{card_rect(0, r3_y, W, r3_h)}'
        f'<text x="{pad_x}" y="{r3_y + 34}" class="text meta" fill="{c["primary"]}">Activity</text>'
        f'{"".join(legend)}{"".join(months)}{"".join(cells)}</g>'
    )

    # Row 4: Top Languages (516, aligned with Row 1 split) + Weekly Rhythm (370)
    r4_y, r4_h = r3_y + r3_h + GAP, 152
    wd_x, wd_w = SPLIT + GAP, W - SPLIT - GAP

    bar_x, bar_y, bar_w, bar_h = 28, r4_y + 58, SPLIT - 56, 10
    bx, segs = bar_x, []
    seg_gap = 2.5
    for i, (name, size) in enumerate(top_langs):
        seg_w = bar_w * size / lang_total
        draw_w = max(seg_w - (seg_gap if i < len(top_langs) - 1 else 0), 2)
        segs.append(f'<rect x="{bx:.2f}" y="{bar_y}" width="{draw_w:.2f}" height="{bar_h}" rx="2" fill="{c["langs"][i]}"/>')
        bx += seg_w

    col_w = bar_w / max(len(top_langs), 1)
    lang_items = []
    for i, (name, size) in enumerate(top_langs):
        lx_i = bar_x + i * col_w
        pct = size / lang_total * 100
        lang_items.append(
            f'<g class="in" style="animation-delay:{0.62 + i * 0.07:.2f}s">'
            f'<circle cx="{lx_i + 4:.1f}" cy="{r4_y + 98.5}" r="3.8" fill="{c["langs"][i]}"/>'
            f'<text x="{lx_i + 15:.1f}" y="{r4_y + 103}" class="text lang-name" fill="{c["primary"]}">{name}</text>'
            f'<text x="{lx_i + 15:.1f}" y="{r4_y + 127}" class="display lang-pct" fill="{c["secondary"]}">{pct:.1f}%</text></g>'
        )

    add(
        f'<g class="in" style="animation-delay:.34s">{card_rect(0, r4_y, SPLIT, r4_h)}'
        f'<text x="{bar_x}" y="{r4_y + 34}" class="text meta" fill="{c["primary"]}">Top Languages</text>'
        f'<text x="{SPLIT - 28}" y="{r4_y + 34}" text-anchor="end" class="text tiny" fill="{c["tertiary"]}">Public repos</text>'
        f'<clipPath id="storageBar"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/></clipPath>'
        f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" fill="{c["track"]}"/>'
        f'<g clip-path="url(#storageBar)"><g class="grow-x" style="transform-origin:{bar_x}px {bar_y + bar_h / 2}px">{"".join(segs)}</g></g>'
        f'{"".join(lang_items)}</g>'
    )

    chart_x, chart_w = wd_x + 28, wd_w - 56
    base_y, max_h = r4_y + 114, 56
    avg_y = base_y - (wd_avg / wd_max) * max_h
    bar_bw = 28
    step = (chart_w - bar_bw * 7) / 6
    wd_bars = [
        f'<line x1="{chart_x}" y1="{avg_y:.1f}" x2="{chart_x + chart_w}" y2="{avg_y:.1f}" '
        f'stroke="{c["avg_line"]}" stroke-dasharray="2.5 3.5" stroke-opacity="0.7"/>',
        f'<text x="{chart_x + chart_w}" y="{avg_y - 4:.1f}" text-anchor="end" class="text micro" fill="{c["tertiary"]}">avg</text>',
    ]
    for i, (short, full, val) in enumerate(wd_series):
        x = chart_x + i * (bar_bw + step)
        bh = max((val / wd_max) * max_h, 6) if val > 0 else 2.5
        brx = 6.5 if val > 0 else 1.25
        by = base_y - bh
        fill = "url(#peakBar)" if i == peak_idx else ("url(#neutralBar)" if val > 0 else c["bar_zero"])
        label_fill = c["primary"] if i == peak_idx else c["tertiary"]
        label_cls = "text tiny-med" if i == peak_idx else "text tiny"
        wd_bars.append(
            f'<rect x="{x:.1f}" y="{by:.1f}" width="{bar_bw}" height="{bh:.1f}" rx="{brx}" fill="{fill}" '
            f'class="rise-bar" style="transform-origin:{x + bar_bw / 2:.1f}px {base_y}px;animation-delay:{0.5 + i * 0.05:.3f}s"/>'
            f'<text x="{x + bar_bw / 2:.1f}" y="{r4_y + 131}" text-anchor="middle" class="{label_cls}" fill="{label_fill}">{short}</text>'
        )

    peak_day = wd_series[peak_idx][1]
    add(
        f'<g class="in" style="animation-delay:.39s">{card_rect(wd_x, r4_y, wd_w, r4_h)}'
        f'<text x="{chart_x}" y="{r4_y + 34}" class="text meta" fill="{c["primary"]}">Weekly Rhythm</text>'
        f'<text x="{wd_x + wd_w - 28}" y="{r4_y + 34}" text-anchor="end" class="text tiny-med" fill="{c["accent"]}">Peak · {peak_day}</text>'
        f'{"".join(wd_bars)}</g>'
    )

    H = r4_y + r4_h
    display = "'SF Pro Display',-apple-system,BlinkMacSystemFont,'Geist','Helvetica Neue',Arial,sans-serif"
    textf = "'SF Pro Text',-apple-system,BlinkMacSystemFont,'Geist','Helvetica Neue',Arial,sans-serif"
    css = f"""{FONT_CSS}
.display{{font-family:{display}}}
.text{{font-family:{textf}}}
.name{{font-size:44px;font-weight:500;letter-spacing:-1.05px}}
.role{{font-size:17px;font-weight:400;letter-spacing:-.2px}}
.hero-num{{font-size:42px;font-weight:500;letter-spacing:-1.1px;font-variant-numeric:tabular-nums}}
.num{{font-size:34px;font-weight:500;letter-spacing:-.85px;font-variant-numeric:tabular-nums}}
.unit{{font-size:16px;font-weight:400;letter-spacing:-.2px}}
.meta{{font-size:13px;font-weight:500;letter-spacing:-.1px}}
.meta-reg{{font-size:13px;font-weight:400;letter-spacing:-.1px}}
.caption{{font-size:12.5px;font-weight:400;letter-spacing:-.05px}}
.tiny{{font-size:11px;font-weight:400}}
.tiny-med{{font-size:11px;font-weight:500}}
.micro{{font-size:9.5px;font-weight:400}}
.ring-val{{font-size:15.5px;font-weight:500;letter-spacing:-.3px;font-variant-numeric:tabular-nums}}
.ring-sub{{font-size:10px;font-weight:400}}
.lang-name{{font-size:13px;font-weight:500;letter-spacing:-.1px}}
.lang-pct{{font-size:19px;font-weight:400;letter-spacing:-.4px;font-variant-numeric:tabular-nums}}
.in{{opacity:0;animation:in .75s {EASE} forwards}}
.ring{{animation:ring 1.2s {EASE} .28s forwards}}
.draw{{animation:draw 1.25s {EASE} .35s forwards}}
.area-in{{opacity:0;animation:fade .8s ease-out .85s forwards}}
.dot-in{{opacity:0;transform:scale(.2);animation:pop .45s {EASE} 1.4s forwards}}
.dot-halo{{opacity:0;transform:scale(.4);animation:pop .5s {EASE} 1.4s forwards,halo 3.2s ease-in-out 2s infinite}}
.cell{{opacity:0;animation:fade .5s ease-out forwards}}
.peak{{animation:fade .5s ease-out forwards,shimmer 4.8s ease-in-out infinite}}
.grow-x{{transform:scaleX(0);animation:growX 1.05s {EASE} .52s forwards}}
.rise-bar{{transform:scaleY(0);animation:growY .85s {EASE} forwards}}
.ping{{animation:ping 2.8s cubic-bezier(0,0,.2,1) infinite}}
@keyframes in{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:none}}}}
@keyframes fade{{to{{opacity:1}}}}
@keyframes pop{{to{{opacity:1;transform:scale(1)}}}}
@keyframes ring{{to{{stroke-dashoffset:var(--ring-to)}}}}
@keyframes draw{{to{{stroke-dashoffset:0}}}}
@keyframes growX{{to{{transform:scaleX(1)}}}}
@keyframes growY{{to{{transform:scaleY(1)}}}}
@keyframes shimmer{{0%,100%{{opacity:1}}50%{{opacity:.72}}}}
@keyframes halo{{0%,100%{{transform:scale(1);opacity:1}}50%{{transform:scale(1.35);opacity:.45}}}}
@keyframes ping{{70%,100%{{transform:scale(2.6);opacity:0}}}}
@media (prefers-reduced-motion:reduce){{.in,.cell,.peak,.area-in,.dot-in,.dot-halo,.grow-x,.rise-bar{{animation:none;opacity:1;transform:none}}.ring{{animation:none;stroke-dashoffset:var(--ring-to)}}.draw{{animation:none;stroke-dashoffset:0}}.ping{{animation:none}}}}"""

    head = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Aryan Patil, Software Engineer. {total:,} GitHub contributions.">
<title>Aryan Patil, Software Engineer</title>
<style>{css}</style>
<defs>
<linearGradient id="cardBg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["card_top"]}"/><stop offset="1" stop-color="{c["card_bot"]}"/></linearGradient>
<linearGradient id="cardStroke" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["stroke_top"]}" stop-opacity="{c["stroke_op_top"]}"/><stop offset="1" stop-color="{c["stroke_bot"]}" stop-opacity="{c["stroke_op_bot"]}"/></linearGradient>
<linearGradient id="ringGrad" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c["green"]}"/><stop offset="1" stop-color="{c["green_end"]}"/></linearGradient>
<linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["accent"]}" stop-opacity=".18"/><stop offset="1" stop-color="{c["accent"]}" stop-opacity="0"/></linearGradient>
<linearGradient id="peakBar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["accent_top"]}"/><stop offset="1" stop-color="{c["accent"]}"/></linearGradient>
<linearGradient id="neutralBar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bar_top"]}"/><stop offset="1" stop-color="{c["bar_bot"]}"/></linearGradient>
</defs>
'''
    return head + "\n".join(out) + "\n</svg>\n"


OUT.mkdir(parents=True, exist_ok=True)
for theme, colors in THEMES.items():
    (OUT / f"profile-{theme}.svg").write_text(render(colors))
print(json.dumps({
    "total": total,
    "last_year": calendar["totalContributions"],
    "active_days": active_days,
    "active_pct": active_pct,
    "current": current,
    "longest": longest,
    "peak_day": wd_series[peak_idx][1],
    "langs": [(n, round(s / lang_total * 100, 1)) for n, s in top_langs],
}))
