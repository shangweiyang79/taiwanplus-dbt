# Chatbox 角色權限（Row-Level Security）測試版

同一個 chatbox，不同角色看到不同的列。示範情境：**主管看全部單位，PR 只看 Newsroom**（含 TaiwanPlus News／Explains／Livestream 三個 YouTube 頻道）。
這只是 demo，目前沒有實際的業務需求。正式的 `news_dept_social`、`data-chatbox-ro` 和正式 agent 都不會動到。

## 為什麼這樣設計

| 限制 | 做法 |
|---|---|
| chatbox 的查詢都以 SA 身分送出，`SESSION_USER()` 只會看到 SA | 每個角色一個 SA（`chatbox-mgr-test`、`chatbox-pr-test`）。app 依 IAP 登入信箱決定要模擬哪個 SA |
| RLS 只能掛在 table 上，而 marts 全是 view | 另建 dataset `news_dept_social_rls_test`，把 agent 用的 7 張表複製成 table，policy 掛在副本上 |
| `CREATE OR REPLACE TABLE`、`WRITE_TRUNCATE` 會悄悄刪掉 policy | `--refresh` 在同一個交易裡做 `DELETE` + `INSERT` |
| RLS 只是默默少給列，PR 問「新聞部」會拿到只有 Newsroom 的數字 | app 在問題前加權限提示（`chatbox_app/roles.py`），側欄也顯示權限範圍 |
| 表上有 policy 時，DELETE／UPDATE 要求執行者有 `TRUE` 的 policy | `rls_manager` 把操作者也加進去，`--refresh` 才能執行 |
| policy 用子查詢時，和 Storage Read API 不相容 | 先用靜態 filter（`TRUE`／`dept_scope = 'newsroom'`） |

沒有 `dept_scope` 的表（`platform_metric_glossary`）不加 policy，兩個角色都看得到全部。

## 步驟（在 taiwanplus_dbt/ 下）

```bash
# 1. 建立 SA、dataset、表副本和 policy（含 IAM 變更）
python ai_context/rls_poc/setup_rls_poc.py            # 先看計畫
python ai_context/rls_poc/setup_rls_poc.py --apply

# 2. 驗證：主管看到 3 個單位，PR 只看到 newsroom；--demo-replace 會實際示範重建表時 policy 被刪
python ai_context/rls_poc/verify_rls_poc.py --demo-replace

# 3. 部署讀測試 dataset 的測試 agent（正式 agent 和 news-dept-social-test 都不動）
CA_AGENT_ID=news-dept-social-rls-test CA_DATASET=news_dept_social_rls_test python ai_context/ca_agent/deploy_agent.py

# 4. 本機開 chatbox，兩個角色各問一次
cd chatbox_app
CA_AGENT_ID=news-dept-social-rls-test CHATBOX_ROLE_OVERRIDE=manager streamlit run app.py
CA_AGENT_ID=news-dept-social-rls-test CHATBOX_ROLE_OVERRIDE=pr streamlit run app.py

# 更新副本資料（policy 保留）／全部刪除
python ai_context/rls_poc/setup_rls_poc.py --refresh
python ai_context/rls_poc/setup_rls_poc.py --teardown
```

建議的測試題：「新聞部上個月各單位觀看數」「上個月新聞部 Top 5 影片」「Talks 上個月 IG 觀看數」（PR 應該回答沒有權限，而不是 0），「Explains 上個月觀看數」（PR 看得到，屬 Newsroom），以及一題英文問題（確認回答語言沒有被中文提示影響）。

## 上正式版前還要決定的事

- **真正的切分是什麼**。如果是「PR 不能看付費資料」，應該用 column-level security（policy tags＋masking），不是 RLS。CLS 透過 view 仍然有效，可以用 dbt 的 `policy_tags` 管理。
- **RLS 要掛在哪裡**。可以把 dbt mart 改成 table，用 `post_hook` 重建 policy。但 `CREATE OR REPLACE` 到 post_hook 之間會有幾秒沒有 policy，要評估能不能接受，或改用 incremental／MERGE。
- **Cloud Run**：服務的 SA（`data-chatbox-ro`）要對角色 SA 有 `serviceAccountTokenCreator`（IAM 變更，需使用者同意）。也要設 `CHATBOX_ROLES`（JSON：信箱 → 角色）。建議另外驗證 IAP JWT（`X-Goog-IAP-JWT-Assertion`），不要只信任信箱 header。
- RLS 的表不能預覽（browse），也不能用 BI Engine 加速。
