"""依 agent_config.yaml 建立或更新 Data Agent（projects/.../locations/global/dataAgents/news-dept-social）。

staging 與 published 兩份 context 設成一樣；BigQuery Studio 的 Agents 頁也看得到這個 agent。

Conversation logging（每一題的問題、回答、延遲、token 寫進 BigQuery）也由這裡設定，不要在 console 改：
下次部署會蓋回這裡的值。寫入 ca_agent_logs.agent_events（LOG_DATASET／LOG_TABLE），表由服務代理在第一題時自動建立；
服務代理 service-<專案編號>@gcp-sa-geminidataanalytics.iam.gserviceaccount.com 需要該 dataset 的 bigquery.dataEditor。
不會記錄 SQL（要 SQL 用對話紀錄裡的 BigQuery job ID 去查）；所有提問都經唯讀 SA，user_id 一律是 SA，
實際提問者看 Cloud Run 的 log。功能為 Preview，專案未登記時設定會被接受但不寫入任何資料。

用法（在 taiwanplus_dbt/ 下，先跑 build_agent_config.py）：
    python ai_context/ca_agent/deploy_agent.py

設 CA_DATASET 可讓 agent 改讀另一個 dataset（同名的表），例如 RLS 測試版：
    CA_AGENT_ID=news-dept-social-rls-test CA_DATASET=news_dept_social_rls_test python ai_context/ca_agent/deploy_agent.py
只在部署時代換 dataset、system_instruction 與範例 SQL 裡的表名，agent_config.yaml 不會改。
"""
import os
import re

import yaml
from google.api_core import exceptions
from google.cloud import geminidataanalytics as gda
from google.protobuf import field_mask_pb2

from common import AGENT_ID, AGENT_NAME, MAX_BILLED_BYTES, PARENT, operator_credentials

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DATASET = "ca_agent_logs"
LOG_TABLE = "agent_events"  # 測試 agent 也寫同一張，用 agent 欄位區分


def build_context(cfg):
    tables = [
        gda.BigQueryTableReference(project_id=cfg["project"], dataset_id=cfg["dataset"], table_id=t)
        for t in cfg["tables"]
    ]
    return gda.Context(
        system_instruction=cfg["system_instruction"],
        datasource_references=gda.DatasourceReferences(bq=gda.BigQueryTableReferences(table_references=tables)),
        options=gda.ConversationOptions(
            datasource=gda.DatasourceOptions(big_query_max_billed_bytes=MAX_BILLED_BYTES)
        ),
        example_queries=[
            gda.ExampleQuery(natural_language_question=q["question"], sql_query=q["sql"])
            for q in cfg["example_queries"]
        ],
        glossary_terms=[
            gda.GlossaryTerm(display_name=g["term"], description=g["description"], labels=g["synonyms"])
            for g in cfg["glossary"]
        ],
    )


def retarget(cfg, dataset):
    """把 cfg 裡的 dataset 換成另一個（表名不變）。只換完整的 dataset 名稱，不會動到 agg_news_dept_social_monthly 這類表名。"""
    pattern = re.compile(rf"(?<![\w-]){re.escape(cfg['dataset'])}(?!\w)")
    out = dict(cfg, dataset=dataset)
    out["system_instruction"] = pattern.sub(dataset, cfg["system_instruction"])
    out["example_queries"] = [dict(q, sql=pattern.sub(dataset, q["sql"])) for q in cfg["example_queries"]]
    out["glossary"] = [dict(g, description=pattern.sub(dataset, g["description"])) for g in cfg["glossary"]]
    return out


def main():
    with open(os.path.join(HERE, "agent_config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if os.environ.get("CA_DATASET") and os.environ["CA_DATASET"] != cfg["dataset"]:
        if AGENT_ID == "news-dept-social":
            raise SystemExit("CA_DATASET 只能用在測試 agent：請同時設定 CA_AGENT_ID")
        cfg = retarget(cfg, os.environ["CA_DATASET"])
        print(f"dataset 改為 {cfg['dataset']}")
    context = build_context(cfg)
    agent = gda.DataAgent(
        name=AGENT_NAME,
        # conversation logging 的 agent 欄位記的是顯示名稱，測試 agent 要不同名才分得開
        display_name="新聞部社群成效（唯讀）" + ("" if AGENT_ID == "news-dept-social" else f"（測試：{AGENT_ID}）"),
        description=f"TaiwanPlus 新聞部（Newsroom + Talks + Connected）社群成效問答；只讀 {cfg['dataset']}。",
        data_analytics_agent=gda.DataAnalyticsAgent(staging_context=context, published_context=context),
        bigquery_agent_analytics_enabled=True,
        bigquery_agent_analytics_table=gda.BigQueryTableReference(
            project_id=cfg["project"], dataset_id=LOG_DATASET, table_id=LOG_TABLE
        ),
    )
    client = gda.DataAgentServiceClient(credentials=operator_credentials())
    try:
        client.get_data_agent(name=AGENT_NAME)
        mask = field_mask_pb2.FieldMask(paths=[
            "display_name", "description", "data_analytics_agent",
            "bigquery_agent_analytics_enabled", "bigquery_agent_analytics_table",
        ])
        client.update_data_agent(data_agent=agent, update_mask=mask).result()
        print(f"已更新 {AGENT_NAME}")
    except exceptions.NotFound:
        client.create_data_agent(parent=PARENT, data_agent_id=AGENT_ID, data_agent=agent).result()
        print(f"已建立 {AGENT_NAME}")


if __name__ == "__main__":
    main()
