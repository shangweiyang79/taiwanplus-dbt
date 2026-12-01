-- 雙週報：有付費（廣告）流量的 YouTube 影片清單。
-- 數字是發布到今天的累計值（影片層口徑），付費已包含在 views / watch_time_hours 裡。
-- 只涵蓋 2026-01-01 起發布的影片。看不出付費發生在哪一天；要看某期間的付費總量請用每日流量 fct_daily_traffic.paid_views。
--
-- 用法：dbt compile -s yt_paid_videos 後到 target/compiled 取 SQL，或直接把 ref 換成
--   `ivory-airfoil-418408.news_dept_social.fct_social_post_performance` 在 BQ 跑。
-- 要限定發布日區間時改下面的 publish_date 條件。
select
  dept_scope,
  channel_name,
  publish_date,
  platform_title,
  orientation,
  views,
  paid_views,
  round(safe_divide(paid_views, views), 4)              as paid_share,
  round(watch_time_hours, 1)                            as watch_time_hours,
  round(paid_watch_time_hours, 1)                       as paid_watch_time_hours,
  round(safe_divide(paid_watch_time_hours, watch_time_hours), 4) as paid_hours_share,
  link
from {{ ref('fct_social_post_performance') }}
where platform = 'YouTube'
  and paid_views > 0
  and publish_date >= '2026-01-01'
order by paid_views desc
