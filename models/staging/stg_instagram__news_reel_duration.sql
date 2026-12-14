-- 一列 = 一支 Newsroom IG reel 的影片長度。
-- IG Graph API 沒有影片長度欄位（IG Media 物件、Reels insights 都沒有，2026-12-14 查官方文件），
-- 所以 VM 腳本 GCP_VM/ig_media_duration.py 直接讀 media_url（MP4）的 mvhd 檔頭算出長度。
-- join key 用 permalink 裡的 shortcode，跟 stg_instagram__reels.join_key 一致（IG 的 media_id 跟 shortcode 無關）。
-- 只保留量到長度的（status = ok / manual）；no_media_url、probe_failed 的長度是 NULL，留在原表看。
select
  shortcode                                   as join_key,
  media_id,
  permalink,
  published_at,
  duration_sec,
  status                                      as duration_status,
  source                                      as duration_source,
  checked_at
from {{ source('instagram', 'ig_news_media_duration') }}
where shortcode is not null
  and duration_sec > 0
  -- 同一支 reel 理論上只有一個 media_id；防呆取最新量測
qualify row_number() over (partition by shortcode order by checked_at desc) = 1
