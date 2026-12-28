-- 已分類的影片超過 1% 沒有複選結果時提醒：多半是每月分類 job 的複選步驟失敗。
-- 只是提醒（warn）：主要主題不受影響，下次月跑會自動補上。
{{ config(severity='warn') }}
select countif(not has_topics) as missing, count(*) as labelled
from {{ ref('stg_youtube__video_topics') }}
having missing > 0.01 * labelled
