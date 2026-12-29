{{ config(severity='warn') }}

-- YouTube 訂閱數推算值應該和公開顯示的概數（無條件捨去到三位有效數字）相差不到一個進位單位。
-- 出現在這裡代表推算偏掉了：從 YouTube Studio 重抄一次精確值，新增一列到 channel_subscriber_anchors。
with checked as (
  select
    account_day_key, account_name, date, followers, followers_rounded,
    pow(10, greatest(length(cast(followers_rounded as string)) - 3, 0)) as rounding_unit
  from {{ ref('fct_account_followers_daily') }}
  where platform = 'YouTube' and followers is not null and followers_rounded is not null
)

select *
from checked
-- 推算值應落在 [概數, 概數 + 單位)，兩端各放寬一個單位（概數的更新時間和日界線不同）
where followers < followers_rounded - rounding_unit
   or followers >= followers_rounded + 2 * rounding_unit
