-- Newsroom YouTube 影片表（每支影片一列，累計指標）：TaiwanPlus News / Livestream / Explained。
-- = video_news_broad 的 dept_scope = 'newsroom'，欄位名稱、順序、型別與原本自己讀 owner 表時相同
-- （下游 social_hub_views.sql、vertical_crosswalk.py、video_program_performance.sql、分類 pipeline 不用改）。
-- 2026-12 起改從 video_news_broad 取，不再自己讀 owner 表：兩者是同一段計算
-- （12-14 實測 5,228 支逐支相同、各欄差異 0），原本每次重建都重複讀一次 owner 表約 3.9 GiB，現在約 10 MB。
-- 所以 workflow 要先跑 refresh_video_news_broad 再跑本 procedure。
-- 原本是 BQ 排程查詢 `yt_video_news_livestream`（台北時間固定時間執行），2026-10 起改由
-- Workflow youtube-owner-chain 在 owner transfer 寫入新資料後呼叫，見 orchestration/README.md。
-- 專案不寫死：沒指定專案的 dataset.table 會解析到 procedure 所在的專案。
CREATE OR REPLACE PROCEDURE `youtube_channel_summary.refresh_video_news_livestream`()
BEGIN
  CREATE OR REPLACE TABLE `youtube_channel_summary.video_news_livestream`
    PARTITION BY DATE(time_published)
  AS
  SELECT
    channel_display_name,
    video_title,
    video_id,
    video_url,
    time_published,
    video_length,
    total_views,
    total_engaged_views,
    total_watch_time_hours,
    -- 自算的加權平均觀看百分比，定義與偏差見 video_news_broad 同名欄位的說明
    avg_view_duration_percentage,
    net_subscribers,
    total_likes,
    total_comments,
    total_shares,
    total_impressions,
    total_ctr
  FROM `youtube_channel_summary.video_news_broad`
  WHERE dept_scope = 'newsroom';
END;
