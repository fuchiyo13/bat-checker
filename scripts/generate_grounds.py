#!/usr/bin/env python3
"""Generate a single ground detail page from web/stadiums.json (prototype)."""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
STADIUMS_PATH = ROOT / "web" / "stadiums.json"
APP_JS_PATH = ROOT / "web" / "app.js"
GROUNDS_DIR = ROOT / "web" / "grounds"
AREAS_DIR = ROOT / "web" / "areas"
SITEMAP_PATH = ROOT / "web" / "sitemap.xml"
SITE_ORIGIN = "https://bat-checker.netlify.app"
MAP_URL = "/"
EXPECTED_TOTAL = 510
EXPECTED_COUNTS = {"allowed": 108, "prohibited": 75, "unknown": 327}

STATUS_LABEL = {
    "allowed": "使用可能",
    "prohibited": "使用不可",
    "unknown": "情報なし",
}

DISCLAIMER = (
    "掲載は施設の公開案内に基づく参考情報です。"
    "ローカルルールは変わるので、試合前に必ず施設へ確認してください。"
    "利用者からの報告は、管理者が確認するまで地図へは反映しません。"
)

ANALYTICS_SNIPPET = """<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-N9P6XCN4"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
</script>
"""

AFFILIATE_TRACK_SCRIPT = """<script>
document.querySelectorAll("[data-affiliate-label]").forEach(function (el) {
  var label = el.getAttribute("data-affiliate-label");
  if (!label) return;
  el.addEventListener("click", function () {
    if (typeof gtag === "function") {
      gtag("event", "affiliate_click", { link_label: label });
    }
  });
});
</script>"""


def pin_status(stadium: dict) -> str:
    """Match web/app.js pinStatus (display key prohibited, not forbidden)."""
    raw = str(stadium.get("status") or stadium.get("bat_status") or "unknown").lower()
    if raw == "allowed":
        return "allowed"
    if raw in ("forbidden", "prohibited"):
        return "prohibited"
    return "unknown"


def stadium_notes(stadium: dict) -> str:
    notes = stadium.get("notes")
    if notes is not None and str(notes).strip() != "":
        return str(notes).strip()
    note = stadium.get("note")
    if note is not None and str(note).strip() != "":
        return str(note).strip()
    return ""


def place_label(stadium: dict) -> str:
    area = stadium.get("area") or ""
    area_category = stadium.get("area_category") or ""
    if area and area != area_category:
        return f"{area_category} {area}".strip()
    return area_category or area or ""


def has_value(value: object) -> bool:
    if value is None:
        return False
    return str(value).strip() != ""


def js_uri_component(value: str) -> str:
    """Match JavaScript encodeURIComponent (RFC 3986 subset)."""
    return quote(value, safe="-_.!~*'()")


def load_areas_from_app_js() -> list[str]:
    text = APP_JS_PATH.read_text(encoding="utf-8")
    match = re.search(r"const\s+AREAS\s*=\s*\[(.*?)\];", text, re.S)
    if not match:
        raise SystemExit("web/app.js から AREAS を読み取れません。")
    return re.findall(r'"([^"]+)"', match.group(1))


def build_area_catalog(rows: list[dict]) -> list[tuple[int, str]]:
    names = sorted({str(row["area_category"]) for row in rows if has_value(row.get("area_category"))})
    return [(index + 1, name) for index, name in enumerate(names)]


def area_number_by_name(catalog: list[tuple[int, str]]) -> dict[str, int]:
    return {name: number for number, name in catalog}


def verify_area_catalog(rows: list[dict], catalog: list[tuple[int, str]]) -> None:
    app_areas = set(load_areas_from_app_js())
    json_areas = {name for _, name in catalog}
    if app_areas != json_areas:
        print("警告: AREAS と area_category の集合が一致しません。", file=sys.stderr)
        if app_areas - json_areas:
            print(f"  AREASのみ: {sorted(app_areas - json_areas)}", file=sys.stderr)
        if json_areas - app_areas:
            print(f"  JSONのみ: {sorted(json_areas - app_areas)}", file=sys.stderr)
    assigned: set[int] = set()
    for row in rows:
        name = row.get("area_category")
        if not has_value(name):
            raise SystemExit("area_category が空の球場があります。")
        if name not in json_areas:
            raise SystemExit(f"未定義の area_category: {name}")
        assigned.add(int(row["id"]))
    if len(assigned) != len(rows):
        raise SystemExit("area_category による球場の割り当てが重複しています。")


def area_counts(rows: list[dict], area_name: str) -> dict[str, int]:
    subset = [row for row in rows if row.get("area_category") == area_name]
    counts = {"total": len(subset), "allowed": 0, "prohibited": 0, "unknown": 0}
    for row in subset:
        counts[pin_status(row)] += 1
    return counts


def area_canonical_url(area_number: int) -> str:
    return f"{SITE_ORIGIN}/areas/{area_number}/"


def areas_index_canonical_url() -> str:
    return f"{SITE_ORIGIN}/areas/"


def shared_page_css() -> str:
    return """
    :root {
      --grass: #1c7a43;
      --clay: #c44736;
      --ink: #1d1a16;
      --muted: #5e584f;
      --paper: #f3efe4;
      --line: #e4dccb;
    }
    body {
      margin: 0;
      font-family: "Hiragino Sans", "Yu Gothic", sans-serif;
      color: var(--ink);
      background: var(--paper);
      line-height: 1.6;
    }
    main {
      max-width: 40rem;
      margin: 0 auto;
      padding: 1.5rem 1.25rem 2.5rem;
    }
    a { color: var(--grass); }
    .fact span {
      display: block;
      font-size: 0.85rem;
      color: var(--muted);
      margin-bottom: 0.15rem;
    }
    .fact {
      margin: 0.65rem 0;
    }
    .block {
      margin-top: 1.5rem;
      padding-top: 1rem;
      border-top: 1px solid var(--line);
    }
    h1 {
      font-size: 1.5rem;
      margin: 0 0 0.25rem;
      line-height: 1.35;
    }
    h2 {
      font-size: 1.05rem;
      margin: 0 0 0.75rem;
    }
    .disclaimer {
      font-size: 0.85rem;
      color: var(--muted);
    }
    .muted {
      color: var(--muted);
      font-size: 0.9rem;
    }
    ul {
      margin: 0;
      padding-left: 1.25rem;
    }
    .summary {
      margin: 0.75rem 0 0;
      padding: 0.75rem 1rem;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fffdf8;
    }
"""


def stadium_row_html(stadium: dict, link_ids: set[int]) -> str:
    name = html.escape(stadium.get("name") or "")
    status = html.escape(STATUS_LABEL[pin_status(stadium)])
    stadium_id = int(stadium["id"])
    if stadium_id in link_ids:
        return f'<li><a href="/grounds/{stadium_id}/">{name}（{status}）</a></li>'
    return f"<li>{name}（{status}）</li>"


def render_area_page(
    area_number: int,
    area_name: str,
    rows: list[dict],
    link_ids: set[int],
) -> str:
    counts = area_counts(rows, area_name)
    title = f"{area_name}の草野球場 ウレタンバット使用可否一覧"
    description = (
        f"{area_name}の草野球場{counts['total']}件。"
        f"使用可能{counts['allowed']}・使用不可{counts['prohibited']}・"
        f"情報なし{counts['unknown']}。"
        f"高反発バットの可否をエリア別に一覧できます。"
    )
    page_url = area_canonical_url(area_number)
    subset = [row for row in rows if row.get("area_category") == area_name]
    sections: list[str] = []
    for status_key, heading in (
        ("allowed", "使用可能"),
        ("prohibited", "使用不可"),
        ("unknown", "情報なし"),
    ):
        group = sorted(
            [row for row in subset if pin_status(row) == status_key],
            key=lambda row: (row.get("name") or ""),
        )
        if not group:
            sections.append(
                f'<section class="block"><h2>{html.escape(heading)}</h2>'
                f'<p class="muted">該当する球場はありません。</p></section>'
            )
            continue
        items = "\n".join(stadium_row_html(row, link_ids) for row in group)
        sections.append(
            f'<section class="block"><h2>{html.escape(heading)}（{len(group)}件）</h2>'
            f"<ul>{items}</ul></section>"
        )
    summary = (
        f"全{counts['total']}件／"
        f"使用可能{counts['allowed']}／"
        f"使用不可{counts['prohibited']}／"
        f"情報なし{counts['unknown']}"
    )
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
{ANALYTICS_SNIPPET}
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(description)}">
  <link rel="canonical" href="{html.escape(page_url, quote=True)}">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{html.escape(page_url, quote=True)}">
  <style>{shared_page_css()}</style>
</head>
<body>
  <main>
    <p><a href="{html.escape(MAP_URL)}">← ウレタンバット規制マップ（トップ）</a></p>
    <h1>{html.escape(title)}</h1>
    <p class="summary">{html.escape(summary)}</p>
    {"".join(sections)}
    <section class="block">
      <p><a href="/areas/">← エリア別 球場一覧（索引）</a></p>
      <p class="disclaimer">{html.escape(DISCLAIMER)}</p>
    </section>
  </main>
</body>
</html>
"""


def render_areas_index(rows: list[dict], catalog: list[tuple[int, str]]) -> str:
    title = "エリア別 球場一覧"
    total = len(rows)
    description = (
        f"首都圏草野球場{total}件を{len(catalog)}エリア別に一覧。"
        f"ウレタンバット使用可否マップ。"
    )
    page_url = areas_index_canonical_url()
    items: list[str] = []
    for number, name in catalog:
        counts = area_counts(rows, name)
        line = (
            f"{counts['total']}件"
            f"（使用可能{counts['allowed']}・使用不可{counts['prohibited']}"
            f"・情報なし{counts['unknown']}）"
        )
        items.append(
            f'<li><a href="/areas/{number}/">{html.escape(name)}</a>'
            f'<span class="muted"> — {html.escape(line)}</span></li>'
        )
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
{ANALYTICS_SNIPPET}
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(description)}">
  <link rel="canonical" href="{html.escape(page_url, quote=True)}">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{html.escape(page_url, quote=True)}">
  <style>{shared_page_css()}
    .area-list li {{
      margin: 0.55rem 0;
    }}
  </style>
</head>
<body>
  <main>
    <p><a href="{html.escape(MAP_URL)}">← ウレタンバット規制マップ（トップ）</a></p>
    <h1>{html.escape(title)}</h1>
    <ul class="area-list">
      {"".join(items)}
    </ul>
    <section class="block">
      <p class="disclaimer">{html.escape(DISCLAIMER)}</p>
    </section>
  </main>
</body>
</html>
"""


def write_area_pages(rows: list[dict], catalog: list[tuple[int, str]], link_ids: set[int]) -> int:
    AREAS_DIR.mkdir(parents=True, exist_ok=True)
    for number, name in catalog:
        out_dir = AREAS_DIR / str(number)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(
            render_area_page(number, name, rows, link_ids),
            encoding="utf-8",
        )
    (AREAS_DIR / "index.html").write_text(render_areas_index(rows, catalog), encoding="utf-8")
    return len(catalog) + 1


def load_rakuten_affiliate_id() -> str:
    text = APP_JS_PATH.read_text(encoding="utf-8")
    match = re.search(r'const\s+RAKUTEN_AFFILIATE_ID\s*=\s*"([^"]*)"', text)
    if not match:
        raise SystemExit("web/app.js から RAKUTEN_AFFILIATE_ID を読み取れません。")
    return match.group(1)


def rakuten_url(affiliate_id: str, keyword: str) -> str:
    search = f"https://search.rakuten.co.jp/search/mall/{js_uri_component(keyword)}/"
    return (
        f"https://hb.afl.rakuten.co.jp/hgc/{js_uri_component(affiliate_id)}/"
        f"?pc={js_uri_component(search)}"
    )


def rakuten_link_html(
    affiliate_id: str, keyword: str, link_text: str, class_name: str, track_label: str
) -> str:
    href = html.escape(rakuten_url(affiliate_id, keyword), quote=True)
    return (
        f'<a class="{class_name}" href="{href}" target="_blank" '
        f'rel="noopener noreferrer sponsored" '
        f'data-affiliate-label="{html.escape(track_label)}">{html.escape(link_text)}</a>'
    )


def modal_rakuten_primary(shown: str) -> tuple[str, str, str] | None:
    """Same keywords/text/track as web/app.js modalRakutenLinks."""
    if shown == "allowed":
        return ("軟式 ウレタンバット", "高反発バットを見る", "rakuten_urethane")
    if shown == "prohibited":
        return ("軟式 金属バット", "金属バットを見る", "rakuten_metal")
    return None


def affiliate_headings(shown: str) -> str | None:
    if shown == "allowed":
        return "この球場で使えるウレタンバット"
    if shown == "prohibited":
        return "この球場で使えるバット（ウレタン不可）"
    return None


def affiliate_block(shown: str, affiliate_id: str) -> str:
    if not affiliate_id:
        return ""
    heading = affiliate_headings(shown)
    primary = modal_rakuten_primary(shown)
    if not heading or not primary:
        return ""
    primary_keyword, primary_text, primary_track = primary
    wood_keyword, wood_text, wood_track = "軟式 木製バット", "木製バット", "rakuten_wood"
    links = (
        f'<p class="gear-inline">'
        f"{rakuten_link_html(affiliate_id, primary_keyword, primary_text, 'gear-primary', primary_track)} "
        f"{rakuten_link_html(affiliate_id, wood_keyword, wood_text, 'gear-text', wood_track)}"
        f"</p>"
    )
    return (
        f'<section class="block affiliate-block">'
        f'<p class="affiliate-disclosure">広告（楽天アフィリエイト）</p>'
        f"<h2>{html.escape(heading)}</h2>"
        f"{links}"
        f"</section>"
    )


def load_stadiums() -> list[dict]:
    with STADIUMS_PATH.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise SystemExit("stadiums.json must be a JSON array.")
    return data


def count_by_pin_status(rows: list[dict]) -> dict[str, int]:
    counts = {"allowed": 0, "prohibited": 0, "unknown": 0}
    for row in rows:
        key = pin_status(row)
        counts[key] += 1
    return counts


def verify_counts(rows: list[dict]) -> dict[str, int]:
    counts = count_by_pin_status(rows)
    total = len(rows)
    if total != EXPECTED_TOTAL or counts != EXPECTED_COUNTS:
        print("件数チェック失敗: 生成を中止します。", file=sys.stderr)
        print(f"  合計: {total} (期待 {EXPECTED_TOTAL})", file=sys.stderr)
        print(
            f"  使用可能: {counts['allowed']} (期待 {EXPECTED_COUNTS['allowed']})",
            file=sys.stderr,
        )
        print(
            f"  使用不可: {counts['prohibited']} (期待 {EXPECTED_COUNTS['prohibited']})",
            file=sys.stderr,
        )
        print(
            f"  情報なし: {counts['unknown']} (期待 {EXPECTED_COUNTS['unknown']})",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return counts


def confirmed_ids(rows: list[dict]) -> set[int]:
    return {
        int(row["id"])
        for row in rows
        if pin_status(row) in ("allowed", "prohibited")
    }


def confirmed_stadiums(rows: list[dict]) -> list[dict]:
    return [row for row in rows if pin_status(row) in ("allowed", "prohibited")]


def pick_default_id(rows: list[dict]) -> int:
    for row in sorted(rows, key=lambda r: int(r["id"])):
        if pin_status(row) != "allowed":
            continue
        if all(has_value(row.get(k)) for k in ("access", "parking", "dimensions")):
            return int(row["id"])
    raise SystemExit("自動選択に該当する球場がありません。")


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlng / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearby_stadiums(rows: list[dict], target: dict, limit: int = 3) -> list[tuple[float, dict]]:
    tid = int(target["id"])
    lat, lng = target.get("lat"), target.get("lng")
    if lat is None or lng is None:
        return []
    scored: list[tuple[float, dict]] = []
    for row in rows:
        if int(row["id"]) == tid:
            continue
        if row.get("lat") is None or row.get("lng") is None:
            continue
        dist = haversine_km(float(lat), float(lng), float(row["lat"]), float(row["lng"]))
        scored.append((dist, row))
    scored.sort(key=lambda item: item[0])
    return scored[:limit]


def canonical_url(stadium_id: int) -> str:
    return f"{SITE_ORIGIN}/grounds/{stadium_id}/"


def fact_row(label: str, value: str) -> str:
    return (
        f'<p class="fact"><span>{html.escape(label)}</span>'
        f"{html.escape(value)}</p>"
    )


def build_json_ld(stadium: dict) -> str:
    payload: dict = {
        "@context": "https://schema.org",
        "@type": "SportsActivityLocation",
        "name": stadium.get("name") or "",
    }
    if has_value(stadium.get("address")):
        payload["address"] = stadium["address"]
    lat, lng = stadium.get("lat"), stadium.get("lng")
    if lat is not None and lng is not None:
        payload["geo"] = {
            "@type": "GeoCoordinates",
            "latitude": lat,
            "longitude": lng,
        }
    return json.dumps(payload, ensure_ascii=False)


def nearby_item(dist: float, row: dict, link_ids: set[int]) -> str:
    rid = int(row["id"])
    name = html.escape(row.get("name") or "")
    status_label = html.escape(STATUS_LABEL[pin_status(row)])
    text = f"{name}（{status_label}）・{dist:.1f}km"
    if rid in link_ids:
        return f'<li><a href="../{rid}/">{text}</a></li>'
    return f'<li>{text}</li>'


def write_ground_page(
    stadium: dict,
    rows: list[dict],
    link_ids: set[int],
    affiliate_id: str,
    area_numbers: dict[str, int],
) -> Path:
    stadium_id = int(stadium["id"])
    out_dir = GROUNDS_DIR / str(stadium_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "index.html"
    out_path.write_text(
        render_page(stadium, rows, link_ids, affiliate_id, area_numbers),
        encoding="utf-8",
    )
    return out_path


def sitemap_lastmod(stadium: dict) -> str | None:
    if not has_value(stadium.get("as_of")):
        return None
    return str(stadium["as_of"]).strip()


def write_sitemap(rows: list[dict], catalog: list[tuple[int, str]]) -> None:
    confirmed = sorted(confirmed_stadiums(rows), key=lambda r: int(r["id"]))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        f"  <url><loc>{SITE_ORIGIN}/</loc></url>",
        f"  <url><loc>{html.escape(areas_index_canonical_url(), quote=True)}</loc></url>",
    ]
    for number, _name in catalog:
        lines.append(
            f"  <url><loc>{html.escape(area_canonical_url(number), quote=True)}</loc></url>"
        )
    for stadium in confirmed:
        stadium_id = int(stadium["id"])
        loc = html.escape(canonical_url(stadium_id), quote=True)
        lastmod = sitemap_lastmod(stadium)
        if lastmod:
            lines.append(f"  <url><loc>{loc}</loc><lastmod>{html.escape(lastmod)}</lastmod></url>")
        else:
            lines.append(f"  <url><loc>{loc}</loc></url>")
    lines.append("</urlset>")
    SITEMAP_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def render_page(
    stadium: dict,
    rows: list[dict],
    link_ids: set[int],
    affiliate_id: str,
    area_numbers: dict[str, int],
) -> str:
    shown = pin_status(stadium)
    label = STATUS_LABEL[shown]
    name = stadium.get("name") or ""
    area_line = place_label(stadium)
    title_area = stadium.get("area_category") or stadium.get("area") or ""
    stadium_id = int(stadium["id"])
    title = f"{name}のウレタンバット使用可否｜{title_area}"
    description = f"{name}（{title_area}）の高反発（ウレタン）バットは{label}です。{DISCLAIMER[:40]}…"
    page_url = canonical_url(stadium_id)

    facts: list[str] = []
    if has_value(stadium.get("address")):
        facts.append(fact_row("住所", str(stadium["address"]).strip()))
    if has_value(area_line):
        facts.append(fact_row("エリア", area_line))
    if has_value(stadium.get("access")):
        facts.append(fact_row("アクセス", str(stadium["access"]).strip()))
    if has_value(stadium.get("parking")):
        facts.append(fact_row("駐車場", str(stadium["parking"]).strip()))
    if has_value(stadium.get("dimensions")):
        facts.append(fact_row("両翼・広さ", str(stadium["dimensions"]).strip()))

    notes = stadium_notes(stadium)
    notes_block = (
        f'<section class="block"><h2>メモ</h2><p class="note">{html.escape(notes)}</p></section>'
        if notes
        else ""
    )

    extras: list[str] = []
    if has_value(stadium.get("official_url")):
        url = html.escape(str(stadium["official_url"]).strip(), quote=True)
        extras.append(
            f'<p><a href="{url}" rel="noopener noreferrer" target="_blank">公式情報</a></p>'
        )
    if has_value(stadium.get("as_of")):
        extras.append(f'<p class="muted">確認時点 {html.escape(str(stadium["as_of"]).strip())}</p>')
    extras_block = "\n".join(extras)

    nearby = nearby_stadiums(rows, stadium)
    if nearby:
        items = "\n".join(nearby_item(dist, row, link_ids) for dist, row in nearby)
        nearby_block = f'<section class="block"><h2>近隣の球場</h2><ul>{items}</ul></section>'
    else:
        nearby_block = ""

    conclusion_styles = {
        "allowed": ("#1c7a43", "#e7f5ec", "#b7dec6"),
        "prohibited": ("#c44736", "#fde8e4", "#f0c2ba"),
        "unknown": ("#9a7208", "#fff6d8", "#ead48a"),
    }
    fg, bg, border = conclusion_styles[shown]
    affiliate_html = affiliate_block(shown, affiliate_id)
    area_category = stadium.get("area_category") or ""
    area_number = area_numbers.get(area_category, 0)
    area_nav = ""
    if area_number:
        area_nav = (
            f'<p class="muted"><a href="/areas/{area_number}/">'
            f"{html.escape(area_category)}の球場一覧</a></p>"
        )

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
{ANALYTICS_SNIPPET}
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(description)}">
  <link rel="canonical" href="{html.escape(page_url, quote=True)}">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{html.escape(page_url, quote=True)}">
  <script type="application/ld+json">{build_json_ld(stadium)}</script>
  <style>
    :root {{
      --grass: #1c7a43;
      --clay: #c44736;
      --ink: #1d1a16;
      --muted: #5e584f;
      --paper: #f3efe4;
      --line: #e4dccb;
    }}
    body {{
      margin: 0;
      font-family: "Hiragino Sans", "Yu Gothic", sans-serif;
      color: var(--ink);
      background: var(--paper);
      line-height: 1.6;
    }}
    main {{
      max-width: 40rem;
      margin: 0 auto;
      padding: 1.5rem 1.25rem 2.5rem;
    }}
    a {{ color: var(--grass); }}
    .conclusion {{
      margin: 0.75rem 0 1.25rem;
      padding: 0.75rem 1rem;
      border: 1px solid {border};
      border-radius: 0.5rem;
      background: {bg};
      color: {fg};
      font-weight: 700;
    }}
    .fact span {{
      display: block;
      font-size: 0.85rem;
      color: var(--muted);
      margin-bottom: 0.15rem;
    }}
    .fact {{
      margin: 0.65rem 0;
    }}
    .block {{
      margin-top: 1.5rem;
      padding-top: 1rem;
      border-top: 1px solid var(--line);
    }}
    h1 {{
      font-size: 1.5rem;
      margin: 0 0 0.25rem;
      line-height: 1.35;
    }}
    h2 {{
      font-size: 1.05rem;
      margin: 0 0 0.75rem;
    }}
    .disclaimer {{
      font-size: 0.85rem;
      color: var(--muted);
    }}
    .muted {{
      color: var(--muted);
      font-size: 0.9rem;
    }}
    .note {{
      margin: 0;
      white-space: pre-wrap;
    }}
    ul {{
      margin: 0;
      padding-left: 1.25rem;
    }}
    .affiliate-block {{
      background: #fffdf8;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 1rem 1.1rem 1.15rem;
      margin-top: 1.25rem;
    }}
  .affiliate-block.block {{
      border-top: 1px solid var(--line);
      padding-top: 1rem;
    }}
    .affiliate-disclosure {{
      font-size: 0.75rem;
      color: var(--muted);
      margin: 0 0 0.5rem;
    }}
    .affiliate-block h2 {{
      margin-top: 0;
    }}
    .gear-inline {{
      margin: 0;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.65rem 1rem;
    }}
    .gear-primary {{
      display: inline-block;
      background: var(--grass);
      color: #fff;
      font-weight: 700;
      text-decoration: none;
      padding: 10px 18px;
      border-radius: 8px;
    }}
    .gear-primary:hover {{
      background: #165f35;
    }}
    .gear-text {{
      text-decoration: underline;
      text-underline-offset: 2px;
    }}
    @media (max-width: 600px) {{
      .gear-inline {{
        flex-direction: column;
        align-items: stretch;
        gap: 0.75rem;
      }}
      .gear-primary {{
        display: block;
        width: 100%;
        text-align: center;
        box-sizing: border-box;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <p><a href="{html.escape(MAP_URL)}">← ウレタンバット規制マップ（トップ）</a></p>
    <h1>{html.escape(name)}</h1>
    {area_nav}
    <p class="conclusion" role="status">ウレタンバット：{html.escape(label)}</p>
    {affiliate_html}
    <section class="block" aria-labelledby="facts-heading">
      <h2 id="facts-heading">基本情報</h2>
      {"".join(facts) if facts else '<p class="muted">掲載できる基本情報はありません。</p>'}
    </section>
    {notes_block}
    {f'<section class="block">{extras_block}</section>' if extras_block else ''}
    {nearby_block}
    {affiliate_html}
    <section class="block">
      <p class="disclaimer">{html.escape(DISCLAIMER)}</p>
    </section>
  </main>
{AFFILIATE_TRACK_SCRIPT}
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate web/grounds/<id>/index.html")
    parser.add_argument("--id", type=int, help="Stadium id to generate (default: auto-pick)")
    parser.add_argument(
        "--confirmed",
        action="store_true",
        help="Generate all allowed/prohibited stadium pages and web/sitemap.xml",
    )
    args = parser.parse_args()

    rows = load_stadiums()
    counts = verify_counts(rows)
    print(
        f"件数チェック OK: 合計 {len(rows)} / "
        f"使用可能 {counts['allowed']} / 使用不可 {counts['prohibited']} / 情報なし {counts['unknown']}"
    )

    link_ids = confirmed_ids(rows)
    affiliate_id = load_rakuten_affiliate_id()
    catalog = build_area_catalog(rows)
    area_numbers = area_number_by_name(catalog)
    verify_area_catalog(rows, catalog)

    if args.confirmed:
        targets = sorted(confirmed_stadiums(rows), key=lambda r: int(r["id"]))
        for stadium in targets:
            write_ground_page(stadium, rows, link_ids, affiliate_id, area_numbers)
        area_pages = write_area_pages(rows, catalog, link_ids)
        total_on_areas = sum(area_counts(rows, name)["total"] for _, name in catalog)
        if total_on_areas != len(rows):
            raise SystemExit(
                f"エリア一覧の球場数が一致しません: {total_on_areas} != {len(rows)}"
            )
        write_sitemap(rows, catalog)
        print(f"生成: {len(targets)} 球場ページ ({GROUNDS_DIR.relative_to(ROOT)}/)")
        print(f"生成: {area_pages} エリアページ ({AREAS_DIR.relative_to(ROOT)}/)")
        for number, name in catalog:
            c = area_counts(rows, name)
            print(
                f"  エリア {number}: {name} — {c['total']}件 "
                f"(可{c['allowed']} / 不可{c['prohibited']} / 不明{c['unknown']})"
            )
        url_count = len(re.findall(r"<loc>", SITEMAP_PATH.read_text(encoding="utf-8")))
        print(f"生成: {SITEMAP_PATH.relative_to(ROOT)} ({url_count} URLs)")
        return

    stadium_id = args.id if args.id is not None else pick_default_id(rows)
    stadium = next((r for r in rows if int(r["id"]) == stadium_id), None)
    if stadium is None:
        raise SystemExit(f"id {stadium_id} の球場が見つかりません。")

    out_path = write_ground_page(stadium, rows, link_ids, affiliate_id, area_numbers)
    print(f"生成: {out_path.relative_to(ROOT)} ({out_path.stat().st_size} bytes)")
    print(f"球場: id={stadium_id} / {stadium.get('name')}")


if __name__ == "__main__":
    main()