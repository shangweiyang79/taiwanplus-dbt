"""RLS 測試版：建立角色 SA、測試 dataset、表副本與 row access policy。

預設只印出計畫，不做任何變更；加 --apply 才執行（含 IAM 變更，由使用者自己跑）。
正式的 news_dept_social、data-chatbox-ro、正式 agent 都不會動到。

用法（在 taiwanplus_dbt/ 下）：
    python ai_context/rls_poc/setup_rls_poc.py              # 只看計畫
    python ai_context/rls_poc/setup_rls_poc.py --apply      # 建立（可重複執行，已存在的會略過）
    python ai_context/rls_poc/setup_rls_poc.py --refresh    # 只更新表副本的資料（保留 policy）
    python ai_context/rls_poc/setup_rls_poc.py --teardown   # 全部刪掉（dataset、SA、專案角色、測試 agent）

為什麼要另外複製成 table：RLS 只能掛在 table 上，news_dept_social 的 marts 都是 view。

更新資料不能用 CREATE OR REPLACE TABLE 或 WRITE_TRUNCATE：這兩種寫法會悄悄刪掉表上的 policy，
刪掉之後有讀取權的人就看得到全部列。--refresh 改用一個交易做 DELETE + INSERT，
policy 會留著，讀的人也不會看到空表（verify_rls_poc.py --demo-replace 可以實際看到 policy 被刪）。
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import time

from google.api_core import exceptions
from google.cloud import bigquery

from rls_config import (AGENT_ID, DATASET, HERE, MAX_BILLED_BYTES, PROJECT, PROJECT_ROLES, ROLES, SCOPE_COLUMN,
                        SRC_DATASET, TABLES, policy_name, sa_email)

OPERATOR = os.environ.get("OPERATOR_EMAIL") or sys.exit("請先設定環境變數 OPERATOR_EMAIL（見 .env.example）")


def gcloud(*args, check=True, retries=5):
    """執行 gcloud；SA 剛建立時 IAM 需要幾秒同步，所以失敗會重試。"""
    cmd = [shutil.which("gcloud"), *args, "--billing-project", PROJECT, "--quiet"]
    print("   $ gcloud " + " ".join(args))
    for attempt in range(retries if check else 1):
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0 or not check:
            return r
        print(f"     失敗（第 {attempt + 1} 次），10 秒後重試：{r.stderr.strip().splitlines()[-1][:150]}")
        time.sleep(10)
    raise RuntimeError(r.stderr)


def policy_sql(table, role):
    grantees = [f"serviceAccount:{sa_email(role)}"]
    if role == "manager":
        grantees.append(f"user:{OPERATOR}")  # 操作者要看得到全部列，才能更新副本與除錯
    grant = ", ".join(f'"{g}"' for g in grantees)
    return (f"CREATE OR REPLACE ROW ACCESS POLICY {policy_name(role)} ON `{PROJECT}.{DATASET}.{table}`\n"
            f"  GRANT TO ({grant})\n  FILTER USING ({ROLES[role][1]})")


def refresh_sql(table):
    src, dst = f"{PROJECT}.{SRC_DATASET}.{table}", f"{PROJECT}.{DATASET}.{table}"
    return (f"BEGIN TRANSACTION;\nDELETE FROM `{dst}` WHERE TRUE;\n"
            f"INSERT INTO `{dst}` SELECT * FROM `{src}`;\nCOMMIT TRANSACTION;")


def has_scope(client, table):
    return any(f.name == SCOPE_COLUMN for f in client.get_table(f"{PROJECT}.{DATASET}.{table}").schema)


def run(client, sql):
    cfg = bigquery.QueryJobConfig(maximum_bytes_billed=MAX_BILLED_BYTES, labels={"purpose": "rls-poc"})
    return client.query(sql, job_config=cfg).result()


def setup(apply):
    client = bigquery.Client(project=PROJECT) if apply else None

    print("1. 角色 service account 與專案角色")
    for role, (sa_id, flt) in ROLES.items():
        email = sa_email(role)
        print(f"   [{role}] {email}  filter: {flt}")
        if not apply:
            continue
        if gcloud("iam", "service-accounts", "describe", email, "--project", PROJECT, check=False).returncode != 0:
            gcloud("iam", "service-accounts", "create", sa_id, "--project", PROJECT,
                   "--display-name", f"Chatbox RLS test ({role})",
                   "--description", "RLS 測試版用；只能讀 news_dept_social_rls_test。用完以 --teardown 刪除")
        for r in PROJECT_ROLES:
            gcloud("projects", "add-iam-policy-binding", PROJECT,
                   "--member", f"serviceAccount:{email}", "--role", r, "--condition", "None")
        gcloud("iam", "service-accounts", "add-iam-policy-binding", email, "--project", PROJECT,
               "--member", f"user:{OPERATOR}", "--role", "roles/iam.serviceAccountTokenCreator")
    print(f"   專案角色：{', '.join(PROJECT_ROLES)}；{OPERATOR} 可模擬這兩個 SA")

    print(f"2. dataset {DATASET}（和 {SRC_DATASET} 同區域）")
    if apply:
        src = client.get_dataset(f"{PROJECT}.{SRC_DATASET}")
        ds = bigquery.Dataset(f"{PROJECT}.{DATASET}")
        ds.location = src.location
        ds.description = "Chatbox RLS 測試版：news_dept_social 的 table 副本＋row access policy。可用 setup_rls_poc.py --teardown 刪除。"
        client.create_dataset(ds, exists_ok=True)

    print("3. 表副本（CREATE TABLE AS SELECT，已存在就略過）＋ row access policy")
    for t in TABLES:
        print(f"   {t}")
        if not apply:
            continue
        dst = f"{PROJECT}.{DATASET}.{t}"
        try:
            client.get_table(dst)
            print("     表已存在，略過複製（要更新資料用 --refresh）")
        except exceptions.NotFound:
            run(client, f"CREATE TABLE `{dst}` AS SELECT * FROM `{PROJECT}.{SRC_DATASET}.{t}`")
        if has_scope(client, t):
            for role in ROLES:
                run(client, policy_sql(t, role))
            print(f"     policy：{', '.join(policy_name(r) for r in ROLES)}")
        else:
            print(f"     沒有 {SCOPE_COLUMN} 欄位，不加 policy（兩個角色都看得到全部）")
    if not apply:
        print("   有 dept_scope 的表會建立：\n" + "\n".join("     " + policy_sql("<table>", r).replace("\n", "\n     ")
                                                       for r in ROLES))

    # policy 建好之後才給讀取權，避免中間有一段時間 SA 看得到全部列
    print(f"4. {DATASET} 的 READER：兩個角色 SA")
    if apply:
        ds = client.get_dataset(f"{PROJECT}.{DATASET}")
        entries = list(ds.access_entries)
        backup = os.path.join(HERE, "acl_backup", datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        os.makedirs(backup, exist_ok=True)
        with open(os.path.join(backup, f"{DATASET}.json"), "w", encoding="utf-8") as f:
            json.dump([x.to_api_repr() for x in entries], f, ensure_ascii=False, indent=2)
        new = [bigquery.AccessEntry("READER", "userByEmail", sa_email(r)) for r in ROLES
               if not any(x.entity_type == "userByEmail" and x.entity_id == sa_email(r) for x in entries)]
        if new:
            ds.access_entries = entries + new
            client.update_dataset(ds, ["access_entries"])
        print(f"   完成（原 ACL 備份在 {backup}）")

    print("\n" + ("完成。接著跑 verify_rls_poc.py" if apply else "== DRY-RUN：沒有做任何變更，加 --apply 才執行"))


def refresh():
    client = bigquery.Client(project=PROJECT)
    for t in TABLES:
        run(client, refresh_sql(t))
        n = list(run(client, f"SELECT COUNT(*) AS n FROM `{PROJECT}.{DATASET}.{t}`"))[0].n
        print(f"   {t}: {n:,} 列（policy 保留）")


def teardown():
    client = bigquery.Client(project=PROJECT)
    print(f"1. 刪除 dataset {DATASET}")
    client.delete_dataset(f"{PROJECT}.{DATASET}", delete_contents=True, not_found_ok=True)
    print("2. 移除專案角色並刪除 SA")
    for role in ROLES:
        email = sa_email(role)
        for r in PROJECT_ROLES:
            gcloud("projects", "remove-iam-policy-binding", PROJECT,
                   "--member", f"serviceAccount:{email}", "--role", r, "--condition", "None", check=False)
        gcloud("iam", "service-accounts", "delete", email, "--project", PROJECT, check=False)
    print(f"3. 刪除測試 agent {AGENT_ID}")
    from google.cloud import geminidataanalytics as gda
    from common import PARENT, operator_credentials
    try:
        gda.DataAgentServiceClient(credentials=operator_credentials()).delete_data_agent(
            name=f"{PARENT}/dataAgents/{AGENT_ID}").result()
    except exceptions.NotFound:
        print("   不存在，略過")
    print("完成")


def main():
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="真的執行變更（預設只印計畫）")
    g.add_argument("--refresh", action="store_true", help="用 DELETE + INSERT 交易更新表副本，保留 policy")
    g.add_argument("--teardown", action="store_true", help="刪除 dataset、SA、專案角色與測試 agent")
    args = p.parse_args()
    if args.refresh:
        refresh()
    elif args.teardown:
        teardown()
    else:
        setup(args.apply)


if __name__ == "__main__":
    main()
