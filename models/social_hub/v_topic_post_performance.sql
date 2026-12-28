-- 一列 = 一則貼文 × 一個主題（只有 Newsroom）：回答「談到軍事的貼文表現如何」，不只看主要主題。
--
-- 必讀：
--   1. 一則貼文會出現 1–3 列。主題之間不能相加，佔比合計會超過 100%；
--      總計請加 WHERE is_primary（每則貼文剛好一列），或直接用 v_vod_social_performance。
--   2. 母體是有主要主題的貼文：橫式走 post_map（含 X），直式走 vertical_crosswalk（推論的關聯，
--      只想看實測記錄時加 WHERE is_confirmed）。同一則兩邊都有時只留橫式那筆。
--   3. 日期：橫式是 vod_id 的發布日，直式是 YouTube Short 的發布日（台北時間）。
--   4. 主題名稱統一用 Tech and Business；Shorts 活頁簿寫的 Business and Economy 是同一類。
--   5. 各平台「觀看」定義不同，跨平台只能看量級。
with vod_posts as (
  select
    p.platform,
    p.post_id,
    p.vod_id,
    c.video_id                            as yt_video_id,
    p.publish_date,
    p.title,
    c.new_category                        as primary_category,
    p.views,
    p.watch_time_hours,
    p.engagements,
    p.has_metrics,
    true                                  as is_confirmed,
    'vod'                                 as post_source
  from {{ ref('v_vod_social_performance') }} p
  join {{ ref('vod_category') }} c using (vod_id)
),

vertical_posts as (
  select
    v.platform,
    v.post_id,
    v.vod_id,
    v.yt_video_id,
    v.video_publish_date                  as publish_date,
    v.video_title                         as title,
    -- 活頁簿（可能人工修正過）優先；還沒貼回活頁簿的當月 Shorts 用雲端分類
    coalesce(
      if(v.new_category = 'Business and Economy', 'Tech and Business', v.new_category),
      t.new_category
    )                                     as primary_category,
    v.views,
    v.watch_time_hours,
    v.engagements,
    v.has_metrics,
    v.is_confirmed,
    'vertical'                            as post_source
  from {{ ref('v_vertical_category_performance') }} v
  left join {{ ref('stg_youtube__video_topics') }} t
    on t.video_id = v.yt_video_id
),

posts as (
  select * from vod_posts
  union all
  select v.*
  from vertical_posts v
  left join vod_posts h using (platform, post_id)
  where h.post_id is null
    and v.primary_category is not null
),

related as (
  select
    p.platform,
    p.post_id,
    topic,
    1 + row_number() over (partition by p.platform, p.post_id order by pos) as topic_rank
  from posts p
  join {{ ref('stg_youtube__video_topics') }} t
    on t.video_id = p.yt_video_id
  cross join unnest(t.model_topics) as topic with offset as pos
  where topic != p.primary_category
),

post_topics as (
  select platform, post_id, primary_category as topic, 1 as topic_rank from posts
  union all
  select platform, post_id, topic, topic_rank from related where topic_rank <= 3
)

select
  p.platform,
  p.post_id,
  x.topic,
  x.topic_rank = 1                        as is_primary,
  x.topic_rank,
  p.primary_category,
  p.publish_date,
  p.title,
  p.vod_id,
  p.yt_video_id,
  p.post_source,
  p.is_confirmed,
  p.has_metrics,
  p.views,
  p.watch_time_hours,
  p.engagements
from posts p
join post_topics x using (platform, post_id)
