{{ config(severity='warn') }}

-- IG 每日結束時的總數（active_followers）和前一天相減，應該等於當天 new_follows − unfollows
-- （2026-07-07～12-27 每天都完全相等）。
-- 大量不相等代表兩個指標的日期錯開了（IG 時間序列的 end_time 是當天的開始，不是結束），或 Meta 改了定義。
with d as (
  select
    date,
    active_followers - lag(active_followers) over (order by date)   as total_diff,
    date_diff(date, lag(date) over (order by date), day)            as gap_days,
    new_follows - unfollows                                         as net
  from {{ source('instagram', 'ig_news_followers_daily') }}
)

select *
from d
where gap_days = 1
  and abs(total_diff - net) > 5
