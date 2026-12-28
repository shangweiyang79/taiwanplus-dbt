-- 一列 = 一則貼文 × 一個主題 × 一個搭配對象（只有 Newsroom）：回答「同一個主題，搭配什麼比較好」。
-- 搭配對象（companion）有兩種，圖表一定要先用 companion_type 篩選其中一種：
--   topic  同一則貼文的其他主題；沒有其他主題的貼文是「（只有這個主題）」。
--   tag    同一則貼文的 tag（已套同義詞表，大小寫不同的寫法合併成最常見的那種）。
--
-- 必讀：
--   1. 一則貼文會出現很多列，任何加總都沒有意義；只能比中位數、平均和 COUNT_DISTINCT(post_uid)。
--      要總計請用 v_topic_post_performance 加 WHERE is_primary。
--   2. A × B 和 B × A 都會出現，所以圖表選定一個 topic 後就能列出它的全部搭配。
--   3. 搭配後支數少的組合只看方向，建議至少 20 支。
--   4. 沒有 tag 的貼文不會有 companion_type = 'tag' 的列。
--
-- v_topic_post_performance 只讀一次，用 window 收集同一則貼文的其他主題；多讀幾次會超過 BigQuery 的查詢複雜度上限。
with post_topics as (
  select
    p.*,
    array_agg(p.topic) over (partition by p.platform, p.post_id) as topics
  from {{ ref('v_topic_post_performance') }} p
),

with_tags as (
  select
    p.*,
    coalesce(if(p.post_source = 'vod', c.tags, s.tags), [])      as tags
  from post_topics p
  left join {{ ref('vod_category') }} c
    on p.post_source = 'vod' and c.vod_id = p.vod_id
  left join {{ ref('stg_youtube__shorts') }} s
    on p.post_source = 'vertical' and s.video_id = p.yt_video_id
),

-- 主題在前、tag 在後，用位置分辨是哪一種搭配
exploded as (
  select
    w.* except (topics, tags),
    if(pos < array_length(w.topics), 'topic', 'tag')             as companion_type,
    case
      when pos >= array_length(w.topics) then trim(item)
      when item != w.topic then item
      else '（只有這個主題）'
    end                                                          as companion
  from with_tags w
  cross join unnest(array_concat(w.topics, w.tags)) as item with offset as pos
  where (pos >= array_length(w.topics) and trim(item) != '')
     or (pos < array_length(w.topics) and (item != w.topic or w.topic_count = 1))
),

counted as (
  select *, count(*) over (partition by companion_type, companion) as spelling_uses
  from exploded
),

-- 大小寫不同的 tag（AI / ai）統一成最常見的寫法
spelled as (
  select
    * except (companion, spelling_uses),
    first_value(companion) over (
      partition by companion_type, lower(companion)
      order by spelling_uses desc, companion
    ) as companion
  from counted
)

select
  platform,
  post_id,
  concat(platform, ':', post_id)          as post_uid,
  topic,
  companion_type,
  companion,
  topic_combo,
  publish_date,
  title,
  vod_id,
  yt_video_id,
  post_source,
  is_confirmed,
  has_metrics,
  views,
  engaged_views,
  paid_views,
  watch_time_hours,
  engagements
from spelled
qualify row_number() over (partition by platform, post_id, topic, companion_type, companion) = 1
