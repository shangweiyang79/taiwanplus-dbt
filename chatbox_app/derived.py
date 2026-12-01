"""由程式算好推算值（合計、小計、佔比、與上一期的變化），交給撰寫模型照抄。

為什麼（2026-12-01 評估 q7）：撰寫模型自己加總四平台觀看數，把 119,990,130 寫成 120,490,130。
語言模型是逐字預測數字、不是真的做加法，多位數進位很容易錯一位，而且每次跑結果不同。
所以合計、佔比、月增率這類推算值一律由這裡計算，prompt 規定模型只能照抄、不可自己算。

規則：
- 維度欄 = 非數字欄（platform、dept_scope、year_month…），加上年份欄（year、publish_year）。
  每列都不同的長文字欄（標題、連結、caption）不當維度。
- 只加總「可加總」的欄位；比率、平均、中位數、最大值、天數、佔比、成長率這類欄位不加。
- NULL 不當 0：同一組全部是 NULL 時，合計也是「無資料」。
- 依維度的每種組合（去掉部分維度）算小計，以及全部合計；有時間維度時另算與上一期的變化。
"""
import itertools
import math
import re

TIME_DIMS = ("year_month", "month_start", "date", "publish_date", "year", "publish_year")
# 不可加總的數字欄：欄名依底線切開後，任一段是這些詞就不加總（例如 engagement_rate、days_with_data、
# max_views_per_post、paid_share）。用整段比對，避免 watch_time_minutes 被 min 誤判。
NON_ADDITIVE_TOKENS = {
    "rate", "ratio", "share", "pct", "percent", "avg", "average", "mean", "median", "max", "min",
    "ctr", "growth", "mom", "yoy", "change", "diff", "days", "skip", "retention", "index", "rank",
    "year", "month",
}


_METRIC_LIKE = re.compile(r"views|hours|time|engagement|impression|count|plays|reach|interactions", re.IGNORECASE)


def _non_additive(col):
    return any(t in NON_ADDITIVE_TOKENS for t in col.lower().split("_"))
PREFERRED_DIMS = ["year_month", "month_start", "date", "year", "publish_year", "dept_scope", "platform",
                  "channel_name", "content_type", "publish_date"]
MAX_DIMS = 3         # 超過就只取前幾個（低基數優先），避免組合爆炸
MAX_LINES = 120       # 推算值太多時截斷，避免 prompt 過長


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return None if isinstance(v, float) and math.isnan(v) else float(v)
    return None


def fmt(x, pct=False):
    if x is None:
        return "無資料"
    if pct:
        return f"{x * 100:+.1f}%" if pct == "change" else f"{x * 100:.1f}%"
    if float(x).is_integer():
        return f"{int(x):,}"
    return f"{x:,.2f}"


def _columns(rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    all_null = [k for k in keys if all(r.get(k) is None for r in rows)]
    numeric = [k for k in keys if k not in all_null
               and all(r.get(k) is None or _num(r.get(k)) is not None for r in rows)]
    # 整欄都是 NULL：像指標的欄（例如 IG 的 paid_watch_time_hours）要列成「無資料」，其他（channel_name 等）忽略
    numeric += [k for k in all_null if _METRIC_LIKE.search(k)]
    year_like = [k for k in numeric if k in ("year", "publish_year")]
    measures = [k for k in keys if k in numeric and k not in year_like and not _non_additive(k)]
    dims = [k for k in keys if (k not in numeric and k not in all_null) or k in year_like]
    # 每列都不同的長文字（標題、連結）不是分組維度
    n = len(rows)
    dims = [d for d in dims
            if not (n > 1 and len({str(r.get(d)) for r in rows}) == n
                    and max(len(str(r.get(d) or "")) for r in rows) > 30)]
    # 說明性欄位（算法、旗標、文字）不是分組維度
    dims = [d for d in dims if not re.search(r"title|caption|link|url|uid|key|sql|method|^is_|^has_|thumbnail",
                                             d, re.IGNORECASE)]
    # 分組結果完全相同的維度只留一個（例如 year_month 與 month_start 一對一）
    kept, seen = [], set()
    for d in sorted(dims, key=lambda d: PREFERRED_DIMS.index(d) if d in PREFERRED_DIMS else len(PREFERRED_DIMS)):
        part = frozenset(frozenset(i for i, r in enumerate(rows) if str(r.get(d)) == v)
                         for v in {str(r.get(d)) for r in rows})
        if part not in seen:
            kept.append(d)
            seen.add(part)
    dims = [d for d in dims if d in kept]
    if len(dims) > MAX_DIMS:
        # 常用維度優先（時間 → 單位 → 平台 → 頻道 → 內容類型），其他依基數由低到高
        def order(d):
            return (PREFERRED_DIMS.index(d) if d in PREFERRED_DIMS else len(PREFERRED_DIMS),
                    len({str(r.get(d)) for r in rows}))
        dims = sorted(dims, key=order)[:MAX_DIMS]
    return dims, measures


def _sum(rows, col):
    vals = [_num(r.get(col)) for r in rows]
    vals = [v for v in vals if v is not None]
    return math.fsum(vals) if vals else None


def _label(dims, key):
    return "｜".join(f"{d}={k}" for d, k in zip(dims, key)) if dims else "全部"


def derive_result(rows):
    """回傳 (lines, values)：給模型看的推算值文字、以及所有推算出的數字（供數字核對）。"""
    lines, values = [], set()
    if len(rows) < 2:
        return lines, values
    dims, measures = _columns(rows)
    if not measures:
        return lines, values

    def add(v):
        if v is not None:
            values.add(round(v, 2))

    # 全部合計。跨平台時標註：各平台門檻不同，只在使用者問「總共多少」時引用，不可當結論開頭
    multi_platform = len({r.get("platform") for r in rows if r.get("platform")}) > 1
    note = "（跨平台合計：只在使用者問總數時引用，並註明只能看量級）" if multi_platform else ""
    grand = {m: _sum(rows, m) for m in measures}
    lines.append(f"全部合計{note}：" + "，".join(f"{m}={fmt(grand[m])}" for m in measures))
    for v in grand.values():
        add(v)

    # 小計：去掉部分維度（保留 1 ～ len(dims)-1 個維度）
    for size in range(len(dims) - 1, 0, -1):
        for keep in itertools.combinations(dims, size):
            groups = {}
            for r in rows:
                groups.setdefault(tuple(str(r.get(d)) for d in keep), []).append(r)
            if len(groups) == len(rows) or len(groups) < 2:
                continue  # 沒有合併到任何列，或只剩一組（= 全部合計）
            lines.append(f"小計（依 {'、'.join(keep)}）：")
            for key in sorted(groups):
                sums = {m: _sum(groups[key], m) for m in measures}
                for v in sums.values():
                    add(v)
                share = ""
                # 單一維度時附上佔全部合計的比例。結果跨平台時不算：各平台門檻不同，
                # 「FB 佔 50%」「Newsroom 佔 85%」都等於拿絕對值比平台（2026-12-01 q10 評估踩到）
                if len(keep) == 1 and not multi_platform:
                    shares = [f"{m} 佔 {fmt(sums[m] / grand[m], pct=True)}"
                              for m in measures if sums[m] is not None and grand[m]]
                    share = f"（{'；'.join(shares)}）" if shares else ""
                lines.append(f"  {_label(keep, key)}：" + "，".join(f"{m}={fmt(sums[m])}" for m in measures) + share)

    # 與上一期的變化：時間維度 + 其他維度相同的列，依時間排序相鄰比較
    tdim = next((d for d in dims if d in TIME_DIMS), None)
    if tdim:
        others = [d for d in dims if d != tdim]
        series = {}
        for r in rows:
            series.setdefault(tuple(str(r.get(d)) for d in others), []).append(r)
        change_lines = []
        for key in sorted(series):
            pts = sorted(series[key], key=lambda r: str(r.get(tdim)))
            for prev, cur in zip(pts, pts[1:]):
                parts = []
                for m in measures:
                    a, b = _num(prev.get(m)), _num(cur.get(m))
                    if a is None or b is None:
                        continue
                    add(b - a)
                    pct = fmt((b - a) / a, pct="change") if a else "無法計算（上期為 0）"
                    parts.append(f"{m} {fmt(b - a) if b - a < 0 else '+' + fmt(b - a)}（{pct}）")
                if parts:
                    change_lines.append(f"  {_label(others, key)}｜{prev.get(tdim)} → {cur.get(tdim)}：" + "，".join(parts))
        if change_lines:
            lines.append(f"與上一期的變化（依 {tdim}）：")
            lines += change_lines

    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES] + ["（推算值太多，以下省略；需要時只引用上面列出的）"]
    return lines, values


def derive(results):
    """整次回答的推算值文字（給 prompt）與數字集合（給數字核對）。"""
    blocks, values = [], set()
    for i, r in enumerate(res for res in results if res.get("rows")):
        lines, vals = derive_result(r["rows"])
        values |= vals
        if lines:
            blocks.append(f"[查詢 {i + 1}]\n" + "\n".join(lines))
    return "\n\n".join(blocks), values
