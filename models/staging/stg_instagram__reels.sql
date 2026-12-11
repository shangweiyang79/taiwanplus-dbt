-- 一列 = 一支 IG reel，涵蓋新聞部三個 IG 帳號。
--
-- 原表是每日累計快照，必須取最新 data_date 那一列；直接 SUM 會灌水上百倍
-- （實測 News 2026-03：直接 SUM 約為正確值的 107 倍）。
-- join key 用 URL 裡的 shortcode：Post ID 是媒體 ID，與 shortcode 無關；比對整串 link 會被結尾斜線 / query string 弄壞。
-- 三個帳號的 link 實測 100% 是 /reel/。
-- Talks / Connected 原表沒有 caption、thumbnail_url，補 NULL。
-- 付費：`Total Plays` 是 media insights 的 views（只算自然觀看）。News 的 VM 腳本 2026-12-03 起另收
-- total_views（含廣告），存成 `Paid Plays` = total_views − views。views 依跨平台慣例含付費
-- （= Total Plays + Paid Plays），paid_views 另列。Talks / Connected 沒有這欄，paid_views 為 NULL。
-- 互動數同樣含付費（2026-12-11 使用者決定，比照 views）：likes / comments 只算自然，VM 腳本另收
-- `Paid Likes` = total_likes − likes、`Paid Comments` = total_comments − comments（2026-12-12 起的快照才有值）。
-- engagements 加上這兩項，paid_engagements = 兩者相加另列。分享、收藏沒有含廣告的版本，付費互動只有讚和留言。
-- 2026-12-12 之前的快照這兩欄是 NULL → paid_engagements 為 NULL、engagements 維持只有自然。

{%- set accounts = [
    {'table': 'News',      'dept_scope': 'newsroom',  'has_caption': true,  'has_paid': true},
    {'table': 'Talks',     'dept_scope': 'talks',     'has_caption': false, 'has_paid': false},
    {'table': 'Connected', 'dept_scope': 'connected', 'has_caption': false, 'has_paid': false},
] %}

with
{% for a in accounts %}
{{ a.dept_scope }} as (
  select
    regexp_extract(link, r'/reel/([^/?]+)')         as join_key,
    'Instagram'                                     as platform,
    '{{ a.dept_scope }}'                            as dept_scope,
    {%- if a.has_paid %}
    `Total Plays` + coalesce(`Paid Plays`, 0)       as views,
    {%- else %}
    `Total Plays`                                   as views,
    {%- endif %}
    cast(null as int64)                             as engaged_views,
    `View total time_hrs`                           as watch_time_hours,
    {%- if a.has_paid %}
    `Paid Plays`                                    as paid_views,
    {%- else %}
    cast(null as int64)                             as paid_views,
    {%- endif %}
    -- IG 沒有付費觀看時數
    cast(null as float64)                           as paid_watch_time_hours,
    {%- if a.has_paid %}
    `Reels interactions` + `Shares`
      + coalesce(`Paid Likes`, 0) + coalesce(`Paid Comments`, 0)   as engagements,
    `Paid Likes` + `Paid Comments`                  as paid_engagements,
    {%- else %}
    `Reels interactions` + `Shares`                 as engagements,
    cast(null as int64)                             as paid_engagements,
    {%- endif %}
    cast(null as int64)                             as impressions,
    cast(null as float64)                           as ctr,
    cast(null as string)                            as platform_title,
    release_date                                    as platform_published_date,
    'reels'                                         as orientation,
    true                                            as is_vertical,
    link,
    {%- if a.has_caption %}
    caption,
    thumbnail_url
    {%- else %}
    cast(null as string)                            as caption,
    cast(null as string)                            as thumbnail_url
    {%- endif %},
    cast(null as string)                            as channel_name   -- 只有 YouTube 分頻道
  from {{ source('instagram', a.table) }}
  where link is not null
  qualify row_number() over (partition by link order by data_date desc) = 1
){{ "," if not loop.last }}
{% endfor %}

{% for a in accounts %}
select * from {{ a.dept_scope }}
{% if not loop.last %}union all{% endif %}
{% endfor %}
