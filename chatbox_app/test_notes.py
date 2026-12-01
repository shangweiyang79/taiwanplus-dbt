"""notes.py 的測試：python -m pytest chatbox_app/test_notes.py（或直接 python chatbox_app/test_notes.py）。"""
import datetime as dt

from notes import build_notes, route_mode, scope_line, unsaid

TODAY = dt.date(2026, 10, 15)


def test_route_mode_eval_questions():
    # 題庫中需要判斷的題目要走 THINKING
    for q in ["新聞部近期社群成效如何？", "新聞部哪個平台表現最好？", "為什麼 Talks 9 月表現變好？",
              "新聞部 YouTube 9 月的觀看數比 7 月成長很多，是真的成長嗎？", "Connected 最近在 IG 的表現怎麼樣？",
              "Why did Talks perform better in September?"]:
        assert route_mode(q), q
    # 單純查數走 FAST
    for q in ["Newsroom 上個月 YouTube 的觀看數是多少？", "Talks 今年 IG 的互動率是多少？",
              "上個月 Newsroom 在 YouTube 觀看數最高的 5 支影片是哪些？", "How many YouTube views did Newsroom get last month?"]:
        assert not route_mode(q), q


def test_youtube_crossing_break():
    res = [{"rows": [{"year_month": "2026-07", "platform": "YouTube"}, {"year_month": "2026-09", "platform": "YouTube"}],
            "sql": "FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly`"}]
    notes = build_notes(res, TODAY)
    assert any("跨過 2026-08-27" in n for n in notes)
    assert not any("各平台觀看門檻" in n for n in notes)  # 只有一個平台


def test_ig_old_method_and_multi_platform():
    res = [{"rows": [{"year_month": "2026-05", "platform": "Instagram", "dept_scope": "newsroom"},
                     {"year_month": "2026-05", "platform": "Facebook", "dept_scope": "newsroom"}],
            "sql": "FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly` WHERE year_month = '2026-05'"}]
    notes = build_notes(res, TODAY)
    assert any("2026-06-01" in n for n in notes)
    assert any("各平台觀看門檻" in n for n in notes)
    assert not any("Connected" in n for n in notes)  # 只有 newsroom
    assert not any("YouTube 自" in n for n in notes)


def test_connected_ig_collection_paused():
    # Connected IG 2026-09-29 起暫停收集每日流量：提醒要說是「沒有資料」，回答只講停更時仍要補
    res = [{"rows": [{"year_month": "2026-08", "platform": "Instagram", "dept_scope": "connected"}],
            "sql": "FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly` WHERE dept_scope = 'connected'"}]
    notes = build_notes(res, TODAY)
    assert any("2026-09-29" in n and "不是 0" in n for n in notes)
    assert any(n.startswith("Connected 的 IG") for n in unsaid(notes, "Connected 的 IG 已停更。"))
    assert not any(n.startswith("Connected 的 IG") for n in unsaid(notes, "9/29 起暫停收集每日流量。"))


def test_current_month_and_scope_line():
    res = [{"rows": [{"date": "2026-10-03", "platform": "X", "dept_scope": "newsroom"}],
            "sql": "SELECT * FROM `p.news_dept_social.fct_daily_traffic` WHERE dept_scope = 'newsroom' AND platform = 'X'"}]
    assert any("本月" in n for n in build_notes(res, TODAY))
    line = scope_line(res)
    assert line.startswith("查詢範圍：Newsroom｜X｜每日流量")
    assert "fct_daily_traffic" in line


def test_scope_line_all_units_video_layer():
    res = [{"rows": [{"publish_date": "2026-09-01", "dept_scope": "talks"}, {"publish_date": "2026-09-20", "dept_scope": "newsroom"},
                     {"publish_date": "2026-09-21", "dept_scope": "connected"}],
            "sql": "FROM `p.news_dept_social.fct_social_post_performance`"}]
    assert scope_line(res).startswith("查詢範圍：新聞部（Newsroom + Talks + Connected）｜影片層")


def test_top_videos_period_is_whole_month():
    # 使用者回報：上個月前 5 支影片的查詢範圍顯示 9/1～9/21，應為整個 9 月
    res = [{"rows": [{"publish_date": "2026-09-01", "views": 51234.0}, {"publish_date": "2026-09-21", "views": 40123.0}],
            "sql": "FROM `p.news_dept_social.fct_social_post_performance` WHERE dept_scope = 'newsroom' AND platform = 'YouTube'"}]
    assert "2026-09-01 ～ 2026-09-30" in scope_line(res)


def test_period_from_sql_literals_and_unsaid():
    # 實測：SQL 用 WHERE year_month = '2026-05' 篩，結果沒有日期欄位
    res = [{"rows": [], "sql": "SELECT platform, views FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly` "
                                "WHERE year_month = '2026-05'"},
           {"rows": [{"platform": "Instagram", "dept_scope": "newsroom", "views": 1.0},
                     {"platform": "YouTube", "dept_scope": "talks", "views": 2.0}], "sql": ""}]
    notes = build_notes(res, TODAY)
    assert any("2026-06-01" in n for n in notes)
    assert not any("YouTube 自" in n for n in notes)  # 5 月在 8/27 之前
    answer = "各平台計算門檻與受眾不同，分開列出。"
    left = unsaid(notes, answer)
    assert not any(n.startswith("各平台觀看門檻") for n in left)
    assert any("2026-06-01" in n for n in left)


def test_video_layer_coverage_before_2026():
    # 2025 vs 2026 的影片層跨平台比較：2026 年以前只有 IG 和 FB
    res = [{"rows": [{"year_month": "2025-09", "platform": "Facebook"}, {"year_month": "2026-09", "platform": "YouTube"}],
            "sql": "FROM `p.news_dept_social.agg_news_dept_social_monthly`"}]
    notes = build_notes(res, TODAY)
    assert any(n.startswith("影片層各平台起始日") for n in notes)
    assert unsaid(notes, "注意 2026 年以前只有 IG 和 FB。") == [n for n in notes if not n.startswith("影片層各平台起始日")]
    # 只查 FB 2025 也要提醒（凍結快照）
    fb_only = [{"rows": [{"publish_date": "2025-06-13", "platform": "Facebook"}],
                "sql": "FROM `p.news_dept_social.fct_social_post_performance`"}]
    assert any(n.startswith("影片層各平台起始日") for n in build_notes(fb_only, TODAY))


def test_period_from_year_columns_and_sql():
    # 實測 2026-11-02：「新聞部 2025 年和 2026 年的影片層觀看數比較」，agent 用 EXTRACT(YEAR ...) IN (2025, 2026)，
    # 結果只有 publish_year（2025.0），原本判斷不出期間，影片層起始日的提醒不會觸發
    by_year = [{"rows": [{"publish_year": 2025.0, "platform": "Facebook"}, {"publish_year": 2026.0, "platform": "YouTube"}],
                "sql": "SELECT EXTRACT(YEAR FROM month_start) AS publish_year FROM `p.news_dept_social.agg_news_dept_social_monthly`"}]
    assert any(n.startswith("影片層各平台起始日") for n in build_notes(by_year, TODAY))
    assert "2025-01-01 ～" in scope_line(by_year)
    # 沒有回傳列時從 SQL 的年份條件推期間
    sql_only = [{"rows": [], "sql": "SELECT platform FROM `p.news_dept_social.fct_social_post_performance` "
                                    "WHERE platform = 'Facebook' AND EXTRACT(YEAR\n   FROM publish_date) = 2025"},
                {"rows": [{"platform": "Facebook", "views": 1.0}], "sql": ""}]
    assert any(n.startswith("影片層各平台起始日") for n in build_notes(sql_only, TODAY))
    # 2026 年內的年份查詢不提醒
    in_2026 = [{"rows": [{"publish_year": 2026.0, "platform": "Facebook"}, {"publish_year": 2026.0, "platform": "YouTube"}],
                "sql": "FROM `p.news_dept_social.agg_news_dept_social_monthly`"}]
    assert not any(n.startswith("影片層各平台起始日") for n in build_notes(in_2026, TODAY))


def test_video_layer_coverage_not_triggered():
    # 每日流量、2026 年內、或只查 IG 都不提醒
    daily = [{"rows": [{"year_month": "2025-09", "platform": "Facebook"}, {"year_month": "2025-09", "platform": "YouTube"}],
              "sql": "FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly`"}]
    in_2026 = [{"rows": [{"year_month": "2026-03", "platform": "Facebook"}, {"year_month": "2026-03", "platform": "YouTube"}],
                "sql": "FROM `p.news_dept_social.agg_news_dept_social_monthly`"}]
    ig_only = [{"rows": [{"year_month": "2024-05", "platform": "Instagram"}],
                "sql": "FROM `p.news_dept_social.agg_news_dept_social_monthly`"}]
    for res in (daily, in_2026, ig_only):
        assert not any(n.startswith("影片層各平台起始日") for n in build_notes(res, TODAY)), res



def test_paid_coverage_note():
    # 用到付費欄位才提醒；期間早於 2026-11-01 且含 IG 時補上 IG 起始日
    res = [{"rows": [{"year_month": "2026-10", "platform": "Instagram", "dept_scope": "newsroom", "paid_views": None}],
            "sql": "SELECT year_month, platform, paid_views FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly`"}]
    notes = build_notes(res, TODAY)
    paid = [n for n in notes if n.startswith("付費觀看已包含")]
    assert paid and "2026-11-01" in paid[0]
    assert unsaid(paid, "付費觀看已包含在總觀看數裡") == []
    # 只有 YouTube、期間在 11 月之後：不提 IG 起始日
    res = [{"rows": [{"year_month": "2026-11", "platform": "YouTube", "paid_watch_time_hours": 12.5}],
            "sql": "SELECT paid_watch_time_hours FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly`"}]
    paid = [n for n in build_notes(res, dt.date(2026, 12, 15)) if n.startswith("付費觀看已包含")]
    assert paid and "2026-11-01" not in paid[0]
    # 沒用到付費欄位：不提醒
    res = [{"rows": [{"year_month": "2026-11", "platform": "YouTube", "views": 1}],
            "sql": "SELECT views FROM `p.news_dept_social.agg_news_dept_daily_traffic_monthly`"}]
    assert not any(n.startswith("付費觀看已包含") for n in build_notes(res, dt.date(2026, 12, 15)))

def test_unmatched_numbers():
    from narrator import unmatched_numbers
    res = [{"rows": [{"views": 2345678.0, "x": 567890}], "sql": ""}]
    assert unmatched_numbers("8 月 2,345,678，9 月 567,890", res) == []
    assert unmatched_numbers("8 月 2,345,123，成長 43.1%，約 1,000 萬", res) == [2345123]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
