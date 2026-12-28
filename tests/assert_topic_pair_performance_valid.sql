-- v_topic_pair_performance：每一個（貼文、主題）的主題搭配數要剛好是「其他主題數」（沒有其他主題時是 1），
-- 主題不和自己搭配，（貼文、主題、搭配）不重複。只讀這個 view 一次，避免超過 BigQuery 的查詢複雜度上限。
select
  platform,
  post_id,
  topic,
  countif(companion_type = 'topic')                                        as topic_pairs,
  any_value(array_length(split(topic_combo, ' + ')))                       as topics_in_combo
from {{ ref('v_topic_pair_performance') }}
group by platform, post_id, topic
having topic_pairs != greatest(topics_in_combo - 1, 1)
  or countif(companion_type = 'topic' and companion = topic) > 0
  or count(*) != count(distinct concat(companion_type, ':', companion))
