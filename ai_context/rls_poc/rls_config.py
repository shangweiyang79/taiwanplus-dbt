"""RLS 測試版共用設定：角色、測試 dataset、要複製的表。

示範情境（2026-12-18，還沒有實際業務需求，只是 demo）：
- 主管 manager：看全部單位
- PR：只看 Newsroom（dept_scope = 'newsroom'，含 TaiwanPlus News／Explains／Livestream 頻道）

每個角色一個 service account，因為 chatbox 所有查詢都是用 SA 的身分送出，
RLS 的 GRANT TO／SESSION_USER() 只看得到 SA，分不出是哪位同事。
chatbox_app/roles.py 用的 SA 名稱要和這裡一致。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "ai_context", "ca_agent"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from common import MAX_BILLED_BYTES, PROJECT  # noqa: E402,F401
from build_ai_context import TABLES  # noqa: E402,F401  與 agent 用的 7 張表同一份清單

SRC_DATASET = "news_dept_social"
DATASET = "news_dept_social_rls_test"
AGENT_ID = "news-dept-social-rls-test"
SCOPE_COLUMN = "dept_scope"

# 角色 -> (SA id, RLS filter)。filter 只用簡單條件，不用子查詢：
# 子查詢型的 policy 和 BigQuery Storage Read API 不相容（pandas to_dataframe 可能會用到）。
ROLES = {
    "manager": ("chatbox-mgr-test", "TRUE"),
    "pr": ("chatbox-pr-test", f"{SCOPE_COLUMN} = 'newsroom'"),
}

# 和 ca_agent/setup_readonly_access.py 的 PROJECT_ROLES 相同：CA API 查詢需要的最小專案角色
PROJECT_ROLES = [
    "roles/bigquery.jobUser",
    "roles/geminidataanalytics.dataAgentUser",
    "roles/cloudaicompanion.user",
]


def sa_email(role):
    return f"{ROLES[role][0]}@{PROJECT}.iam.gserviceaccount.com"


def policy_name(role):
    return f"rls_{role}"
