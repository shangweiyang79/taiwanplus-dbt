-- video_news_topics：每支 1–3 個主題、不重複，而且都是 9 大類的內部名稱。
select video_id, topics
from {{ source('youtube', 'video_news_topics') }}
where array_length(topics) not between 1 and 3
  or array_length(topics) != (select count(distinct t) from unnest(topics) t)
  or exists (
    select 1 from unnest(topics) t
    where t not in (
      'International Relations', 'Tech and Business', 'Culture and Lifestyle', 'China Relations',
      'Military', 'Social and Rights', 'Politics', 'Environment and Climate', 'US Relations'
    )
  )
