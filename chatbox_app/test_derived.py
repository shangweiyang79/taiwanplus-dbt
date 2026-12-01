"""derived.py 的測試：python test_derived.py（CI 與 Dockerfile 會跑）。"""
from derived import derive, derive_result


def test_q7_platform_total():
    # 2026-12-01 評估 q7：模型把這四個數字加成 120,490,130，正確是 119,990,130
    rows = [{"platform": "Facebook", "views": 59543969.0}, {"platform": "YouTube", "views": 36650516.0},
            {"platform": "Instagram", "views": 20876775.0}, {"platform": "X", "views": 2918870.0}]
    text, values = derive([{"rows": rows, "sql": ""}])
    assert "views=119,990,130" in text
    assert 119990130 in values


def test_null_is_not_zero_and_non_additive_skipped():
    rows = [{"dept_scope": "newsroom", "platform": "X", "views": 100.0, "paid_watch_time_hours": None,
             "engagement_rate": 0.05, "days_with_data": 30.0, "watch_time_minutes": 60.0},
            {"dept_scope": "newsroom", "platform": "Instagram", "views": 300.0, "paid_watch_time_hours": None,
             "engagement_rate": 0.07, "days_with_data": 30.0, "watch_time_minutes": 90.0}]
    lines, _ = derive_result(rows)
    total = lines[0]
    assert "paid_watch_time_hours=無資料" in total      # 全部 NULL → 無資料，不是 0
    assert "engagement_rate" not in total and "days_with_data" not in total  # 比率、天數不加總
    assert "watch_time_minutes=150" in total            # minutes 不會被 min 誤判成不可加總


def test_subtotals_shares_and_month_change():
    rows = [{"year_month": "2026-09", "platform": "YouTube", "views": 1000.0},
            {"year_month": "2026-09", "platform": "Facebook", "views": 3000.0},
            {"year_month": "2026-10", "platform": "YouTube", "views": 1500.0},
            {"year_month": "2026-10", "platform": "Facebook", "views": 2400.0}]
    text = "\n".join(derive_result(rows)[0])
    assert "全部合計（跨平台合計" in text and "views=7,900" in text
    assert "year_month=2026-09：views=4,000\n" in text + "\n"   # 跨平台時不算佔比
    assert "佔" not in text
    assert "platform=YouTube：views=2,500" in text
    assert "platform=YouTube｜2026-09 → 2026-10：views +500（+50.0%）" in text
    assert "platform=Facebook｜2026-09 → 2026-10：views -600（-20.0%）" in text


def test_share_only_within_one_platform():
    rows = [{"year_month": "2026-11", "channel_name": c, "platform": "YouTube", "views": v}
            for c, v in (("TaiwanPlus News", 300.0), ("TaiwanPlus Explains", 100.0))]
    rows += [{"year_month": "2026-10", "channel_name": c, "platform": "YouTube", "views": v}
             for c, v in (("TaiwanPlus News", 200.0), ("TaiwanPlus Explains", 100.0))]
    text = "\n".join(derive_result(rows)[0])
    assert "全部合計：views=700" in text                     # 單一平台不加跨平台標註
    assert "channel_name=TaiwanPlus News：views=500（views 佔 71.4%）" in text


def test_titles_are_not_dimensions():
    rows = [{"platform": "YouTube", "platform_title": f"A very long video title number {i} about Taiwan",
             "link": f"https://youtu.be/{i}", "views": float(i * 100)} for i in range(1, 6)]
    text = "\n".join(derive_result(rows)[0])
    assert "platform_title" not in text and "link" not in text
    assert "全部合計：views=1,500" in text


def test_q1_shape_keeps_platform_dimension():
    # agg_news_dept_daily_traffic_monthly 的典型結果：source_method、is_current_month 不能擠掉 platform
    rows = []
    for ym in ("2026-09", "2026-10"):
        for scope in ("newsroom", "talks"):
            for p in ("YouTube", "Instagram"):
                rows.append({"year_month": ym, "month_start": ym + "-01", "dept_scope": scope, "platform": p,
                             "views": 10.0, "days_with_data": 30.0, "source_method": "api",
                             "is_current_month": False})
    text = "\n".join(derive_result(rows)[0])
    assert "依 dept_scope、platform" in text and "source_method" not in text and "is_current_month" not in text
    assert "全部合計（跨平台合計" in text and "views=80" in text


def test_single_row_has_no_derived():
    assert derive([{"rows": [{"platform": "YouTube", "views": 1.0}], "sql": ""}]) == ("", set())


def test_unmatched_numbers_accepts_derived_total():
    from narrator import unmatched_numbers
    rows = [{"platform": "Facebook", "views": 59543969.0}, {"platform": "YouTube", "views": 36650516.0},
            {"platform": "Instagram", "views": 20876775.0}, {"platform": "X", "views": 2918870.0}]
    res = [{"rows": rows, "sql": ""}]
    assert unmatched_numbers("合計 119,990,130", res) == []
    assert unmatched_numbers("合計 120,490,130", res) == [120490130]
    # 月減寫成負數、小數四捨五入都算對得上（2026-12-01 第二次評估的誤報）
    res = [{"rows": [{"year_month": "2026-10", "views": 2716968.0, "watch_time_hours": 6708.75},
                     {"year_month": "2026-11", "views": 1931696.0, "watch_time_hours": 6000.0}], "sql": ""}]
    assert unmatched_numbers("11 月 1,931,696 次（月減 -785,272 次）；時數約 6,709 小時", res) == []
    assert unmatched_numbers("月減 -785,000 次", res) == [785000]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
