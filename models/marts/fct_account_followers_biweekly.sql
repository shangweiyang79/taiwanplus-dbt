-- 一列 = 雙週期 × 平台 × 帳號：期末粉絲數與該期淨增，給新聞雙週報用。
-- 雙週錨點 2026-11-02（週一），和 fct_news_reach_period 的 biweek 相同。日期是美西日期。
-- YouTube 的每日增減晚約 2 天，所以期末剛過時 is_complete = false，data_through 是目前算到哪一天。
with periods as (
  select period_start, date_add(period_start, interval 13 day) as period_end
  from unnest(generate_date_array(date '2026-11-02', current_date('America/Los_Angeles'), interval 14 day)) as period_start
)

select
  concat(d.platform, ':', d.account_name, ':', cast(p.period_start as string))  as account_period_key,
  p.period_start,
  p.period_end,
  d.platform,
  d.dept_scope,
  d.account_name,
  array_agg(d.followers ignore nulls order by d.date desc limit 1)[safe_offset(0)]  as followers_end,
  sum(d.net_change)                                                             as net_change,
  sum(d.gained)                                                                 as gained,
  sum(d.lost)                                                                   as lost,
  max(if(d.net_change is not null, d.date, null))                               as data_through,
  coalesce(max(if(d.net_change is not null, d.date, null)) = p.period_end, false)  as is_complete,
  logical_or(d.is_estimated)                                                    as is_estimated
from periods p
join {{ ref('fct_account_followers_daily') }} d on d.date between p.period_start and p.period_end
group by p.period_start, p.period_end, d.platform, d.dept_scope, d.account_name
