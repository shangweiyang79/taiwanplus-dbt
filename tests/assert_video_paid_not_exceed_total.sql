-- 影片層版的 assert_paid_not_exceed_total：付費觀看已包含在 views / watch_time_hours 裡，不可能超過總數。
-- 付費互動（paid_engagements）同理，已包含在 engagements 裡。
-- 失敗代表付費被算成「另外加上去」、單位搞錯，或 YouTube 的付費和總數用了不同的分區範圍。
-- 觀看時數留 0.01 小時容差（浮點換算）。
select post_uid, platform, dept_scope, publish_date,
       views, paid_views, watch_time_hours, paid_watch_time_hours, engagements, paid_engagements
from {{ ref('fct_social_post_performance') }}
where paid_views > views
   or paid_watch_time_hours > watch_time_hours + 0.01
   or paid_engagements > engagements
