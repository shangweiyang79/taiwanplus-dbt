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
--   6. YouTube 跨 2026-08-27 比較主題時看 engaged_views（views 當天起放寬）；其他平台是 NULL。
--      paid_views 已含在 views 裡，排除付費 = views - ifnull(paid_views, 0)。NULL = 該平台當時沒有資料，不是 0。
with metrics as (
  select platform, join_key, engaged_views, paid_views
  from {{ ref('int_platform_metrics_unioned') }}
  where dept_scope = 'newsroom'
),

vod_posts as (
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

-- 每個來源只讀一次，不要改成多個 CTE 互相 join：BigQuery 會把 CTE 逐次展開，
-- v_topic_pair_performance 疊上來之後會超過查詢複雜度上限（2026-12-28 實際發生過）。
posts as (
  select *
  from (
    select * from vod_posts
    union all
    select * from vertical_posts where primary_category is not null
  )
  where post_id is not null
  qualify row_number() over (
    partition by platform, post_id
    order by if(post_source = 'vod', 0, 1)
  ) = 1
),

-- 上游兩張相容 view 維持舊欄位，engaged / paid 在這裡補接，join 條件和它們相同：
-- 橫式用 post_map 的 metrics_key，直式的 post_id 就是成效表的鍵。
enriched as (
  select
    p.*,
    m.engaged_views,
    m.paid_views,
    coalesce(t.model_topics, [])          as model_topics
  from posts p
  left join {{ ref('stg_social_hub__post_map') }} pm
    on p.post_source = 'vod' and pm.platform = p.platform and pm.post_id = p.post_id
  left join metrics m
    on m.platform = p.platform
    and m.join_key = if(p.post_source = 'vod', pm.metrics_key, p.post_id)
  left join {{ ref('stg_youtube__video_topics') }} t
    on t.video_id = p.yt_video_id
),

-- 主要主題放第一個，再接模型的主題（扣掉主要主題），最多 3 個
ranked as (
  select
    e.* except (model_topics),
    topic,
    row_number() over (partition by platform, post_id order by pos) as topic_rank
  from enriched e
  cross join unnest(array_concat([e.primary_category], e.model_topics)) as topic with offset as pos
  where pos = 0 or topic != e.primary_category
  qualify topic_rank <= 3
),

with_combo as (
  select *, array_agg(topic) over (partition by platform, post_id) as topics
  from ranked
)

select
  platform,
  post_id,
  topic,
  topic_rank = 1                          as is_primary,
  topic_rank,
  primary_category,
  publish_date,
  title,
  vod_id,
  yt_video_id,
  post_source,
  is_confirmed,
  has_metrics,
  views,
  watch_time_hours,
  engagements,
  engaged_views,
  paid_views,
  -- 依字母排序，所以同一組主題不論誰是主要主題都是同一種組合
  (select string_agg(t, ' + ' order by t) from unnest(topics) as t) as topic_combo,
  array_length(topics)                    as topic_count
from with_combo
