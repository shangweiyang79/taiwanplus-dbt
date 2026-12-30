{{ config(severity='warn') }}

-- FB 追蹤總數的日差應該等於 new_follows − unfollows。只看最近 60 天：每天重抓 90 天，這段是同一個版本。
-- 美西冬令時間開始那天總數會停一天、隔天補上（2 天不相等），所以超過 3 天才警告。
-- 大量不相等代表日期標錯、Meta 改了定義，或每日重抓的範圍被改短。
with d as (
  select
    date,
    followers - lag(followers) over (order by date)       as total_diff,
    date_diff(date, lag(date) over (order by date), day)  as gap_days,
    new_follows - unfollows                               as net
  from {{ source('facebook', 'fb_news_followers_daily') }}
)

select date, total_diff, net
from d
where date >= date_sub(current_date('America/Los_Angeles'), interval 60 day)
  and (gap_days != 1 or total_diff != net)
qualify count(*) over () > 3
