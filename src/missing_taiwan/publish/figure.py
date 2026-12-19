"""靜態圖：README 用的 SVG，以及英文頁用的版面座標。與互動頁讀同一份資料。"""

from __future__ import annotations

import math
from html import escape

INK, MUTED, HAIRLINE, CONTEXT, ACCENT = "#20262e", "#56606c", "#d9dee4", "#9aa3ad", "#a01f63"
FONTS = {
    "zh": "'PingFang TC','Noto Sans TC','Microsoft JhengHei',sans-serif",
    "en": "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif",
}
TEXT = {
    "zh": {
        "deltas_title": "加入{target}後，{n} 個經濟體的平均成長率差多少",
        "deltas_subtitle": "全部 {n} 個的等權平均 − 拿掉{target}後 {rest} 個的平均，百分點",
        "ranking_title": "逐一拿掉每個經濟體，{target}的影響排第 {rank}，共 {n} 個",
        "ranking_subtitle": "等權平均的絕對差，{start}–{end} 年平均，百分點",
        "note": "樣本：{sample}。資料：{source}，{license}。描述統計，非因果推論。",
        "missing": "缺",
        "synthetic": "合成測試資料　",
    },
    "en": {
        "deltas_title": "How much does including {target} move the {n}-economy average?",
        "deltas_subtitle": (
            "Mean real GDP growth of all {n} economies minus the mean without {target}, percentage points"
        ),
        "ranking_title": "Leave out one economy at a time: {target} ranks {rank} of {n}",
        "ranking_subtitle": (
            "Average absolute change in the mean growth rate, {start}–{end}, percentage points"
        ),
        "note": "Sample: {sample}. Data: {source}, {license}. Descriptive, not causal.",
        "missing": "n/a",
        "synthetic": "SYNTHETIC TEST DATA: ",
    },
}


def signed(value: float, digits: int = 3) -> str:
    return f"{value:+.{digits}f}".replace("-", "−")


def nice_step(limit: float) -> float:
    """讓半邊大約有三條格線的整齊間距。"""
    raw = limit / 3
    magnitude = 10 ** math.floor(math.log10(raw))
    return next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)


def symmetric_scale(values: list[float]) -> tuple[float, float]:
    """以零為中心的 (間距, 上限)，上方留一點空間放數字。"""
    peak = max((abs(v) for v in values), default=1.0) or 1.0
    step = nice_step(peak * 1.1)
    return step, step * math.ceil(peak * 1.12 / step)


def tick_label(value: float) -> str:
    return "0" if value == 0 else f"{value:+g}".replace("-", "−")


def _words(payload: dict, facts: dict, lang: str) -> dict[str, str]:
    meta = payload["meta"]
    source = payload["sources"][meta["primary"]]
    own = facts["own"]
    values = {
        "target": facts[f"target_{lang}"],
        "n": facts["n"],
        "rest": facts["n"] - 1,
        "rank": own["influence_rank"] if own else "—",
        "start": meta["years"][0],
        "end": meta["years"][-1],
        "sample": meta["sample_label"] if lang == "zh" else meta["sample_label_en"],
        "source": source["title"] if lang == "zh" else source["title_en"],
        "license": source["license"]["name"]
        if lang == "zh"
        else source["license"]["name_en"] or source["license"]["name"],
    }
    words = {key: text.format(**values) for key, text in TEXT[lang].items()}
    if meta["synthetic"]:
        for key in ("deltas_title", "ranking_title"):
            words[key] = words["synthetic"] + words[key]
    return words


def _frame(width: int, height: int, left: int, title: str, subtitle: str, note: str, lang: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(title)}" font-family="{FONTS[lang]}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{left}" y="34" font-size="20" font-weight="600" fill="{INK}">{escape(title)}</text>',
        f'<text x="{left}" y="60" font-size="14" fill="{MUTED}">{escape(subtitle)}</text>',
        f'<text x="{left}" y="{height - 14}" font-size="12" fill="{MUTED}">{escape(note)}</text>',
    ]


def deltas_svg(payload: dict, facts: dict, lang: str = "zh") -> str:
    """每一年加入目標經濟體造成的差值。"""
    meta, words = payload["meta"], _words(payload, facts, lang)
    years, deltas = meta["years"], facts["deltas"]
    width, height = 880, 430
    left, right, top, bottom = 62, 20, 92, 62
    step, limit = symmetric_scale(list(deltas.values()))
    plot = height - top - bottom
    band = (width - left - right) / len(years)
    bar = min(24.0, band * 0.6)

    def y(value: float) -> float:
        return top + plot * (limit - value) / (2 * limit)

    parts = _frame(width, height, left, words["deltas_title"], words["deltas_subtitle"], words["note"], lang)
    ticks = round(limit / step)
    for index in range(-ticks, ticks + 1):
        at = y(index * step)
        color = INK if index == 0 else HAIRLINE
        parts.append(
            f'<line x1="{left}" x2="{width - right}" y1="{at:.1f}" y2="{at:.1f}" stroke="{color}"/>'
            f'<text x="{left - 8}" y="{at + 4:.1f}" text-anchor="end" font-size="12" '
            f'fill="{MUTED}">{tick_label(index * step)}</text>'
        )
    labelled = {*meta["showcase"], facts["own"]["max_abs_year"] if facts["own"] else None}
    for position, year in enumerate(years):
        center = left + band * (position + 0.5)
        parts.append(
            f'<text x="{center:.1f}" y="{height - bottom + 20}" text-anchor="middle" font-size="12" '
            f'fill="{INK if year in labelled else MUTED}">{year}</text>'
        )
        if year not in deltas:
            parts.append(
                f'<text x="{center:.1f}" y="{y(0) - 6:.1f}" text-anchor="middle" font-size="12" '
                f'fill="{MUTED}">{words["missing"]}</text>'
            )
            continue
        value = deltas[year]
        x0, x1, r = center - bar / 2, center + bar / 2, min(4.0, abs(y(value) - y(0)))
        sign = -1 if value >= 0 else 1
        end = y(value)
        parts.append(
            f'<path fill="{ACCENT}" d="M{x0:.1f} {y(0):.1f}V{end - sign * r:.1f}'
            f"Q{x0:.1f} {end:.1f} {x0 + r:.1f} {end:.1f}H{x1 - r:.1f}"
            f'Q{x1:.1f} {end:.1f} {x1:.1f} {end - sign * r:.1f}V{y(0):.1f}Z"/>'
        )
        if year in labelled:
            offset = -7 if value >= 0 else 17
            parts.append(
                f'<text x="{center:.1f}" y="{end + offset:.1f}" text-anchor="middle" font-size="13" '
                f'font-weight="600" fill="{INK}">{signed(value)}</text>'
            )
    return "\n".join(parts) + "</svg>\n"


def ranking_svg(payload: dict, facts: dict, lang: str = "zh") -> str:
    """逐一拿掉每個經濟體的平均絕對差，由大到小。"""
    words, rows = _words(payload, facts, lang), facts["influence"]
    width, left, right, top, row_height = 880, 190, 90, 84, 28
    height = top + row_height * max(len(rows), 1) + 40
    peak = max((r["mean_abs_delta_pp"] for r in rows), default=1.0) or 1.0
    parts = _frame(width, height, 62, words["ranking_title"], words["ranking_subtitle"], words["note"], lang)
    for index, row in enumerate(rows):
        middle = top + row_height * (index + 0.5)
        own = row["iso3"] == payload["meta"]["target"]
        length = (width - left - right) * row["mean_abs_delta_pp"] / peak
        weight, ink = ("600", INK) if own else ("400", MUTED)
        name = escape(facts[lang][row["iso3"]])
        parts.append(
            f'<text x="84" y="{middle + 4:.1f}" text-anchor="end" font-size="13" font-weight="{weight}" '
            f'fill="{ink}">{row["influence_rank"]}</text>'
            f'<text x="98" y="{middle + 4:.1f}" font-size="13" font-weight="{weight}" '
            f'fill="{ink}">{name}</text>'
            f'<path fill="{ACCENT if own else CONTEXT}" d="M{left} {middle - 7:.1f}H{left + length - 4:.1f}'
            f"q4 0 4 4v6q0 4 -4 4H{left}Z"
            f'"/><text x="{left + length + 10:.1f}" y="{middle + 4:.1f}" font-size="13" '
            f'font-weight="{weight}" fill="{ink}">{row["mean_abs_delta_pp"]:.3f}</text>'
        )
    return "\n".join(parts) + "</svg>\n"


def html_bars(payload: dict, facts: dict) -> dict[str, object]:
    """英文頁的逐年圖用百分比定位，文字大小不隨螢幕縮放。"""
    years, deltas = payload["meta"]["years"], facts["deltas"]
    step, limit = symmetric_scale(list(deltas.values()))
    labelled = {*payload["meta"]["showcase"], facts["own"]["max_abs_year"] if facts["own"] else None}
    count = round(limit / step)
    band = 100 / len(years)
    bars = []
    for position, year in enumerate(years):
        value = deltas.get(year)
        size = 0.0 if value is None else abs(value) / (2 * limit) * 100
        bars.append(
            {
                "year": year,
                "center": round(band * (position + 0.5), 4),
                "width": round(band * 0.6, 4),
                "top": round(50 - size if (value or 0) >= 0 else 50, 4),
                "height": round(size, 4),
                "up": (value or 0) >= 0,
                "missing": value is None,
                "label": signed(value) if value is not None and year in labelled else "",
            }
        )
    return {
        "ticks": [
            {"top": round(50 - 50 * i / count, 4), "label": tick_label(i * step), "zero": i == 0}
            for i in range(count, -count - 1, -1)
        ],
        "bars": bars,
    }
