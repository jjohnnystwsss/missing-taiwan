"""主圖的靜態 SVG，給 README 與文件用。與研究頁讀同一份資料。"""

from __future__ import annotations

import math
from html import escape

INK, MUTED, HAIRLINE, ACCENT = "#20262e", "#5b6470", "#d9dee4", "#a01f63"

FONTS = "'PingFang TC','Noto Sans TC','Microsoft JhengHei',sans-serif"


def nice_step(limit: float) -> float:
    """讓半邊大約有三條格線的整齊間距。"""
    raw = limit / 3
    magnitude = 10 ** math.floor(math.log10(raw))
    return next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)


def deltas_svg(payload: dict, facts: dict) -> str:
    meta = payload["meta"]
    years, deltas = meta["years"], facts["deltas"]
    width, height = 880, 430
    left, right, top, bottom = 62, 20, 92, 62
    peak = max((abs(v) for v in deltas.values()), default=1.0) or 1.0
    step = nice_step(peak * 1.1)
    limit = step * math.ceil(peak * 1.12 / step)
    plot = height - top - bottom
    band = (width - left - right) / len(years)
    bar = min(24.0, band * 0.6)

    def y(value: float) -> float:
        return top + plot * (limit - value) / (2 * limit)

    source = payload["sources"][meta["primary"]]
    mark = "合成測試資料　" if meta["synthetic"] else ""
    title = f"{mark}加入{facts['target_zh']}後，{facts['n']} 個經濟體的平均成長率差多少"
    subtitle = (
        f"全部 {facts['n']} 個的等權平均 − 拿掉{facts['target_zh']}後 {facts['n'] - 1} 個的平均，百分點"
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{escape(title)}" font-family="{FONTS}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{left}" y="34" font-size="20" font-weight="600" fill="{INK}">{escape(title)}</text>',
        f'<text x="{left}" y="60" font-size="14" fill="{MUTED}">{escape(subtitle)}</text>',
    ]
    ticks = round(limit / step)
    for index in range(-ticks, ticks + 1):
        value = index * step
        color = INK if index == 0 else HAIRLINE
        label = "0" if index == 0 else f"{value:+g}".replace("-", "−")
        at = y(value)
        parts.append(
            f'<line x1="{left}" x2="{width - right}" y1="{at:.1f}" y2="{at:.1f}" stroke="{color}"/>'
            f'<text x="{left - 8}" y="{at + 4:.1f}" text-anchor="end" font-size="12" '
            f'fill="{MUTED}">{label}</text>'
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
                f'fill="{MUTED}">缺</text>'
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
            text = f"{value:+.3f}".replace("-", "−")
            offset = -7 if value >= 0 else 17
            parts.append(
                f'<text x="{center:.1f}" y="{end + offset:.1f}" text-anchor="middle" font-size="13" '
                f'font-weight="600" fill="{INK}">{text}</text>'
            )
    note = (
        f"樣本：{meta['sample_label']}。資料：{source['title']}，{source['license']['name']}。"
        "描述統計，非因果推論。"
    )
    parts.append(
        f'<text x="{left}" y="{height - 14}" font-size="12" fill="{MUTED}">{escape(note)}</text></svg>'
    )
    return "\n".join(parts) + "\n"
