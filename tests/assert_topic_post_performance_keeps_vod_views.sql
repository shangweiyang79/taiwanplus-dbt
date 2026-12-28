-- v_topic_post_performance 的 is_primary 列要剛好等於 v_vod_social_performance 有分類的貼文：
-- 貼文數與觀看數都不能多、不能少。
with topic_view as (
  select count(*) as posts, sum(views) as views
  from {{ ref('v_topic_post_performance') }}
  where is_primary and post_source = 'vod'
),
source_view as (
  select count(*) as posts, sum(views) as views
  from {{ ref('v_vod_social_performance') }}
  where new_category is not null
)
select t.posts, s.posts as source_posts, t.views, s.views as source_views
from topic_view t cross join source_view s
where t.posts != s.posts or ifnull(t.views, 0) != ifnull(s.views, 0)
