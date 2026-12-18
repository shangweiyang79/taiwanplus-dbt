"""roles.py 的測試：python -m pytest chatbox_app/test_roles.py（或直接 python chatbox_app/test_roles.py）。"""
import json

from ca_client import _CJK
from roles import ROLES, hint_for, role_for

MAP = json.dumps({"Boss@Example.com": "manager", "pr@example.com": "pr"})


def test_disabled_by_default():
    # 沒設任何環境變數：維持原本單一 SA 的行為
    assert role_for("boss@example.com", env={}) is None
    assert hint_for(None) == ""


def test_mapping_case_insensitive_and_default_is_pr():
    env = {"CHATBOX_ROLES": MAP}
    assert role_for("boss@example.com", env=env).name == "manager"
    assert role_for(" BOSS@example.com ", env=env).name == "manager"
    assert role_for("pr@example.com", env=env).name == "pr"
    # 沒列在對照表的人、本機沒有 IAP header 的 "local"：最小權限
    assert role_for("someone@gmail.com", env=env).name == "pr"
    assert role_for("local", env=env).name == "pr"
    assert role_for(None, env=env).name == "pr"


def test_override_only_off_cloud_run():
    assert role_for("x@example.com", env={"CHATBOX_ROLE_OVERRIDE": "manager"}).name == "manager"
    # Cloud Run 上忽略 override，回到對照表（這裡沒有對照表 → pr）
    assert role_for("x@example.com", env={"CHATBOX_ROLE_OVERRIDE": "manager", "K_SERVICE": "data-chatbox"}).name == "pr"
    try:
        role_for("x@example.com", env={"CHATBOX_ROLE_OVERRIDE": "admin"})
        raise AssertionError("未知角色應該報錯")
    except ValueError:
        pass


def test_hints():
    assert hint_for(ROLES["manager"]) == ""
    hint = hint_for(ROLES["pr"])
    assert "Newsroom" in hint and hint.endswith("\n\n")
    # 提示有中文，所以必須和問題分開傳（ca_client / narrator 用問題判斷回答語言）
    assert _CJK.search(hint)
    assert not _CJK.search("What are Talks' top videos?")


def test_role_sa_names_match_setup_script():
    # 要和 ai_context/rls_poc/rls_config.py 的 ROLES 一致（那邊建 SA 與 policy）
    assert {r: ROLES[r].sa_id for r in ROLES} == {"manager": "chatbox-mgr-test", "pr": "chatbox-pr-test"}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
