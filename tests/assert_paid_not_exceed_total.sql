-- 付費觀看是總觀看的一部分（已包含在 views / watch_time_hours 裡），不可能超過總數。
-- 失敗代表某個來源把付費算成「另外加上去」或單位搞錯（例如 IG 的 views 忘了加上 AD）。
-- 觀看時數比較留 0.01 小時容差（FB／YouTube 的時數是浮點換算）。
select date, dept_scope, platform, content_type, channel_name,
       views, paid_views, watch_time_hours, paid_watch_time_hours
from {{ ref('fct_daily_traffic') }}
where paid_views > views
   or paid_watch_time_hours > watch_time_hours + 0.01
