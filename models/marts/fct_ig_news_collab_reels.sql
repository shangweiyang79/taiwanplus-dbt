-- 一列 = 一支 Newsroom IG reel，標出是不是合作發布、跟誰合作。
-- 合作帳號彙總成一列一支，所以觀看數可以直接加總，不會因為有多個合作者而重複計算。
-- 只算「已接受且目前仍在貼文上」的合作者；還沒接受的邀請不會顯示在貼文上，另列 pending_invites。
-- 內文 @ 提及不算合作發布，API 也不提供。FEED 貼文的合作紀錄只在原表（成效表只收 Reels）。
-- 合作貼文的觀看數較高不代表是合作造成的：題材、是否投放廣告也不同，比較時請用 organic_views。
with collaborators as (
  select
    c.shortcode                                                                     as join_key,
    countif(c.invite_status = 'Accepted')                                           as collaborator_count,
    string_agg(if(c.invite_status = 'Accepted', c.collaborator_username, null), ', '
               order by c.collaborator_username)                                    as collaborators,
    string_agg(distinct if(c.invite_status = 'Accepted', t.collaborator_type, null), ', '
               order by if(c.invite_status = 'Accepted', t.collaborator_type, null))  as collaborator_types,
    countif(c.invite_status = 'Pending')                                            as pending_invites
  from {{ source('instagram', 'ig_news_collaborators') }} c
  left join {{ source('instagram', 'ig_news_collaborator_types') }} t using (collaborator_id)
  where c.is_current
  group by c.shortcode
)

select
  r.join_key,
  r.link,
  r.platform_published_date                          as published_date,
  coalesce(c.collaborator_count, 0) > 0              as is_collab,
  coalesce(c.collaborator_count, 0)                  as collaborator_count,
  c.collaborators,
  c.collaborator_types,
  coalesce(c.pending_invites, 0)                     as pending_invites,
  r.views,
  r.paid_views,
  r.views - coalesce(r.paid_views, 0)                as organic_views,
  r.watch_time_hours,
  r.engagements,
  r.caption
from {{ ref('stg_instagram__reels') }} r
left join collaborators c using (join_key)
where r.dept_scope = 'newsroom'
