"""deploy_agent.retarget 的測試：python ai_context/ca_agent/test_deploy_agent.py（需要 GCP_PROJECT，可隨便填）。"""
from deploy_agent import retarget

CFG = {
    "project": "p",
    "dataset": "news_dept_social",
    "tables": ["agg_news_dept_social_monthly"],
    "system_instruction": "只能查 `p.news_dept_social` 裡的表。總體成效查 `news_dept_social.agg_news_dept_social_monthly`。",
    "glossary": [{"term": "t", "description": "查 news_dept_social.fct_daily_traffic", "synonyms": []}],
    "example_queries": [{"question": "q", "sql": "SELECT * FROM `p.news_dept_social.agg_news_dept_social_monthly`"}],
}


def test_retarget_replaces_dataset_not_table_names():
    out = retarget(CFG, "news_dept_social_rls_test")
    assert out["dataset"] == "news_dept_social_rls_test"
    assert out["system_instruction"] == (
        "只能查 `p.news_dept_social_rls_test` 裡的表。總體成效查 `news_dept_social_rls_test.agg_news_dept_social_monthly`。")
    assert out["example_queries"][0]["sql"] == "SELECT * FROM `p.news_dept_social_rls_test.agg_news_dept_social_monthly`"
    assert out["glossary"][0]["description"] == "查 news_dept_social_rls_test.fct_daily_traffic"
    assert out["tables"] == CFG["tables"]
    assert CFG["dataset"] == "news_dept_social"  # 原 cfg 不被修改


if __name__ == "__main__":
    test_retarget_replaces_dataset_not_table_names()
    print("ok")
