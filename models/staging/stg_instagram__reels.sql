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
--
-- 互動數（engagements）= 讚 + 留言 + 分享，與 YouTube / X 的定義一致（2026-12-11 起，Newsroom）：
--   - `Reels interactions`（media insights total_interactions）實測 = 讚 + 留言 + 分享 + 收藏 + 轉發（519/519 支）。
--     舊公式 `Reels interactions + Shares` 會把分享算兩次，也把收藏、轉發算進去。
--   - 讚、留言：快照 2026-08-12 起才有這兩欄。最新快照沒有的舊 reel（437 支，最後快照停在 2026-07）
--     改讀 ig_reel_engagement_backfill（2026-12-11 從 API 一次補抓）。兩邊都沒有的（已刪除的 reel）
--     退回 `Reels interactions`（含收藏、轉發，無法拆）。
--   - 分享：IG 對發布超過約 2 年的 reel 只算最近 2 年內的分享，舊 reel 的分享數會往下掉
--     （2024 年發布的 reel 7 月快照到 12 月掉到剩 0～36%；讚、留言不受影響）。所以分享取
--     「該 reel 所有快照的最大值」和「回補表的值」兩者較大的那個，概念同觀看時數的 running max。
--   - 付費：讚、留言只算自然，VM 腳本另收 `Paid Likes` / `Paid Comments`（2026-12-12 起的快照）。
--     engagements 加上這兩項、paid_engagements 另列（比照 views）。分享、收藏沒有含廣告的版本。
--   - Talks / Connected 原表沒有讚、留言欄，仍是舊公式 `Reels interactions + Shares`（待決定是否比照回補）。

{%- set accounts = [
    {'table': 'News',      'dept_scope': 'newsroom',  'has_caption': true,  'has_paid': true,  'backfill_account': 'news'},
    {'table': 'Talks',     'dept_scope': 'talks',     'has_caption': false, 'has_paid': false, 'backfill_account': none},
    {'table': 'Connected', 'dept_scope': 'connected', 'has_caption': false, 'has_paid': false, 'backfill_account': none},
] %}

with
{% for a in accounts %}
{{ a.dept_scope }}_latest as (
  select
    *,
    regexp_extract(link, r'/reel/([^/?]+)')         as join_key,
    -- 所有快照的最大分享數（最新快照可能已被 IG 截掉）
    max(`Shares`) over (partition by link)          as max_shares
  from {{ source('instagram', a.table) }}
  where link is not null
  qualify row_number() over (partition by link order by data_date desc) = 1
),
{{ a.dept_scope }} as (
  select
    s.join_key,
    'Instagram'                                     as platform,
    '{{ a.dept_scope }}'                            as dept_scope,
    {%- if a.has_paid %}
    s.`Total Plays` + coalesce(s.`Paid Plays`, 0)   as views,
    {%- else %}
    s.`Total Plays`                                 as views,
    {%- endif %}
    cast(null as int64)                             as engaged_views,
    s.`View total time_hrs`                         as watch_time_hours,
    {%- if a.has_paid %}
    s.`Paid Plays`                                  as paid_views,
    {%- else %}
    cast(null as int64)                             as paid_views,
    {%- endif %}
    -- IG 沒有付費觀看時數
    cast(null as float64)                           as paid_watch_time_hours,
    {%- if a.backfill_account %}
    case
      when s.likes is not null then
        s.likes + coalesce(s.comments, 0)
        + greatest(coalesce(s.max_shares, 0), coalesce(b.shares, 0))
        + coalesce(s.`Paid Likes`, 0) + coalesce(s.`Paid Comments`, 0)
      when b.likes is not null then
        b.likes + coalesce(b.comments, 0)
        + greatest(coalesce(s.max_shares, 0), coalesce(b.shares, 0))
      else s.`Reels interactions`
    end                                             as engagements,
    s.`Paid Likes` + s.`Paid Comments`              as paid_engagements,
    {%- else %}
    s.`Reels interactions` + s.`Shares`             as engagements,
    cast(null as int64)                             as paid_engagements,
    {%- endif %}
    cast(null as int64)                             as impressions,
    cast(null as float64)                           as ctr,
    cast(null as string)                            as platform_title,
    s.release_date                                  as platform_published_date,
    'reels'                                         as orientation,
    true                                            as is_vertical,
    s.link,
    {%- if a.has_caption %}
    s.caption,
    s.thumbnail_url
    {%- else %}
    cast(null as string)                            as caption,
    cast(null as string)                            as thumbnail_url
    {%- endif %},
    cast(null as string)                            as channel_name   -- 只有 YouTube 分頻道
  from {{ a.dept_scope }}_latest s
  {%- if a.backfill_account %}
  left join {{ source('instagram', 'ig_reel_engagement_backfill') }} b
    on b.account = '{{ a.backfill_account }}' and b.shortcode = s.join_key
  {%- endif %}
){{ "," if not loop.last }}
{% endfor %}

{% for a in accounts %}
select * from {{ a.dept_scope }}
{% if not loop.last %}union all{% endif %}
{% endfor %}
