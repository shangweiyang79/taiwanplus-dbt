-- 一列 = 一支 Newsroom IG reel：影片長度 × 平均觀看秒數 → 平均觀看比例。
-- 快照表是每日累計，取每支 reel 最新那一列（同 stg_instagram__reels）。
-- avg_watch_ratio 是比率，不能 SUM，也不要直接平均；多支 reel 比較用中位數或自己加權。
with latest as (
  select
    regexp_extract(link, r'/reel/([^/?]+)')   as join_key,
    link,
    release_date,
    `Average watche time_s`                   as avg_watch_time_sec,
    `Total Plays`                             as organic_views,
    `View total time_hrs`                     as watch_time_hours,
    reels_skip_rate                           as skip_rate,
    data_date
  from {{ source('instagram', 'News') }}
  where link is not null
  qualify row_number() over (partition by link order by data_date desc) = 1
)

select
  l.join_key,
  l.link,
  l.release_date                                          as published_date,
  d.duration_sec,
  l.avg_watch_time_sec,
  safe_divide(l.avg_watch_time_sec, d.duration_sec)       as avg_watch_ratio,
  l.organic_views,
  l.watch_time_hours,
  l.skip_rate,
  l.data_date                                             as snapshot_date
from latest l
left join {{ ref('stg_instagram__news_reel_duration') }} d using (join_key)
where l.join_key is not null
