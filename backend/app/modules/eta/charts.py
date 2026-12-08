"""SVG charts for the ETA evaluation (docs/research/eta-evaluation.md). No plotting dependency.

Static light-surface figures for the report; every point carries a <title> so a browser shows its value.
Colours: the first three categorical slots of the dataviz reference palette (validated all-pairs).
"""
from bisect import bisect_right
from html import escape
from math import ceil, log10

COLORS = {"schedule": "#257de0", "history": "#f47230", "full": "#00b894"}
NAMES = {"schedule": "schedule（表定）", "history": "history（歷史平均）", "full": "full（再加今天遲到修正）"}
INK, INK_2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = 'system-ui, "Segoe UI", "Microsoft JhengHei", sans-serif'
WIDTH, LEFT, RIGHT, GAP = 960, 56, 24, 48


def _keys(result) -> tuple[list[str], list[int]]:
    names = list(dict.fromkeys(k[0] for k in result.scores))
    return names, sorted({k[1] for k in result.scores})


def _nice_max(v: float) -> tuple[float, float]:
    """Axis top and tick step: about four ticks of 1, 2, 2.5 or 5 x 10^k."""
    if v <= 0:
        return 1.0, 0.25
    raw = v / 4
    base = 10 ** int(log10(raw) // 1)
    step = next(m * base for m in (1, 2, 2.5, 5, 10) if m * base >= raw)
    return ceil(v / step) * step, step


def _text(x, y, s, size=12, fill=INK_2, anchor="start", weight=400) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def _svg(height: int, title: str, subtitle: str, names: list[str], body: list[str]) -> str:
    legend, x = [], LEFT
    for n in names:
        legend.append(f'<line x1="{x}" y1="66" x2="{x + 18}" y2="66" stroke="{COLORS[n]}" stroke-width="2" '
                      'stroke-linecap="round"/>')
        legend.append(_text(x + 24, 70, NAMES[n], fill=INK))
        x += 24 + 13 * len(NAMES[n]) + 24
    head = [f'<rect width="{WIDTH}" height="{height}" fill="{SURFACE}"/>',
            _text(LEFT, 26, title, size=16, fill=INK, weight=600), _text(LEFT, 46, subtitle)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
            f'viewBox="0 0 {WIDTH} {height}" font-family=\'{FONT}\' role="img" aria-label="{escape(title)}">\n'
            f'<title>{escape(title)}</title>\n' + "\n".join(head + legend + body) + "\n</svg>\n")


def _panel(x0, top, w, h, x_max, x_ticks, y_max, y_step, y_fmt, y_labels=True) -> tuple[list[str], callable]:
    """Gridlines, baseline and tick labels; returns the parts and a (x, y) -> (px, py) mapper."""
    def at(x, y):
        return x0 + w * x / x_max, top + h - h * y / y_max

    parts = []
    y = 0.0
    while y <= y_max + 1e-9:
        _, py = at(0, y)
        parts.append(f'<line x1="{x0}" y1="{py:.1f}" x2="{x0 + w:.1f}" y2="{py:.1f}" '
                     f'stroke="{GRID if y else AXIS}" stroke-width="1"/>')
        if y_labels:
            parts.append(_text(x0 - 8, py + 4, y_fmt(y), size=11, anchor="end"))
        y += y_step
    for t in x_ticks:
        px, _ = at(t, 0)
        parts.append(_text(px, top + h + 18, str(t), size=11, anchor="middle"))
    return parts, at


def error_cdf_svg(result) -> str:
    """Share of questions whose |eta - actual| is within x minutes, one panel per lead (common subset)."""
    names, leads = _keys(result)
    top, h = 104, 220
    w = (WIDTH - LEFT - RIGHT - GAP * (len(leads) - 1)) / len(leads)
    body = []
    for j, lead in enumerate(leads):
        x0 = LEFT + j * (w + GAP)
        n = len(result.errors[(names[0], lead)])
        body.append(_text(x0, top - 12, f"提前 {lead} 分鐘問（{n:,} 題）", size=13, fill=INK, weight=600))
        parts, at = _panel(x0, top, w, h, 60, (0, 15, 30, 45, 60), 100, 25, lambda v: f"{v:.0f}%", j == 0)
        body += parts
        for name in names:
            errs = sorted(abs(e) for e in result.errors[(name, lead)])
            pts = []
            for k in range(121):
                x = k / 2
                share = 100 * bisect_right(errs, x) / len(errs) if errs else 0
                pts.append("{:.1f},{:.1f}".format(*at(x, share)))
            within10 = 100 * bisect_right(errs, 10) / len(errs) if errs else 0
            body.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{COLORS[name]}" stroke-width="2" '
                        f'stroke-linejoin="round"><title>{escape(NAMES[name])}：10 分鐘內 {within10:.1f}%</title>'
                        '</polyline>')
    body.append(_text(WIDTH / 2, top + h + 40, "誤差絕對值 |預估 − 實際|（分鐘）；越快到 100% 越好", anchor="middle"))
    return _svg(top + h + 56, "ETA 誤差分布：幾成的題目誤差在 x 分鐘內",
                "測試段、三種方法都答得出來的共同題目；每題只用問題時間以前的資料", names, body)


def by_lead_svg(result) -> str:
    """MAE (common subset) and false 'passed' rate against how early the question is asked."""
    names, leads = _keys(result)
    top, h = 116, 200
    w = (WIDTH - LEFT - RIGHT - GAP - 16) / 2
    panels = [
        ("平均誤差 MAE（分鐘，共同題目）", lambda n, l: result.common[(n, l)].mae_min or 0, lambda v: f"{v:g}", "分"),
        ("誤判「已經過了」的比例（各方法全部題目）",
         lambda n, l: 100 * result.scores[(n, l)].false_passed / max(result.scores[(n, l)].asked, 1),
         lambda v: f"{v:g}%", "%"),
    ]
    body = []
    for j, (title, value, fmt, unit) in enumerate(panels):
        x0 = LEFT + j * (w + GAP + 16)
        y_max, step = _nice_max(max(value(n, l) for n in names for l in leads))
        body.append(_text(x0, top - 12, title, size=13, fill=INK, weight=600))
        parts, at = _panel(x0, top, w, h, 65, leads, y_max, step, fmt)
        body += parts
        for name in names:
            pts = [at(l, value(name, l)) for l in leads]
            body.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" '
                        f'stroke="{COLORS[name]}" stroke-width="2" stroke-linejoin="round"/>')
            for l, (x, y) in zip(leads, pts):
                body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{COLORS[name]}" stroke="{SURFACE}" '
                            f'stroke-width="2"><title>{escape(NAMES[name])}，提前 {l} 分：'
                            f'{value(name, l):.2f} {unit}</title></circle>')
    body.append(_text(WIDTH / 2, top + h + 40, "提前幾分鐘問（分鐘）", anchor="middle"))
    return _svg(top + h + 56, "提前越久問，ETA 準不準？", "測試段；點上滑鼠可看數字", names, body)
