"""
Zero-dependency (Python stdlib ONLY) Activity visualizer -> assets/habits-{light,dark}.svg.
Left:  24-Hour KST Commit Dial (with crisp legible dotted orbit ring)
Right: 4-Star Language Constellation where:
       - Each star wears its iconic vivid language colors (Python uses a sharp,
         narrow-transition blue->yellow gradient with zero muddy center)
       - Zero faint circular halo circles behind stars
       - Each traveling segment bar inherits the exact colors of its departing star
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import urllib.request
import zlib
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent

GRAPHQL_QUERY_PUBLIC = """
query($login: String!, $since: GitTimestamp!) {
  user(login: $login) {
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name }
          }
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 100, since: $since) {
                nodes {
                  committedDate
                  author { user { login } }
                }
              }
            }
          }
        }
      }
    }
  }
}
"""

GRAPHQL_QUERY_ALL = """
query($login: String!, $since: GitTimestamp!) {
  user(login: $login) {
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name }
          }
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 100, since: $since) {
                nodes {
                  committedDate
                  author { user { login } }
                }
              }
            }
          }
        }
      }
    }
  }
}
"""

# Per-language style:
# (light_g0, light_g1, dark_g0, dark_g1, light_text, dark_text, tight_split)
# tight_split=True concentrates the color transition into a narrow band (44%..56%)
# so dual-hue marks like Python stay vividly Blue & Yellow without muddy grey-green midtones.
LANG_BRAND_STYLE: Dict[str, Tuple[str, str, str, str, str, str, bool]] = {
    "python": ("#2b6fb8", "#f5c116", "#3884d2", "#ffd845", "#2563a6", "#ffd845", True),
    "typescript": ("#1d4ed8", "#3b82f6", "#2563eb", "#60a5fa", "#1d4ed8", "#60a5fa", False),
    "javascript": ("#e5a800", "#facc15", "#f59e0b", "#fde047", "#b88200", "#fde047", False),
    "lean": ("#3730a3", "#6366f1", "#4f46e5", "#a5b4fc", "#3730a3", "#a5b4fc", False),
    "lean 4": ("#3730a3", "#6366f1", "#4f46e5", "#a5b4fc", "#3730a3", "#a5b4fc", False),
    "rust": ("#c2410c", "#f97316", "#ea580c", "#fb923c", "#c2410c", "#fb923c", False),
    "c": ("#334155", "#64748b", "#475569", "#94a3b8", "#334155", "#cbd5e1", False),
    "c++": ("#0284c7", "#db2777", "#0ea5e9", "#f472b6", "#0369a1", "#f472b6", True),
    "html": ("#dc2626", "#f97316", "#e34f26", "#fb923c", "#c2410c", "#fb923c", False),
    "css": ("#1d4ed8", "#0ea5e9", "#264de4", "#38bdf8", "#1d4ed8", "#38bdf8", False),
    "go": ("#0284c7", "#14b8a6", "#00add8", "#5eead4", "#0284c7", "#5eead4", False),
    "shell": ("#15803d", "#22c55e", "#16a34a", "#4ade80", "#15803d", "#4ade80", False),
    "jupyter notebook": ("#ea580c", "#f59e0b", "#f37626", "#fbbf24", "#c2410c", "#fbbf24", False),
    "tex": ("#0f766e", "#2dd4bf", "#14b8a6", "#5eead4", "#0f766e", "#5eead4", False),
    "typst": ("#0284c7", "#38bdf8", "#0ea5e9", "#7dd3fc", "#0369a1", "#7dd3fc", False),
}

FALLBACK_STYLES: List[Tuple[str, str, str, str, str, str, bool]] = [
    ("#dc531a", "#f59e0b", "#dc531a", "#fbbf24", "#c94310", "#f0682d", False),
    ("#0f766e", "#14b8a6", "#0d9488", "#2dd4bf", "#0f766e", "#2dd4bf", False),
    ("#7e22ce", "#a855f7", "#9333ea", "#c084fc", "#7e22ce", "#c084fc", False),
    ("#be123c", "#f43f5e", "#e11d48", "#fb7185", "#be123c", "#fb7185", False),
]


def get_lang_style(name: str, idx: int, is_dark: bool) -> Tuple[str, str, str, bool]:
    """Returns (grad_start, grad_end, text_color, tight_split) tuned for the active theme."""
    key = name.strip().lower()
    entry = LANG_BRAND_STYLE.get(key) or FALLBACK_STYLES[idx % len(FALLBACK_STYLES)]
    l0, l1, d0, d1, l_txt, d_txt, tight = entry
    if is_dark:
        return d0, d1, d_txt, tight
    return l0, l1, l_txt, tight


def load_config() -> dict:
    with open(ROOT / "profile_config.json", "r", encoding="utf-8") as f:
        return json.load(f)


def load_glyph_cache() -> dict:
    with open(ROOT / "tools" / "digits.json", "r", encoding="utf-8") as f:
        return json.load(f)


def fetch_github_activity(
    login: str,
    token: str,
    tz_offset: int,
    include_private: bool = False,
) -> Tuple[List[int], List[Tuple[str, float]], bool]:
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    query = GRAPHQL_QUERY_ALL if include_private else GRAPHQL_QUERY_PUBLIC
    payload = json.dumps({"query": query, "variables": {"login": login, "since": since}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "github-profile-habits-builder",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    repos = (((data.get("data") or {}).get("user") or {}).get("repositories") or {}).get("nodes") or []
    hours = [0] * 24
    lang_bytes: Dict[str, int] = {}
    tz = dt.timezone(dt.timedelta(hours=tz_offset))
    login_low = login.lower()

    for repo in repos:
        if not repo:
            continue
        for edge in ((repo.get("languages") or {}).get("edges") or []):
            lname = ((edge.get("node") or {}).get("name")) or ""
            sz = int(edge.get("size") or 0)
            if lname and sz > 0:
                lang_bytes[lname] = lang_bytes.get(lname, 0) + sz
        target = ((repo.get("defaultBranchRef") or {}).get("target")) or {}
        commits = ((target.get("history") or {}).get("nodes")) or []
        for c in commits:
            if not c:
                continue
            author_login = ((((c.get("author") or {}).get("user")) or {}).get("login")) or ""
            if author_login and author_login.lower() != login_low:
                continue
            raw_ts = c.get("committedDate")
            if not raw_ts:
                continue
            ts = dt.datetime.fromisoformat(raw_ts.replace("Z", "+00:00")).astimezone(tz)
            hours[ts.hour] += 1

    total_b = sum(lang_bytes.values())
    langs: List[Tuple[str, float]] = []
    if total_b > 0:
        for k, v in sorted(lang_bytes.items(), key=lambda kv: -kv[1]):
            langs.append((k, (v / total_b) * 100.0))
    return hours, langs, True


def translate_path(d: str, dx: float, dy: float, scale: float = 1.0) -> str:
    if not d:
        return ""
    out: List[str] = []
    i, n = 0, len(d)
    while i < n:
        ch = d[i]
        if ch in "MLQ":
            out.append(ch)
            i += 1
            nums: List[float] = []
            while i < n and d[i] not in "MLQZ":
                if d[i] == " ":
                    i += 1
                    continue
                j = i
                while j < n and d[j] not in " MLQZ":
                    j += 1
                nums.append(float(d[i:j]))
                i = j
            parts = []
            for k in range(0, len(nums), 2):
                parts.append(f"{nums[k] * scale + dx:.1f} {nums[k + 1] * scale + dy:.1f}")
            out.append(" ".join(parts))
        elif ch == "Z":
            out.append("Z")
            i += 1
        else:
            i += 1
    return "".join(out)


def render_cached_text(
    cache: dict,
    family: str,
    text: str,
    size: float,
    cx: float,
    cy: float,
    tracking: float = 0.08,
    align: str = "center",
) -> str:
    table = cache[family]
    scale = size / cache["norm_size"]
    cursor = 0.0
    pieces: List[Tuple[str, float]] = []
    min_x, min_y = float("inf"), float("inf")
    max_x, max_y = float("-inf"), float("-inf")

    for idx, ch in enumerate(text):
        key = ch if ch in table else ch.upper()
        info = table.get(key) or table.get(" ")
        d = info["d"]
        adv = info["adv"] * scale
        bb = info["bb"]
        if d:
            pieces.append((d, cursor))
            min_x = min(min_x, cursor + bb[0] * scale)
            max_x = max(max_x, cursor + bb[2] * scale)
            min_y = min(min_y, bb[1] * scale)
            max_y = max(max_y, bb[3] * scale)
        cursor += adv
        if idx < len(text) - 1:
            cursor += tracking * size

    if not pieces:
        return ""
    w = max_x - min_x
    h = max_y - min_y
    if align == "center":
        dx = cx - (min_x + w * 0.5)
    elif align == "left":
        dx = cx - min_x
    else:
        dx = cx - max_x
    dy = cy - (min_y + h * 0.5)
    return "".join(translate_path(d, dx + ox, dy, scale) for d, ox in pieces)


def pinched_star4(cx: float, cy: float, r: float, k_ratio: float = 0.155) -> str:
    k = r * k_ratio
    return (
        f"M{cx:.1f} {cy - r:.1f}"
        f"Q{cx + k:.1f} {cy - k:.1f} {cx + r:.1f} {cy:.1f}"
        f"Q{cx + k:.1f} {cy + k:.1f} {cx:.1f} {cy + r:.1f}"
        f"Q{cx - k:.1f} {cy + k:.1f} {cx - r:.1f} {cy:.1f}"
        f"Q{cx - k:.1f} {cy - k:.1f} {cx:.1f} {cy - r:.1f}Z"
    )


def build_habits_svg(
    cfg: dict,
    cache: dict,
    mode: str,
    hours: List[int],
    langs: List[Tuple[str, float]],
    is_live: bool,
) -> str:
    pal = cfg["palette"]
    is_dark = mode == "dark"
    ink = pal["dark_ink"] if is_dark else pal["light_ink"]
    muted = pal["dark_muted"] if is_dark else pal["light_muted"]
    accent = pal["accent"]
    tz_label = cfg["activity"].get("timezone_label", "KST")

    W, H = 1600, 600

    # --- LEFT: 24-HOUR COMMIT DIAL ---
    dcx, dcy = 345.0, 290.0
    r_inner = 112.0
    r_max = 198.0
    max_h = max(hours) if any(hours) else 1
    peak_hr = max(range(24), key=lambda i: hours[i])

    bars: List[str] = []
    for hr in range(24):
        ang = math.radians(-90.0 + hr * 15.0)
        frac = hours[hr] / max_h
        r_out = r_inner + 10.0 + frac * (r_max - r_inner - 10.0)
        x0, y0 = dcx + math.cos(ang) * r_inner, dcy + math.sin(ang) * r_inner
        x1, y1 = dcx + math.cos(ang) * r_out, dcy + math.sin(ang) * r_out
        is_peak = hr == peak_hr and hours[hr] > 0
        col = accent if is_peak else ink
        sw = 6.5 if is_peak else 4.2
        base_op = 0.40 if is_dark else 0.26
        op = "1" if is_peak else f"{base_op + 0.54 * frac:.2f}"
        bars.append(
            f'  <line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{col}" stroke-width="{sw}" stroke-linecap="round" opacity="{op}"/>'
        )
        if is_peak:
            sx = dcx + math.cos(ang) * (r_out + 15.0)
            sy = dcy + math.sin(ang) * (r_out + 15.0)
            bars.append(f'  <path class="pk" d="{pinched_star4(sx, sy, 8.5)}" fill="{accent}"/>')

    card_labels = []
    for hr, lbl in ((0, "00"), (6, "06"), (12, "12"), (18, "18")):
        ang = math.radians(-90.0 + hr * 15.0)
        lx = dcx + math.cos(ang) * 230.0
        ly = dcy + math.sin(ang) * 230.0
        d_l = render_cached_text(cache, "mono", lbl, 21.0, lx, ly, tracking=0.06)
        card_labels.append(f'  <path d="{d_l}" fill="{muted}"/>')

    peak_num_d = render_cached_text(cache, "titling", f"{peak_hr:02d}", 90.0, dcx, dcy - 12.0, tracking=0.06)
    peak_sub_d = render_cached_text(cache, "mono", f"PEAK HOUR · {tz_label}", 17.0, dcx, dcy + 50.0, tracking=0.12)

    # --- RIGHT: 4-STAR LANGUAGE CONSTELLATION ---
    major = [(name, pct) for name, pct in langs if pct >= 3.0][:4]
    if not major:
        major = langs[:1] if langs else [("Python", 100.0)]
    major_names = {name for name, _ in major}
    minor = [(name, pct) for name, pct in langs if name not in major_names and pct >= 0.1][:3]

    slots = [
        (845.0, 232.0, "below"),
        (1055.0, 344.0, "below"),
        (1265.0, 208.0, "above"),
        (1468.0, 336.0, "below"),
    ]
    if len(major) == 1:
        pts = [(1160.0, 265.0, "below")]
    elif len(major) == 2:
        pts = [(990.0, 240.0, "below"), (1330.0, 325.0, "below")]
    elif len(major) == 3:
        pts = [(900.0, 232.0, "below"), (1160.0, 344.0, "below"), (1420.0, 212.0, "above")]
    else:
        pts = slots[: len(major)]
    const_path_d = ("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y, _ in pts)) if len(pts) >= 2 else ""

    # Build per-star symbolic linear gradients (with narrow transition band for dual-color stars like Python)
    star_grad_defs: List[str] = []
    star_styles: List[Tuple[str, str, str, bool]] = []
    for idx, (lname, _pct) in enumerate(major):
        g0, g1, txt_col, tight = get_lang_style(lname, idx, is_dark)
        star_styles.append((g0, g1, txt_col, tight))
        if tight:
            star_grad_defs.append(
                f'  <linearGradient id="sg{idx}" x1="14%" y1="14%" x2="86%" y2="86%">\n'
                f'    <stop offset="0%" stop-color="{g0}"/>\n'
                f'    <stop offset="33.5%" stop-color="{g0}"/>\n'
                f'    <stop offset="66.5%" stop-color="{g1}"/>\n'
                f'    <stop offset="100%" stop-color="{g1}"/>\n'
                f'  </linearGradient>'
            )
        else:
            star_grad_defs.append(
                f'  <linearGradient id="sg{idx}" x1="12%" y1="12%" x2="88%" y2="88%">\n'
                f'    <stop offset="0%" stop-color="{g0}"/>\n'
                f'    <stop offset="100%" stop-color="{g1}"/>\n'
                f'  </linearGradient>'
            )

    # Per-segment traveling beads matching each departing star's exact colors
    seg_lengths = [
        math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        for i in range(len(pts) - 1)
    ]
    total_seg_len = sum(seg_lengths) or 1.0
    active_span = 87.0  # 0%..87% relays star-to-star, 87%..100% calm rest
    cycle_s = 7.2
    seg_css_rules: List[str] = []
    seg_bead_paths: List[str] = []

    cursor_t = 0.0
    for i in range(len(pts) - 1):
        seg_frac = (seg_lengths[i] / total_seg_len) * active_span
        t0 = cursor_t
        t1 = cursor_t + seg_frac
        cursor_t = t1

        x0, y0, _ = pts[i]
        x1, y1, _ = pts[i + 1]
        seg_d = f"M{x0:.1f} {y0:.1f} L{x1:.1f} {y1:.1f}"
        g0, g1, _txt, tight = star_styles[i]

        fade_in = min(t0 + 1.4, t1 - 0.5)
        fade_out = max(t1 - 1.4, fade_in + 0.5)
        start_sel = "0%" if t0 <= 0.01 else f"0%, {t0:.2f}%"
        end_sel = f"{t1:.2f}%, 100%"

        if tight:
            # Two tightly locked 9-unit halves moving at identical linear speed:
            # trailing half = g0 (Python blue), leading half = g1 (Python yellow)
            seg_css_rules.append(
                f"    .seg-tr-{i} {{ stroke-dasharray: 9 140; animation: segTr{i} {cycle_s}s linear infinite; }}\n"
                f"    .seg-ld-{i} {{ stroke-dasharray: 9 140; animation: segLd{i} {cycle_s}s linear infinite; }}\n"
                f"    @keyframes segTr{i} {{\n"
                f"      {start_sel} {{ stroke-dashoffset: 18; opacity: 0; }}\n"
                f"      {fade_in:.2f}% {{ opacity: 1; }}\n"
                f"      {fade_out:.2f}% {{ opacity: 1; }}\n"
                f"      {end_sel} {{ stroke-dashoffset: -100; opacity: 0; }}\n"
                f"    }}\n"
                f"    @keyframes segLd{i} {{\n"
                f"      {start_sel} {{ stroke-dashoffset: 9; opacity: 0; }}\n"
                f"      {fade_in:.2f}% {{ opacity: 1; }}\n"
                f"      {fade_out:.2f}% {{ opacity: 1; }}\n"
                f"      {end_sel} {{ stroke-dashoffset: -109; opacity: 0; }}\n"
                f"    }}"
            )
            seg_bead_paths.append(
                f'  <path class="seg-bead seg-tr-{i}" d="{seg_d}" pathLength="100" fill="none" stroke="{g0}" stroke-width="3.6" stroke-linecap="round"/>'
            )
            seg_bead_paths.append(
                f'  <path class="seg-bead seg-ld-{i}" d="{seg_d}" pathLength="100" fill="none" stroke="{g1}" stroke-width="3.6" stroke-linecap="round"/>'
            )
        else:
            # Single crisp 16-unit traveling bar in the departing star's signature color
            bead_col = g1 if is_dark else g0
            seg_css_rules.append(
                f"    .seg-one-{i} {{ stroke-dasharray: 16 140; animation: segOne{i} {cycle_s}s linear infinite; }}\n"
                f"    @keyframes segOne{i} {{\n"
                f"      {start_sel} {{ stroke-dashoffset: 16; opacity: 0; }}\n"
                f"      {fade_in:.2f}% {{ opacity: 1; }}\n"
                f"      {fade_out:.2f}% {{ opacity: 1; }}\n"
                f"      {end_sel} {{ stroke-dashoffset: -102; opacity: 0; }}\n"
                f"    }}"
            )
            seg_bead_paths.append(
                f'  <path class="seg-bead seg-one-{i}" d="{seg_d}" pathLength="100" fill="none" stroke="{bead_col}" stroke-width="3.4" stroke-linecap="round"/>'
            )

    # Upper-sky delicate twinkling 4-point background stars
    bg_stars: List[str] = []
    for i in range(22):
        h = zlib.crc32((cfg["github_login"] + f":sky4:{i}").encode("utf-8"))
        bx = 760.0 + (h % 780)
        by = 48.0 + ((h >> 10) % 195)
        if any(math.hypot(bx - px, by - py) < 76 for px, py, _ in pts):
            continue
        if any(abs(bx - px) < 120 and (py - 135) <= by <= py for px, py, pos in pts if pos == "above"):
            continue
        br = 3.2 + ((h >> 20) % 4) * 1.4
        dur = 2.6 + ((h >> 6) % 24) / 10.0
        delay = ((h >> 14) % 50) / 10.0
        bg_stars.append(
            f'  <path class="ds" d="{pinched_star4(bx, by, br, 0.18)}" fill="{muted}" style="animation-duration:{dur:.1f}s;animation-delay:-{delay:.1f}s"/>'
        )

    # Crisp 4-point constellation stars (NO circular ambient halo behind stars)
    max_pct = max(p for _, p in major) if major else 100.0
    star_nodes: List[str] = []
    for idx, ((lname, pct), (sx, sy, placement)) in enumerate(zip(major, pts)):
        g0, g1, text_col, tight = star_styles[idx]
        if idx == 0:
            sr = 50.0
        else:
            sr = 25.0 + (pct / max(1.0, max_pct)) * 18.0
        dur = 3.5 + idx * 0.55

        star_nodes.append(
            f'  <path class="cs" d="{pinched_star4(sx, sy, sr, 0.155)}" fill="url(#sg{idx})" style="transform-origin:{sx:.1f}px {sy:.1f}px;animation-duration:{dur:.2f}s;animation-delay:-{idx * 0.7:.1f}s"/>'
        )

        pct_str = f"{pct:.1f}%"
        if placement == "below":
            name_y = sy + sr + 30.0
            pct_y = name_y + 38.0
        else:
            pct_y = sy - sr - 28.0
            name_y = pct_y - 36.0

        d_name = render_cached_text(cache, "mono", lname.upper(), 19.0, sx, name_y, tracking=0.14)
        d_pct = render_cached_text(cache, "titling", pct_str, 40.0, sx, pct_y, tracking=0.05)

        name_col = ink if idx == 0 else muted
        star_nodes.append(f'  <path d="{d_name}" fill="{name_col}"/>')
        pct_fill = f"url(#sg{idx})" if (is_dark and tight) else text_col
        star_nodes.append(f'  <path d="{d_pct}" fill="{pct_fill}"/>')

    minor_block = ""
    if minor:
        m_txt = "  ·  ".join(f"{n.upper()} {p:.1f}%" for n, p in minor)
        d_minor = render_cached_text(cache, "mono", m_txt, 15.5, 1160.0, 502.0, tracking=0.10)
        minor_block = f'<path d="{d_minor}" fill="{muted}" opacity="0.82"/>'

    left_cap = render_cached_text(cache, "mono", f"24H COMMIT DIAL · {tz_label}", 17.0, dcx, 566.0, tracking=0.14)
    right_tag = "LANGUAGE CONSTELLATION" if is_live else "LANGUAGE CONSTELLATION · PREVIEW"
    right_cap = render_cached_text(cache, "mono", right_tag, 17.0, 1160.0, 566.0, tracking=0.14)

    inner_ring_op = "0.42" if is_dark else "0.32"
    outer_orbit_op = "0.58" if is_dark else "0.46"
    const_op = "0.36" if is_dark else "0.28"
    peak_fill_op = "0.16" if is_dark else "0.08"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="24-hour commit dial and language constellation">
<defs>
  <style>
    .sweep {{ transform-origin: {dcx}px {dcy}px; animation: orb 24s linear infinite; }}
    .cs {{ animation: starPulse 4.2s ease-in-out infinite; }}
    .ds {{ opacity: 0.16; animation: twSky 4.0s ease-in-out infinite; }}
    .pk {{ animation: twSky 3.2s ease-in-out infinite; }}
    @keyframes orb {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
    @keyframes starPulse {{
      0%, 100% {{ transform: scale(0.97); opacity: 0.94; }}
      50% {{ transform: scale(1.06); opacity: 1; }}
    }}
    @keyframes twSky {{
      0%, 100% {{ opacity: 0.14; }}
      50% {{ opacity: 0.78; }}
    }}
{chr(10).join(seg_css_rules)}
    @media (prefers-reduced-motion: reduce) {{
      .sweep, .seg-bead, .cs, .ds, .pk {{ animation: none !important; }}
      .seg-bead {{ opacity: 0; }}
    }}
  </style>
{chr(10).join(star_grad_defs)}
</defs>

<!-- Left: 24-Hour Commit Dial -->
<circle cx="{dcx:.1f}" cy="{dcy:.1f}" r="{r_inner - 6:.1f}" fill="none" stroke="{ink}" stroke-width="1.25" opacity="{inner_ring_op}"/>
<circle cx="{dcx:.1f}" cy="{dcy:.1f}" r="{r_max + 8:.1f}" fill="none" stroke="{ink}" stroke-width="2.0" stroke-dasharray="3.5 7.5" stroke-linecap="round" opacity="{outer_orbit_op}"/>
<g class="sweep">
  <circle cx="{dcx:.1f}" cy="{dcy - r_max - 8:.1f}" r="4.5" fill="{accent}"/>
</g>
{chr(10).join(bars)}
{chr(10).join(card_labels)}
<path d="{peak_num_d}" fill="{ink}" fill-opacity="{peak_fill_op}" stroke="{ink}" stroke-width="2.4" opacity="0.96"/>
<path d="{peak_sub_d}" fill="{muted}"/>

<!-- Center Hairline Divider -->
<line x1="696" y1="68" x2="696" y2="520" stroke="{ink}" stroke-width="1.1" opacity="0.20"/>
<path d="{pinched_star4(696, 290, 7.0)}" fill="{accent}" opacity="0.9"/>

<!-- Right: 4-Star Language Constellation (Crisp Symbolic Stars + Departing-Star Segment Beads) -->
<g>
{chr(10).join(bg_stars)}
</g>
{f'<path d="{const_path_d}" fill="none" stroke="{ink}" stroke-width="1.5" stroke-dasharray="4 7" opacity="{const_op}"/>' if const_path_d else ''}
<g>
{chr(10).join(seg_bead_paths)}
</g>
<g>
{chr(10).join(star_nodes)}
</g>
{minor_block}

<!-- Captions -->
<path d="{left_cap}" fill="{muted}" opacity="0.88"/>
<path d="{right_cap}" fill="{muted}" opacity="0.88"/>
</svg>
'''


def main() -> None:
    cfg = load_config()
    cache = load_glyph_cache()
    # Prefer GH_STATS_TOKEN (PAT with private repo read access) when configured;
    # otherwise fall back cleanly to default GITHUB_TOKEN (public repos only).
    stats_token = os.environ.get("GH_STATS_TOKEN", "").strip()
    default_token = os.environ.get("GITHUB_TOKEN", "").strip()
    token = stats_token or default_token
    include_private = bool(stats_token)
    login = os.environ.get("GITHUB_LOGIN", cfg["github_login"]).strip()
    tz_offset = int(cfg["activity"].get("timezone_offset_hours", 9))

    is_live = False
    hours = list(cfg["activity"]["sample_hours"])
    langs = [(str(k), float(v)) for k, v in cfg["activity"]["sample_languages"]]

    out_dir = ROOT / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    existing_svgs = all((out_dir / f"habits-{m}.svg").exists() for m in ("light", "dark"))

    if token:
        try:
            live_hours, live_langs, ok = fetch_github_activity(login, token, tz_offset, include_private=include_private)
            if ok and (any(live_hours) or live_langs):
                hours = live_hours if any(live_hours) else hours
                langs = live_langs if live_langs else langs
                is_live = True
                scope = "public+private" if include_private else "public-only"
                print(f"Fetched live GitHub activity ({scope}) for {login} ({sum(hours)} commits, {len(langs)} langs).")
            elif existing_svgs:
                print("Warning: GitHub API returned empty activity; keeping existing live SVGs untouched.")
                return
        except Exception as exc:
            if existing_svgs:
                print(f"Warning: GitHub API fetch failed ({exc}); keeping existing live SVGs untouched.")
                return
            print(f"Warning: GitHub API fetch failed ({exc}); falling back to config sample data.")

    for mode in ("light", "dark"):
        p = out_dir / f"habits-{mode}.svg"
        p.write_text(build_habits_svg(cfg, cache, mode, hours, langs, is_live), encoding="utf-8")
        print(f"Wrote {p.relative_to(ROOT)} ({p.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
