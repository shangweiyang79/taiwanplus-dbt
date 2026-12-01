-- 一列 = 日，Newsroom FB 粉專的每日流量。
-- page_video_views 是 3 秒觀看，含付費（page_video_views_paid 另列）。
-- 付費觀看時數：粉專層級沒有對應指標（page_video_view_time 不分付費／自然），所以是 NULL；
-- 每支影片的付費時數在影片層 TaiwanPlus_news_videos.hours_viewed_paid。
-- page_video_view_time 實測推斷單位為分鐘（2026-09 平均每次約 25 秒，總時數與影片層同量級），換算成小時。
select
  date,
  'newsroom'                                        as dept_scope,
  'Facebook'                                        as platform,
  'video'                                           as content_type,
  page_video_views                                  as views,
  page_video_views_paid                             as paid_views,
  cast(null as int64)                               as engaged_views,
  page_video_view_time / 60                         as watch_time_hours,
  cast(null as float64)                             as paid_watch_time_hours,
  'facebook_insights'                               as source_method,
  cast(null as string)                              as channel_name    -- 只有 YouTube 分頻道
from {{ source('facebook', 'TaiwanPlus_news') }}
