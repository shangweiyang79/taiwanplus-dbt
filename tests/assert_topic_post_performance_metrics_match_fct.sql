-- v_topic_post_performance 補接的 engaged_views、paid_views 要和主表是同一則貼文：
-- YouTube 逐則比對主表；其他平台付費觀看不能超過總觀看（接錯貼文時會出現）。
select t.platform, t.post_id, t.views, t.engaged_views, t.paid_views,
       f.views as fct_views, f.engaged_views as fct_engaged_views, f.paid_views as fct_paid_views
from {{ ref('v_topic_post_performance') }} t
left join {{ ref('fct_social_post_performance') }} f
  on f.platform = t.platform and f.post_key = t.post_id
where t.is_primary
  and t.has_metrics
  and (
    t.paid_views > t.views
    or (t.platform = 'YouTube' and (
      f.post_key is null
      or t.views is distinct from f.views
      or t.engaged_views is distinct from f.engaged_views
      or t.paid_views is distinct from f.paid_views
    ))
  )
