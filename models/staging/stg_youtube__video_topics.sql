-- 一列 = 一支已分類的 YouTube 影片（橫式 + Shorts，只有 Newsroom），主要主題 + 相關主題。
--
-- 主要主題 new_category 來自 video_news_category（可能經人工修正），相關主題來自 video_news_topics：
-- topics 是模型獨立判斷的 1–3 個主題，扣掉 new_category 後最多取前 2 個。
-- 在 view 裡計算，所以人工改了 new_category，相關主題會自動跟上。
with labels as (
  select video_id, new_category, source
  from {{ source('youtube', 'video_news_category') }}
),

topics as (
  select video_id, topics, model_version, run_date
  from {{ source('youtube', 'video_news_topics') }}
),

-- 寫成「攤平 -> 重新聚合」，不要改成 SELECT 清單裡的 ARRAY(...) 子查詢（理由見 vod_category.sql）
related as (
  select
    l.video_id,
    topic,
    row_number() over (partition by l.video_id order by pos) as rn
  from labels l
  join topics t using (video_id)
  cross join unnest(t.topics) as topic with offset as pos
  where topic != l.new_category
),

related_agg as (
  select video_id, array_agg(topic order by rn) as related_categories
  from related
  where rn <= 2
  group by video_id
)

select
  l.video_id,
  l.new_category,
  coalesce(r.related_categories, [])                          as related_categories,
  -- Looker Studio 處理不了 REPEATED 欄位
  array_to_string(r.related_categories, ', ')                 as related_categories_text,
  coalesce(t.topics, [])                                      as model_topics,
  -- NULL = 還沒跑複選；FALSE = 模型沒選到主要主題，可當作複查 new_category 的名單
  if(t.video_id is null, null, l.new_category in unnest(t.topics)) as is_primary_in_topics,
  t.video_id is not null                                      as has_topics,
  l.source                                                    as classifier_source,
  t.model_version                                             as topics_model_version,
  t.run_date                                                  as topics_run_date
from labels l
left join topics t using (video_id)
left join related_agg r using (video_id)
