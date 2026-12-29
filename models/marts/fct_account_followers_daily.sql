-- 一列 = 日 × 平台 × 帳號的粉絲／追蹤／訂閱總數與淨增。日期是美西日期（Meta、YouTube 的日界線）。
--
-- 三個平台的總數來源不同：
--   Facebook   page_follows，平台直接給的精確總數。
--   Instagram  followers_count（個人檔案頁的數字，每日快照）；開始存快照以前用 active_followers
--              （每日結束時的總數，不含停用帳號），兩者有些微落差，看 source_metric 區分。
--   YouTube    API 的總數只有三位有效數字，所以用「Studio 抄的基準 + 之後每日淨增」推算（is_estimated = true）。
--              基準放在 BigQuery 表 channel_subscriber_anchors（repo 是公開的，不放 seed）。沒有基準的頻道
--              followers 是 NULL，淨增照樣有。基準之前的日期用同一組淨增往回扣。
-- followers 是存量：不能跨日 SUM，要期末值就取那一天；net_change 可以跨日 SUM。
with facebook as (
  select
    'Facebook'                                       as platform,
    'newsroom'                                       as dept_scope,
    'TaiwanPlus News'                                as account_name,
    date,
    page_follows                                     as followers,
    page_daily_follows                               as gained,
    cast(null as int64)                              as lost,
    cast(null as int64)                              as followers_rounded,
    false                                            as is_estimated,
    'page_follows'                                   as source_metric
  from {{ source('facebook', 'TaiwanPlus_news') }}
  where page_follows > 0
),

instagram as (
  select
    'Instagram'                                      as platform,
    'newsroom'                                       as dept_scope,
    'TaiwanPlus News'                                as account_name,
    date,
    coalesce(followers_count, active_followers)      as followers,
    new_follows                                      as gained,
    unfollows                                        as lost,
    cast(null as int64)                              as followers_rounded,
    false                                            as is_estimated,
    case
      when followers_count is not null then 'followers_count'
      when active_followers is not null then 'active_follower_count'
    end                                              as source_metric
  from {{ source('instagram', 'ig_news_followers_daily') }}
),

youtube_net as (
  select
    channel_id,
    date,
    subscribers_gained,
    subscribers_lost,
    sum(subscribers_gained - subscribers_lost) over (partition by channel_id order by date) as cum_net
  from {{ source('youtube_data', 'channel_subscribers_daily') }}
),

-- 基準日當天結束時的累計淨增；基準日的 Analytics 還沒出來時，這個基準先不用
youtube_anchor as (
  select a.channel_id, a.anchor_date, a.subscribers, n.cum_net as anchor_cum_net
  from {{ source('youtube_data', 'channel_subscriber_anchors') }} a
  join youtube_net n on n.channel_id = a.channel_id and n.date = a.anchor_date
),

youtube_estimated as (
  select
    n.channel_id,
    n.date,
    n.subscribers_gained,
    n.subscribers_lost,
    a.subscribers + n.cum_net - a.anchor_cum_net     as followers
  from youtube_net n
  left join youtube_anchor a on a.channel_id = n.channel_id
  -- 有多個基準時，用當天以前最近的一個；當天以前沒有基準，用之後最早的一個往回扣
  qualify row_number() over (
    partition by n.channel_id, n.date
    order by if(a.anchor_date <= n.date, 0, 1), abs(date_diff(a.anchor_date, n.date, day))
  ) = 1
),

-- 概數快照當天就有、每日增減晚約 2 天，所以兩邊 full join，最近幾天只有概數
youtube as (
  select
    'YouTube'                                        as platform,
    c.dept_scope,
    c.channel_name                                   as account_name,
    coalesce(e.date, s.date)                         as date,
    e.followers,
    e.subscribers_gained                             as gained,
    e.subscribers_lost                               as lost,
    s.subscriber_count_rounded                       as followers_rounded,
    true                                             as is_estimated,
    'studio_anchor_plus_daily_net'                   as source_metric
  from youtube_estimated e
  full join {{ source('youtube_data', 'channel_subscriber_snapshots') }} s
    on s.channel_id = e.channel_id and s.date = e.date
  join {{ ref('youtube_channels') }} c on c.channel_id = coalesce(e.channel_id, s.channel_id)
),

unioned as (
  select * from facebook
  union all
  select * from instagram
  union all
  select * from youtube
)

select
  concat(platform, ':', account_name, ':', cast(date as string))  as account_day_key,
  date,
  platform,
  dept_scope,
  account_name,
  followers,
  -- YouTube 用精確的新增 − 流失；FB / IG 用總數相減（FB 只給新增、不給退追，
  -- 所以不能用 gained 算淨增）。中間缺日時，差額記在下一個有資料的日期，加總仍然正確。
  if(
    platform = 'YouTube',
    gained - lost,
    followers - last_value(followers ignore nulls) over (
      partition by platform, account_name order by date rows between unbounded preceding and 1 preceding)
  )                                                               as net_change,
  gained,
  lost,
  followers_rounded,
  is_estimated,
  source_metric
from unioned
