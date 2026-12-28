-- v_topic_post_performance：（平台、貼文、主題）不重複，而且每則貼文剛好一列 is_primary、最多 3 列。
-- 否則 WHERE is_primary 的總計會重複計算。
select
  platform,
  post_id,
  count(*)                as n_rows,
  count(distinct topic)   as n_topics,
  countif(is_primary)     as n_primary
from {{ ref('v_topic_post_performance') }}
group by platform, post_id
having n_rows != n_topics or n_primary != 1 or n_rows > 3
