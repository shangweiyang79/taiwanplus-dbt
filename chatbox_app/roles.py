"""依登入信箱決定角色，每個角色用不同的 SA 查 BigQuery（RLS 測試版，2026-12-18）。

為什麼要分 SA：chatbox 的查詢都以 SA 的身分送出，BigQuery 的 row access policy 只看得到 SA，
分不出是哪位同事。所以每個角色一個 SA，policy 依 SA 給不同的列
（policy 與 SA 由 ai_context/rls_poc/setup_rls_poc.py 建立，SA 名稱要和 rls_config.py 一致）。

預設關閉：沒設 CHATBOX_ROLES 也沒設 CHATBOX_ROLE_OVERRIDE 時，role_for() 回傳 None，
app 行為和原本完全一樣（單一 SA data-chatbox-ro）。

- CHATBOX_ROLES：JSON，信箱 -> 角色，例如 {"a@x.com": "manager"}。repo 是公開的，信箱不要寫進程式。
  沒列在裡面的信箱一律當 PR（最小權限）。
- CHATBOX_ROLE_OVERRIDE：本機測試用，直接指定角色；在 Cloud Run 上會被忽略，避免繞過對照表。
"""
import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    name: str
    sa_id: str
    label: str        # 側欄顯示的權限範圍
    hint: str = ""    # 附在問題前，讓 agent / 撰寫模型知道看到的資料只是一部分


ROLES = {
    "manager": Role("manager", "chatbox-mgr-test", "主管：全部單位 Manager: all units"),
    "pr": Role(
        "pr", "chatbox-pr-test", "PR：只有 Newsroom PR: Newsroom only",
        hint="（資料權限：這位使用者只看得到 Newsroom（新聞台）的資料，查詢結果已自動排除 Talks 和 Connected。"
             "回答開頭先說明「以下數字只含 Newsroom」，不要把結果稱為新聞部（三個單位）的數字；"
             "問到 Talks 或 Connected 時，說明沒有權限查看，而不是說沒有資料或 0。）\n"
             "(Data access: this user can only see Newsroom data; Talks and Connected are filtered out. "
             "Start by saying the figures cover Newsroom only, not the whole News Dept. If asked about "
             "Talks or Connected, say they are not "
             "accessible, not that the data is missing or zero.)\n\n",
    ),
}
DEFAULT_ROLE = "pr"


def enabled(env=os.environ):
    return bool(env.get("CHATBOX_ROLES") or env.get("CHATBOX_ROLE_OVERRIDE"))


def role_for(email, env=os.environ):
    """回傳 Role；功能沒開時回傳 None。"""
    if not enabled(env):
        return None
    override = env.get("CHATBOX_ROLE_OVERRIDE")
    if override and "K_SERVICE" not in env:
        if override not in ROLES:
            raise ValueError(f"CHATBOX_ROLE_OVERRIDE 必須是 {', '.join(ROLES)} 之一：{override!r}")
        return ROLES[override]
    mapping = {k.strip().lower(): v for k, v in json.loads(env.get("CHATBOX_ROLES") or "{}").items()}
    return ROLES.get(mapping.get((email or "").strip().lower()), ROLES[DEFAULT_ROLE])


def hint_for(role):
    """要附在問題前的權限提示；功能沒開或角色不受限時是空字串。

    提示和問題分開傳給 ca_client.ask / narrator.narrate（context 參數），因為兩者都用問題裡有沒有中文
    來決定回答語言，提示是中英並列、混進問題會讓英文問題被當成中文。畫面上與 log 仍是原問題。
    """
    return role.hint if role else ""
