# TaiwanPlus News Dept Social Analytics — dbt on BigQuery, AI-ready

> A **dbt transformation layer** that brings **4 social platforms** (YouTube / Instagram / Facebook / X) × **3 newsroom units** into one tested, documented model on BigQuery. It **replaced 13 legacy BigQuery views without rewiring a single Looker Studio dashboard**, and the same definitions feed a **read-only LLM data chatbox** that gave **no wrong figure** across 26 golden eval runs.

[![CI/CD](https://github.com/shangweiyang79/taiwanplus-dbt/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shangweiyang79/taiwanplus-dbt/actions/workflows/ci.yml) ![dbt](https://img.shields.io/badge/dbt-2.x-FF694B?logo=dbt&logoColor=white) ![BigQuery](https://img.shields.io/badge/BigQuery-asia--east1-669DF6?logo=googlebigquery&logoColor=white) ![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white) ![Cloud Run](https://img.shields.io/badge/Cloud%20Run-IAP-4285F4?logo=googlecloud&logoColor=white) ![Gemini](https://img.shields.io/badge/Gemini-Conversational%20Analytics-8E75B2)

```mermaid
flowchart TB
    subgraph EL["① Extract & Load — sibling repos (Python + Cloud Run)"]
        direction LR
        YT["YouTube Reporting API<br/>+ BQ Data Transfer<br/>+ weekly Data/Analytics API job"]
        IG["Instagram<br/>Graph API"]
        FB["Facebook<br/>Insights"]
        XS["X analytics<br/>exports"]
        CMS["CMS social feed<br/>+ topic classifier"]
        YT ~~~ IG ~~~ FB ~~~ XS ~~~ CMS
    end

    RAW[("BigQuery raw datasets · one per platform")]

    subgraph DBT["② Transform — dbt on BigQuery (this repo)"]
        direction LR
        SEED["seeds<br/>account & metric mappings"]
        STG["staging<br/>12 models"]
        INT["intermediate<br/>2 models"]
        MART["marts · news_dept_social<br/>daily traffic + video level"]
        COMPAT["social_hub<br/>13 compat views"]
        SEED --> STG --> INT --> MART --> COMPAT
    end

    subgraph USE["③ Serve"]
        direction LR
        LS["Looker Studio<br/>reads social_hub"]
        FC["BigQuery ML forecast<br/>reads daily traffic"]
        CTX["AI context file<br/>generated from dbt manifests"]
        CA["Conversational Analytics<br/>Data Agent<br/>reads news_dept_social"]
        APP["Streamlit chatbox<br/>Cloud Run + IAP<br/>read-only SA"]
        SK["Claude Code skill"]
        LS ~~~ FC ~~~ CTX
        CTX -.-> CA --> APP
        CTX -.-> SK
    end

    EL --> RAW --> DBT --> USE
```

---

## TL;DR

- **Zero-downtime migration.** Rebuilt 13 legacy `social_hub` views in dbt **under the same names**. A row-level reconcile script proved the outputs identical (only float noise < 1e-11 and 2 rows of `APPROX_QUANTILES` approximation differed), so **Looker Studio needed no rewiring**.
- **Resolved a metric ambiguity.** "Views" meant two different things in different reports. I split it into **daily traffic** (the KPI: views that *happened* in the period) and **video level** (for root cause: *cumulative* views by publish date). For the same unit and month, the two can differ by **~2×**, which is why the reports used to disagree.
- **Fixed silent data bugs.** The legacy Instagram daily report took today's account total minus yesterday's, so daily watch time **went negative** whenever the API dropped reels or returned 0 for them (at one point more than half of an account's reels vanished from the feed in a single day). Per-reel snapshot deltas with a running max fixed it: one month's watch time went from a **six-figure negative** number to the correct positive value.
- **People are not additive.** Reach ("how many people") can't be summed across days, platforms or content types — one person seen on 7 days counts 7 times. Instead of summing daily reach, the pipeline stores the **platform-deduplicated value for each reporting period** (week, biweekly report window, month), after reverse-engineering how Meta's API snaps date ranges to **Pacific-time** day boundaries ([Decision 6](#decision-6--never-sum-people-store-reach-per-period)). The same finding explained a long-standing ~20% under-count in daily Instagram numbers.
- **Tested and documented.** **110 tests** (86 generic + 24 singular), source freshness on every actively updated source, and `persist_docs` so every definition also lands in **BigQuery column descriptions**. Business definitions live in **one file** ([`_definitions.md`](models/docs/_definitions.md)).
- **Automated, keyless operations.** Every PR is built and tested in an isolated dataset; merging to `main` deploys prod with no manual step. Daily checks run freshness and every test against prod, an event-driven Workflow refreshes YouTube data as soon as it lands instead of guessing a schedule, and a weekly Cloud Run Job replaced a monthly hand-built CSV upload for the YouTube Shorts list. All of it runs on per-job least-privilege service accounts through Workload Identity Federation, with no keys ([§4](#4-data-quality--testing)).
- **Semantic layer → AI.** 2 semantic models, 18 metrics and 2 saved queries are compiled into an AI context file. A Conversational Analytics agent plus a Streamlit chatbox (Cloud Run behind IAP, **verified read-only** service account) is scored on **30 eval runs** (15 questions × original/paraphrase): **30/30 correct** (right figures, right scope), with a **median latency of 22.4 s** (2026-12-01). Caveat completeness is tracked separately: 25/30. Totals, shares and period-over-period changes are computed in Python, never by the model. A number checker flags any figure in the answer that is not in the query result.
- **Honest forecasting backtest.** Multi-cutoff backtest of **TimesFM vs ARIMA_PLUS vs naive**: TimesFM wins on X (**11%** 28-day error vs 21% naive), but **naive beats it on Newsroom YouTube** (18% vs 27%). So forecasts are used as a reference in the biweekly report, never as a KPI.

This repo is less "I wrote some SQL models" and more **"how I made a messy multi-platform metric trustworthy enough for both dashboards and an LLM to answer from"**. The interesting part is [§3](#3-key-engineering-decisions-).

---

## 1. Problem & Context

TaiwanPlus is an English-language Taiwanese news outlet. Its **News Department** has three units — **Newsroom**, **Talks** and **Connected** — publishing video on YouTube (5 channels), Instagram, Facebook and X. Leadership kept asking one question: *"How is the News Department doing on social?"* There was no single answer, because:

| Problem | Why it hurts |
|---|---|
| Every platform counts a "view" differently | YouTube ~1 s (since 2026-08-27; ~30 s before), IG ~0.3–0.5 s, FB 3 s, X 2 s continuous. Absolute numbers are not comparable across platforms. |
| The legacy view layer (`social_hub`) covered **Newsroom only** | Talks and Connected were invisible in department-level reporting. |
| Raw tables have traps | IG stores daily cumulative *snapshots* (one reel = many rows), APIs skip days, YouTube changed its definition mid-year. |
| Two kinds of "monthly views" | "Views that happened in September" vs "September videos' views to date" were used interchangeably. |
| Live dashboards depended on the old views | Any migration had to keep view names and outputs identical. |

**Scope of this repo:** transformation, testing and metric definitions only. Extract/load stays in the Python + Cloud Run jobs of the sibling repos; the contract between the two sides is the set of BigQuery raw tables declared in [`models/staging/_sources.yml`](models/staging/_sources.yml).

---

## 2. Data model

```mermaid
flowchart LR
    subgraph S["staging (dbt_internal)"]
        SD["stg_daily__*<br/>YouTube / IG / IG stories / FB / X"]
        SP["stg_*__videos / reels / posts<br/>& stg_social_hub__post_map"]
    end
    subgraph I["intermediate (dbt_internal)"]
        IU["int_platform_metrics_unioned"]
        IM["int_post_map_dedup"]
    end
    subgraph M["marts (news_dept_social)"]
        FDT["fct_daily_traffic"] --> ADT["agg_news_dept_daily_traffic_monthly<br/>⭐ certified KPI table"]
        FSP["fct_social_post_performance"] --> ASP["agg_news_dept_social_monthly"]
    end
    subgraph C["social_hub (compat)"]
        V["13 views with legacy names<br/>Newsroom only"]
    end
    SEEDS["seeds: dept_accounts ·<br/>youtube_channels · platform_metric_glossary"]

    SEEDS --> SD
    SD --> FDT
    SP --> IU --> FSP
    SP --> IM --> FSP
    FSP --> V
    IU --> V
```

| Layer | Models | Materialization | Prod dataset | Purpose |
|---|---|---|---|---|
| Staging | 15 | view | `dbt_internal` | One model per raw table: rename, cast, dedupe snapshots, add `dept_scope`. `stg_youtube__shorts` is the single "is this a Short" entry point (weekly API list ∪ monthly labelled list) |
| Intermediate | 2 | view | `dbt_internal` | Union the 4 platforms into one long table; dedupe the CMS post map |
| Marts — **daily traffic** | `fct_daily_traffic`, `agg_news_dept_daily_traffic_monthly` | view | `news_dept_social` | Day × unit × platform × content type (× YouTube channel). **Overall KPI.** Paid (ad / boosted) views and watch time are carried as subsets of the totals; a platform whose API has no paid split stays `NULL` ("not provided"), never 0. |
| Marts — **video level** | `fct_social_post_performance`, `agg_news_dept_social_monthly` | view | `news_dept_social` | One row per video post. **Root cause**: which videos/topics performed. Paid views are carried per video for YouTube, Facebook and Instagram (Newsroom; reel `total_views − views`, since the native reel metric counts organic plays only). Instagram engagements are likes + comments + shares (the native `Reels interactions` already contains shares, saves and reposts, so adding shares to it double-counted them), likewise include paid likes and comments, carried separately as `paid_engagements`, and read reels older than the likes/comments columns from a one-off API backfill table. |
| Marts — **reach** | `fct_news_reach_period` | view | `news_dept_social` | One row per platform × period (day / week / 28 days / biweekly / month). Deduplicated **people** reached; **never summed** (Decision 6). Newsroom only for now. |
| Marts — **followers** | `fct_account_followers_daily`, `fct_account_followers_biweekly` | view | `news_dept_social` | Followers / subscribers per account, daily and per biweekly report window. A balance, so never summed across days; net change can be. Replaces numbers typed into the report by hand. |
| Marts — **collabs** | `fct_ig_news_collab_reels` | view | `news_dept_social` | One row per Newsroom reel, flagging Instagram collab posts and listing the accepted co-authors in one row, so views never fan out. |
| Compat | 13 | view | `social_hub` | Same names and outputs as the legacy views, for Looker Studio |
| BI | 2 | view | `social_hub` | `v_topic_post_performance`: post × topic, for stories that belong to more than one topic; `v_topic_pair_performance`: post × topic × companion (another topic or a tag) (see below) |
| Seeds | 3 | table | `news_dept_social` | Governed mappings: unit × platform × raw table, YouTube channel → unit, metric glossary |

Dev builds go to a personal schema; prod routing is handled by [`macros/generate_schema_name.sql`](macros/generate_schema_name.sql).

---

## 3. Key engineering decisions ⭐

> Each one follows **symptom → diagnosis → fix → result**.

### Decision 1 — Two grains, not one "views" number

**Symptom.** Two reports gave different "September views" for the same account. For one unit the gap was ~2×.

**Diagnosis.** One report summed views that *happened* in September (daily traffic). The other summed lifetime views of videos *published* in September (video level). Both are valid, and they answer different questions.

**Fix.** Modeled them as two separate fact tables with different metric names (`traffic_views` vs `video_views`), plus routing rules in the docs: *"how are we doing"* → daily traffic, *"why / which videos"* → video level, *"why did X change"* → both, clearly labelled. Daily traffic became the **certified KPI** table.

**Result.** One agreed KPI, and an explicit rule for when the other number is the right one. The rule is enforced in the AI context as well, and eval questions check that the chatbox picks the right grain.

### Decision 2 — Instagram: difference each reel, not the account total

**Symptom.** Monthly IG watch time in the daily report showed a **six-figure negative** total for one month, and single days swung negative and then back.

**Diagnosis.** The IG table stores a **daily cumulative snapshot per reel**, so daily figures have to come from differencing. The legacy daily report computed `today's account total − yesterday's`. That goes negative whenever the API response is incomplete: a reel missing for a day and back the next, a batch of reels dropped for good (more than half of an account's reels missing from one day on), or a batch returned as 0 for a day and then recovered.

**Fix.** [`stg_daily__instagram_reel_deltas`](models/staging/stg_daily__instagram_reel_deltas.sql) computes each reel's delta against **its own** previous snapshot, takes cumulative values as a **running max** (so a missing or zero reading can't create a negative), and counts a new reel only if it was released within 3 days. When the IG API changed its method on 2026-06-01, the switch was recorded in a `source_method` column and documented as a caveat (the old method reads ~10–20% higher).

On 2026-10-27 watch hours moved upstream: the same per-reel logic now lives in the BigQuery view `Instagram_data.ig_daily_watch_hours` (`TaiwanPlus_api/sql/ig_daily_watch_hours.sql`). It serves the team's daily IG report and dbt alike. Up to 2026-10-25 it returns the hand-corrected history from the team's Excel log (`ig_daily_watch_hours_history`), so dbt and the report show the same numbers. `assert_ig_watch_hours_matches_source` checks that monthly totals agree.

**Result.** No negative days left. The non-negative test now covers views **and** watch hours with no exceptions, and normal months are unchanged.

### Decision 3 — Don't mistake a definition change for growth

**Symptom.** YouTube Views roughly doubled from July to September.

**Diagnosis.** On **2026-08-27 YouTube relaxed its view threshold** from ~30 s to ~1 s. Views per engaged view went from ~1.1–1.3× to ~2.1–2.7× overnight.

**Fix.** Views remains the KPI (it is what YouTube Studio shows), and `engaged_views` (close to the old definition) is added as a **reference metric** at both grains. The docs and AI guide require both whenever a period spans 8/27.

**Result.** The chatbox correctly reports, for example, that one unit's Views rose ~57% while its engaged views **fell ~30%**, so that unit's "growth" came entirely from the definition change.

### Decision 4 — Encode the cross-platform comparison trap

**Symptom.** Facebook always "wins" on raw views, and people concluded FB had the lowest bar.

**Diagnosis.** FB's 3-second threshold is actually the **strictest** of the four. The volume comes from FB's large **Philippine audience**: in 2026, Philippines-related Newsroom posts averaged **7.8×** the views of other posts, and 1.7% of posts produced 12% of FB views.

**Fix.** The definition lives once in [`_definitions.md`](models/docs/_definitions.md), with presentation rules: list platforms separately, compare each platform against its own trend, and never rank platforms on absolute views.

**Result.** These rules reach dashboards (BigQuery column descriptions), the AI agent and the eval suite from a single source.

### Decision 5 — Make the migration provably safe

**Symptom.** Live Looker Studio dashboards were built on 13 hand-written BigQuery views. A broken migration would be visible to leadership immediately.

**Fix.**
- A compat layer reproduces the legacy views **with identical names and columns**.
- [`scripts/reconcile_social_hub.py`](scripts/reconcile_social_hub.py) diffs every view **row by row**: exact match on non-float columns, 1e-6 relative tolerance on floats.
- The prod cutover separates datasets by audience: `dbt_internal` (not for humans), `news_dept_social` (analysts and AI) and `social_hub` (BI).

**Result.** All 13 views reconciled. The only differences were float noise < 1e-11 and 2 rows of an `APPROX_QUANTILES` median, which also change when the *old* view's own SQL is rerun. Cutover required **zero dashboard changes**.

### Decision 6 — Never sum people: store reach per period

**Symptom.** Reports wanted "how many people did we reach this month", but the only reach in the warehouse was daily. Summing it overstates reach: over one 7-day window, the daily Instagram values added up to 1.45× the deduplicated weekly figure. The ratio also changes from week to week, so it can't be corrected after the fact.

**Diagnosis.** Reach is a distinct count. With user-level events you would store HyperLogLog sketches and merge them for any period (BigQuery `HLL_COUNT`). Meta exposes no user IDs, though, so only the platform can deduplicate. Probing the Graph API showed three things:
- Date ranges snap to **Pacific-time** midnights, with both ends inclusive.
- Instagram caps a range at **30 days**, so a 31-day month can't be queried in one call.
- Facebook's old page reach metric now returns an empty array instead of an error, which looks like valid data.

**Fix.** A small collector in the ingestion service asks the API for the deduplicated value of each **reporting period**: rolling day / 7 / 28 days, the biweekly report window and the calendar month. Instagram months longer than 30 days are stored as the last 30 days and flagged `is_full_period = false`. It writes append-only snapshots, re-fetches the last 7 days of periods (late data), and fails instead of writing if Facebook's returned window doesn't match the requested one. [`stg_news_reach_period`](models/staging/stg_news_reach_period.sql) keeps the latest fetch per period. Model, column and BigQuery descriptions are tagged `additivity: non_additive` and spell out what must not be summed, for both analysts and the chatbox. [`assert_news_reach_period_within_daily_bounds`](tests/assert_news_reach_period_within_daily_bounds.sql) checks every period against the bounds that hold for any distinct count: **max(daily) ≤ period ≤ sum(daily)**. A breach means Meta changed its date-range rules.

**Result.** Monthly reach is available from May 2025, the first month the new Facebook metric has data. The Pacific-time finding also explained why the daily Instagram job was ~20% low: it ran at 10:00 Taipei time, when "yesterday" had only 18 of its 24 hours in Pacific time. Snapshots (and BigQuery time travel on the Facebook daily table) showed the shape of late data. Once a Pacific day is over, a single re-fetch brings every metric to within 0.1% of its final value. Reach and engagement counts are already exact at that point. Views and watch time keep creeping up by at most 0.07% until day 6, so daily jobs re-fetch the last 7 days.

---

## 4. Data quality & testing

**110 dbt tests** run with every `dbt build`, plus one that runs only in the daily prod check.

- **86 generic tests:** `unique` / `not_null` on every grain key, and `accepted_values` on `dept_scope`, `platform`, `content_type` and the reach `scope` / `period_type`. Source tests cover upstream keys too.
- **24 singular tests:**

| Test | What it guards |
|---|---|
| [`assert_daily_traffic_matches_sources`](tests/assert_daily_traffic_matches_sources.sql) | The fact table equals an independent sum of the raw sources |
| [`assert_ig_watch_hours_matches_source`](tests/assert_ig_watch_hours_matches_source.sql) | Monthly IG watch hours equal the upstream `ig_daily_watch_hours` view (the same numbers as the IG daily report and the Excel history) |
| [`assert_daily_traffic_monthly_agg_matches_fct`](tests/assert_daily_traffic_monthly_agg_matches_fct.sql) | The certified monthly KPI table equals the daily fact |
| [`assert_monthly_agg_matches_fct`](tests/assert_monthly_agg_matches_fct.sql) | Same, for the video-level grain |
| [`assert_daily_traffic_non_negative`](tests/assert_daily_traffic_non_negative.sql) | No negative views or watch hours, paid included (see Decision 2) |
| [`assert_paid_not_exceed_total`](tests/assert_paid_not_exceed_total.sql) | Paid views / paid watch time never exceed the totals they are part of. Instagram reports ad views as a separate surface (`media_product_type = AD`) that is *not* inside Reels views, so forgetting to add it back would break this |
| [`assert_dept_platform_in_dept_accounts`](tests/assert_dept_platform_in_dept_accounts.sql) | Every unit × platform in the data is registered in the governed seed |
| [`assert_youtube_channels_match_video_news_broad`](tests/assert_youtube_channels_match_video_news_broad.sql) | The channel seed (unit and name) agrees with the upstream YouTube table, so a channel rename on YouTube fails the daily check |
| [`assert_post_map_post_has_single_vod`](tests/assert_post_map_post_has_single_vod.sql) | A social post never maps to two CMS videos (prevents fan-out) |
| [`assert_classified_vod_not_shorts`](tests/assert_classified_vod_not_shorts.sql) | Topic-classified long-form videos are not Shorts. Checked against the weekly API Shorts list, so a Short that the monthly classifier treated as long-form is caught within a week |
| [`assert_topic_post_performance_grain`](tests/assert_topic_post_performance_grain.sql) | A post appears once per topic, with exactly one primary topic and at most three topics |
| [`assert_topic_post_performance_keeps_vod_views`](tests/assert_topic_post_performance_keeps_vod_views.sql) | Filtering the post × topic view to primary topics gives back exactly the posts and views of the source view |
| [`assert_topic_post_performance_metrics_match_fct`](tests/assert_topic_post_performance_metrics_match_fct.sql) | Engaged and paid views in the post × topic view belong to the same post as its views: identical to the fact table on YouTube, and paid never exceeds total elsewhere |
| [`assert_topic_pair_performance_valid`](tests/assert_topic_pair_performance_valid.sql) | Every post × topic is paired with each of its other topics exactly once, never with itself, and tags are not repeated |
| [`assert_video_topics_valid`](tests/assert_video_topics_valid.sql) | Every labelled video has 1–3 distinct topics from the nine-class taxonomy |
| [`assert_labelled_videos_have_topics`](tests/assert_labelled_videos_have_topics.sql) | At most 1% of classified videos lack related topics (warn; the monthly job fills gaps on its next run) |
| [`assert_vod_publish_date_matches_vod_id`](tests/assert_vod_publish_date_matches_vod_id.sql) | CMS IDs and publish dates are consistent |
| [`assert_news_reach_period_within_daily_bounds`](tests/assert_news_reach_period_within_daily_bounds.sql) | Every deduplicated reach period lies between its largest single day and the sum of its days (warn). Catches a silent change in how the API maps date ranges to days (Decision 6) |
| [`assert_ig_followers_total_matches_net`](tests/assert_ig_followers_total_matches_net.sql) | The day-over-day change in the Instagram follower total equals new follows minus unfollows (warn). This check exposed an off-by-one-day label: Instagram's `end_time` marks the *start* of the day, while Facebook's marks the end |
| [`assert_fb_followers_total_matches_net`](tests/assert_fb_followers_total_matches_net.sql) | Same check for Facebook over the last 60 days (warn). Meta lowers the whole follower history a little every day, so net change is follows minus unfollows, never a difference between two totals: with a short refetch window, the two totals come from different versions and the net change came out up to 23% too low |
| [`assert_yt_subscriber_estimate_matches_public`](tests/assert_yt_subscriber_estimate_matches_public.sql) | The estimated YouTube subscriber total stays within one rounding step of the public count (warn). A breach means the manual anchor needs refreshing |
| [`assert_fb_history_no_overlap`](tests/assert_fb_history_no_overlap.sql) | The frozen 2024–2025 Facebook history table and the live 2026+ table never share a video (warn; staging already keeps the live row) |
| [`assert_bq_scan_within_budget`](tests/assert_bq_scan_within_budget.sql) | A cost guardrail, run only in the daily prod check. It fails when bytes billed by **automation** (service accounts plus every scheduled query, including ones owned by personal accounts) exceed 450 GiB over the last 7 days, and it reports the projected monthly cost and the top three accounts. Manual queries, CI, CD and the chatbox's evaluation runs (recognised by the job labels the Conversational Analytics API attaches) are excluded: a development day legitimately reaches 100+ GiB, and that spend is already known to whoever caused it. Real user questions to the chatbox still count. The goal is to catch automation running away on its own. The limit was calibrated on the first full week after throttling: a normal week measured 362 GiB, and the November 2026 trigger storm ran at 600–890 GiB a week. A looser multiple of normal would have overlapped the storm, so the limit stays at 450 and a storm is caught within 2–3 days instead of at invoice time |
| [`assert_youtube_summary_caught_up_with_owner`](tests/assert_youtube_summary_caught_up_with_owner.sql) | The derived YouTube daily table has every report day of the last 14 days that the owner transfer delivered more than 3 hours ago, compared day by day rather than by max date, because YouTube sometimes delivers days out of order. This separates "our refresh chain is broken" (actionable, caught by the next daily check) from "YouTube is late" (not actionable, self-heals) |

- **Source freshness:** thresholds are tuned per source to how it is actually loaded. For example, weekly loads warn after 8 days and error after 14; the YouTube owner report has a known reporting lag, so its thresholds come from measured latency: replaying five months of load-job history showed the newest report day can trail by up to 5.85 days, so the daily summary warns at 5 days and errors at 7 (the old 5-day error fired seven false alarms over one weekend when YouTube delivered late). Staleness caused by our own pipeline is caught separately, within a day, by `assert_youtube_summary_caught_up_with_owner`. A retired account (Connected IG) and the frozen 2024–2025 Facebook history (a one-off import of a Meta export, unioned with the live table in staging) are excluded from freshness checks on purpose.
- **Documentation as data:** `persist_docs` writes every model and column description into BigQuery, so BigQuery's own Gemini features read the same definitions as humans do.
- **Daily checks in prod:** Cloud Scheduler triggers a Cloud Run Job every day after ingestion. The job runs `dbt source freshness` and `dbt test` against prod and emails an alert if either fails. All models are views, so the data is always current and nothing needs a daily rebuild. What changes day to day is the data itself, so the job only checks it. It runs as a **read-only** service account and cannot modify prod.
- **Event-driven upstream refresh:** the YouTube content-owner reports have no fixed "done" time. Day D first lands on D+2 at any time between 13:37 and 23:51, then gets corrected again later. Fixed-time scheduled queries were therefore always a step behind. Now each transfer run publishes a Pub/Sub notification. Eventarc starts a Cloud Workflow, which checks whether the owner tables are newer than the derived tables. A new report day triggers a refresh right away. A run that only rewrites older days (YouTube re-sends corrections a dozen times a day) triggers one at most every 20 hours. Without that throttle, the chain rebuilt 4–12 times a day and it scanned 2.7 TiB in BigQuery in the first 26 days of November 2026. A later audit of each rebuild found that 77% of its bytes came from a filter that did not prune: `_PARTITIONDATE = (SELECT MAX(...))` reads every partition of the 6 GiB metadata table, because BigQuery does not prune on a subquery. Moving the date into a script variable, and deriving the Newsroom table from the department-wide one instead of reading the source tables a second time, cut each rebuild from 8.4 GiB to about 1.3 GiB. Making the rebuild incremental was ruled out: half the videos gain views in any given week, and most of those are old, long-tail videos. Cumulative totals need each video's full history, and the source tables are not clustered by video. When a refresh is due, the Workflow refreshes the derived YouTube tables (SQL versioned as stored procedures in [`orchestration/sql/`](orchestration/sql/)) and then run the dbt checks. A failed check does not also fail the Workflow, so one problem sends one alert, and each alert email says how to tell a self-healing upstream delay from a fault that needs action. The newest YouTube day now reaches the models about a day earlier.
- **Weekly upstream Shorts list:** BigQuery's YouTube transfer reports have no Shorts flag, and duration can't tell a Short from a short clip. Whether a video is a Short only reached the warehouse once a month, through a CSV built by hand and pasted into a workbook. So the current month's vertical-video numbers were always low. A Cloud Run Job (`yt-weekly`, in the sibling repo) now pulls the YouTube Analytics `creatorContentType` and the Data API metadata every Monday and MERGEs them into `YouTube_data.video_metadata`. It also runs on the 4th, so the monthly topic classifier finds last month complete. `stg_youtube__shorts` unions that list with the labelled workbook list (which keeps the history back to 2024 and private videos the API can't see). It was reconciled before cut-over: October 2026's 70 Shorts matched the old list exactly, and title/tags/description matched the old CSV on 491/491 rows. The classifier now reads its inputs from BigQuery and refuses to run if the weekly pull hasn't happened since month end. The source has the weekly freshness rule.
- **Related topics:** one label per video cannot describe a story about US arms sales to Taiwan, which is both US Relations and Military. The monthly classifier job now also stores every topic a video is substantially about. dbt derives "related topics" as that list minus the primary label, so a manual correction of the primary label carries through without re-running the model. The post × topic view repeats a post once per topic, so totals must filter on `is_primary`, and two tests guard that. On 40 videos labelled blind by an editor, precision and recall were both 0.85; the single label alone had a recall of 0.45.
- **Subscriber totals from a rounded API:** YouTube only returns subscriber counts rounded down to three significant figures, even to the channel owner, while the daily gains and losses are exact but arrive about two days late. So the total is one manually read anchor plus the exact daily net change, flagged `is_estimated` and checked daily against the rounded public count. The anchors live in a BigQuery table, not a seed, because this repo is public.
- **CI:** GitHub Actions builds the whole project into an isolated `dbt_ci` dataset on every PR and runs every test, plus the chatbox unit tests.
- **CD:** merging to `main` deploys everything with no manual step: `dbt build --target prod`, the YouTube stored procedures and Workflow, and the daily-checks image (tagged with the commit SHA). The image is swapped only after the prod build succeeds, so new tests never run against views that have not been rebuilt yet. Every deploy pushes the whole of `main` and is idempotent, so manual drift in the console is reverted on the next merge.
- **No keys, least privilege:** CI/CD authenticates through **Workload Identity Federation**, so no service account key exists anywhere. Each job runs as its own service account: the prod build can write only the three dbt datasets, the infra deployer can touch only the one Cloud Run Job, the Workflow and the YouTube summary dataset. Deploy identities are bound to the `main` branch's OIDC subject (GitHub's immutable form, with numeric owner and repo IDs), so PRs, other branches and forks cannot obtain them. Details: [`orchestration/README.md`](orchestration/README.md).

---

## 5. Semantic layer & AI interface

**Semantic layer** ([`models/marts/_marts.yml`](models/marts/_marts.yml)): 2 semantic models (video level, daily traffic), 18 metrics (per-platform views, engaged views, watch time, paid views and paid watch time, engagements, `engagement_rate`, `avg_views_per_post`, …) and 2 saved queries (`news_dept_social_performance`, `newsroom_social_performance`).

**One definition source → AI.** [`scripts/build_ai_context.py`](scripts/build_ai_context.py) reads `target/manifest.json` and `semantic_manifest.json`, translates metrics into BigQuery SQL against prod relation names, and generates [`ai_context/news_dept_social_context.md`](ai_context/news_dept_social_context.md). That file is **generated, never hand-edited**. It drives:

| Consumer | How |
|---|---|
| **Conversational Analytics Data Agent** | [`ai_context/ca_agent/`](ai_context/ca_agent/) builds the agent config from the context file and deploys it |
| **Data chatbox web app** | [`chatbox_app/`](chatbox_app/): Streamlit on Cloud Run behind IAP |
| **Claude Code skill** | [`ai_context/claude_skill/SKILL.md`](ai_context/claude_skill/SKILL.md) (versioned copy) |

**Chatbox design highlights**
- **Least privilege.** The app runs as a read-only service account that can only read `news_dept_social`. [`verify_readonly.py`](ai_context/ca_agent/verify_readonly.py) proves that writes are rejected.
- **Access control.** IAP uses a custom External OAuth client instead of the Google-managed one. The Google-managed client only lets accounts in the same organization sign in, so this change lets the team allow-list colleagues outside it. Access is still decided only by the per-user `iap.httpsResourceAccessor` allow-list.
- **Two answer modes.** *Fast* (CA API fetch + answer) for lookups. *Deep* (CA API fetch → Gemini Flash streams the analysis) for "why / is it real / which is best". Deep mode replaced the CA API's THINKING mode: median **20.4 s vs ~29 s**, same quality, and text starts streaming as soon as data arrives.
- **The model never does arithmetic.** An LLM predicts digits rather than adding them: in one eval run it wrote a four-platform total as 120,490,130 instead of 119,990,130. [`derived.py`](chatbox_app/derived.py) now computes totals, subtotals, shares and period-over-period changes in Python (additive columns only; all-`NULL` groups stay "no data"), puts them in the prompt, and the narrator is only allowed to copy them.
- **Guardrails.** [`narrator.unmatched_numbers`](chatbox_app/narrator.py) flags any number in the answer that is in neither the query result nor the program-computed figures. [`notes.py`](chatbox_app/notes.py) appends rule-based caveats (YouTube 8/27 change, IG 6/1 method change, platforms with no video-level data before 2026, retired accounts, incomplete current month) only when the answer omitted them, and it is unit-tested.
- **Evaluation.** [`ai_context/eval_questions.yml`](ai_context/eval_questions.yml) holds golden questions with reference SQL, `must_mention` and `must_not` rules: traps such as cross-platform ranking, the wrong grain and the definition change. Each answer gets two separate scores. **Correctness** (right figures, and the scope that was asked for) is the pass rate. **Caveat completeness** (every `must_mention` note) is reported on its own and does not count toward it. Latest deep-mode run (2026-11-30, 13 questions × 2 phrasings): **26/26 correct**, 22/26 complete ([summary](ai_context/ca_agent/eval_results/SUMMARY.md)).
- **Lesson: example queries run verbatim.** When a question matches an example query, the CA agent executes that example's SQL unchanged and ignores the written rules. A Newsroom-only ranking question matched the department-wide ranking example and returned the wrong scope. Video rankings have too many scope combinations to cover with examples, so they are kept as eval questions only (`as_example: false`) and the agent writes them from the rules. Agent changes are tested on a separate agent (`CA_AGENT_ID=news-dept-social-test`) before they are deployed to the live one.
- **Usage history.** The agent's conversation logging (Preview) writes every turn into `ca_agent_logs.agent_events`: question, answer, latency and token use. The setting lives in [`deploy_agent.py`](ai_context/ca_agent/deploy_agent.py), not in the console, so a deploy cannot silently turn it off. The log does not include SQL. The SQL each turn ran can be recovered from the BigQuery job IDs stored in the CA conversations. Every chatbox user queries through the same read-only service account, so the person who asked comes from the Cloud Run log. A review of the first 64 real questions (2026-10-15 → 11-30) found 4 wrong or failed answers, all fixed by then. Video rankings made up about 40% of the questions.

Operational runbook (deploy, IAP access, logging, cost): [`chatbox_app/README.md`](chatbox_app/README.md) (internal, in Chinese).

**Forecast backtest** ([`scripts/run_forecast_backtest.py`](scripts/run_forecast_backtest.py) → [`analyses/forecast_backtest_results.md`](analyses/forecast_backtest_results.md)): 6 cutoffs, 14 days apart, with 28- and 91-day horizons. Models were TimesFM, ARIMA_PLUS and naive, on 11 unit × platform series.

| 28-day total, mean abs. error | ARIMA_PLUS | naive | TimesFM |
|---|---|---|---|
| News Dept · X | 42% | 21% | **11%** |
| News Dept · Facebook | **31%** | 42% | **31%** |
| News Dept · YouTube | 46% | 39% | **32%** |
| Newsroom · YouTube | 19% | **18%** | 27% |
| Talks · Instagram | 67% | **61%** | 93% |

No model wins everywhere, and viral-driven series (Talks) aren't forecastable at this horizon. Forecasts are therefore shown only as context in the biweekly report.

---

## 6. Repository structure

| Path | Contents |
|---|---|
| [`models/staging/`](models/staging/) | One model per raw table + [`_sources.yml`](models/staging/_sources.yml) (the E/L contract, with freshness) |
| [`models/intermediate/`](models/intermediate/) | Platform union, post-map dedupe |
| [`models/marts/`](models/marts/) | Daily-traffic and video-level facts/aggregates, time spine, semantic layer YAML |
| [`models/social_hub/`](models/social_hub/) | 13 legacy-compatible views for Looker Studio, plus the post × topic and topic-pair views |
| [`models/docs/_definitions.md`](models/docs/_definitions.md) | **Single source of business definitions** (change definitions only here) |
| [`seeds/`](seeds/) | Governed mappings: `dept_accounts`, `youtube_channels`, `platform_metric_glossary` |
| [`tests/`](tests/) | 25 singular data tests (one is prod-only) |
| [`macros/`](macros/) | Prod dataset routing; shared macro for per-platform compat views |
| [`scripts/`](scripts/) | Reconcile, AI-context generator, eval reference runner, forecast backtest |
| [`ai_context/`](ai_context/) | Generated AI context, eval question bank, CA agent build/deploy/eval, Claude skill |
| [`chatbox_app/`](chatbox_app/) | Streamlit chatbox (Dockerfile, CA client, narrator, caveat notes, tests) |
| [`analyses/`](analyses/) | Forecast backtest results |
| [`orchestration/`](orchestration/) | Daily prod checks (Cloud Run Job + Scheduler + alert), the event-driven YouTube refresh (Workflow + stored procedures), and GCP setup for CI/CD |
| [`.github/workflows/`](.github/workflows/) | CI (dbt build + tests into `dbt_ci`, chatbox unit tests) and CD (prod build, Workflow, procedures, daily-checks image) |
| [`profiles/`](profiles/) | Env-driven dbt profile for CI and the daily job (no keys, no project ID) |

---

## 7. How to run

```bash
# 1. Auth + config (once). No project ID is hard-coded: Python reads GCP_PROJECT
#    (see .env.example), dbt sources use the project from your profile.
gcloud auth application-default login
export GCP_PROJECT=<gcp-project>       # Windows: setx GCP_PROJECT <gcp-project>

# 2. Profile — ~/.dbt/profiles.yml (not version-controlled)
#    taiwanplus_dbt:
#      target: dev
#      outputs:
#        dev:  {type: bigquery, method: oauth, project: <gcp-project>, dataset: dbt_<you>, location: asia-east1}
#        prod: {type: bigquery, method: oauth, project: <gcp-project>, dataset: <default_dataset>, location: asia-east1}
#    (prod models are routed to dbt_internal / news_dept_social / social_hub by generate_schema_name)
dbt debug

# 3. Build + test (run after the weekly E/L jobs)
dbt source freshness
dbt build                    # dev
dbt build --target prod      # deploy (normally done by CD on merge to main)

# 4. Prove the compat layer matches the legacy views
python scripts/reconcile_social_hub.py --new <dev_dataset> --old social_hub

# 5. After changing definitions (_definitions.md, _marts.yml, seeds)
python scripts/build_ai_context.py      # regenerate the AI context file
python scripts/run_eval_reference.py    # reference answers for the eval questions
```

`dbt sl validate` / `dbt sl query` need dbt platform (`dbt_cloud.yml`). Without it, validate `target/semantic_manifest.json` with `dbt-semantic-interfaces`.

---

## 8. Tech stack

`dbt` (BigQuery adapter, `persist_docs`, semantic layer YAML spec) · `BigQuery` · `BigQuery ML` (ARIMA_PLUS, TimesFM) · `Python` (`google-cloud-bigquery`, `google-api-python-client`) · `YouTube Data / Analytics API` · `Secret Manager` · `Conversational Analytics API` (Data Agent) · `Gemini Flash` · `Streamlit` · `Cloud Run` · `Identity-Aware Proxy` · `Artifact Registry` / `Cloud Build` · `Cloud Logging` · `Looker Studio` · `GitHub Actions` · `Workload Identity Federation` · `Docker` · `Cloud Scheduler` · `Cloud Workflows` · `Eventarc` · `Pub/Sub` · `Cloud Monitoring`

---

## 9. Data privacy

The TaiwanPlus data is **proprietary and not included**. This repo contains only SQL, YAML, Python and generated documentation. In this README the GCP project and service accounts are redacted (`<gcp-project>`), and results are given as **relative** figures (ratios, error rates, pass rates) rather than absolute audience numbers. The models, tests, scripts and methodology are the real production ones.

---

## 10. Future directions

- **Materialize hot marts** as tables or incremental models. Everything is a view today, so one chatbox question scans ~0.1–1.6 GB.
- **Slim CI/CD** (`state:modified+` with `--defer`) once full builds get slow. Today a full build takes about a minute, so it is not worth maintaining a prod manifest yet.
- **Snapshots** for slowly changing mappings (account ownership, channel → unit).
- **Reach for every unit.** Period reach covers only Newsroom; Talks' and Connected's accounts need their own page tokens. A MetricFlow `non_additive_dimension` could also let the semantic layer refuse to sum reach on its own.
- **Role-based data access in the chatbox.** A test version is in `ai_context/rls_poc/`: one service account per role, BigQuery row access policies on table copies (marts are views, and RLS needs tables), and a scope hint so the agent doesn't present partial data as a department total. Going to production would need a real access rule, policies that survive dbt rebuilds, and IAP JWT verification.
- **Query the semantic layer directly** (dbt platform) instead of compiling metrics into an AI context file.
- **Retire the workbook round-trip for Shorts labels.** The classifier already writes Shorts topics and bite-reel flags to BigQuery, so `yt_shorts` could be rebuilt in dbt from those plus an override table for hand-filled values, instead of being pasted into a workbook and re-uploaded each month.
