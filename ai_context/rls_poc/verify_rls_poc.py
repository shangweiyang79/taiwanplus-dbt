"""驗證 RLS 測試版：分別模擬主管與 PR 的 SA，確認各自看到的列對不對。

檢查項目：
- 有 dept_scope 的表：主管的各單位列數＝副本全部；PR 只看得到 newsroom，而且 newsroom 的列數＝副本裡的 newsroom
  （基準是操作者看到的副本；另外印出副本和 news_dept_social 原表的列數差，差很多時跑 setup --refresh）
- 沒有 dept_scope 的表：兩個角色都看得到全部
- PR 明確查 talks 時拿到 0 列（不是報錯，RLS 是默默少給）
- 列出 INFORMATION_SCHEMA.ROW_ACCESS_POLICIES

--demo-replace：在測試 dataset 建一張暫存表＋policy，用 CREATE OR REPLACE 重建後再數一次 policy，
實際看到「重建表會刪掉 policy」（ETL 覆寫的地雷）。只動暫存表，結束時刪除。

用法（在 taiwanplus_dbt/ 下，先跑 setup_rls_poc.py --apply）：
    python ai_context/rls_poc/verify_rls_poc.py [--demo-replace]
"""
import argparse
import os
import sys
from collections import Counter

from google.api_core import exceptions
from google.cloud import bigquery

from rls_config import DATASET, MAX_BILLED_BYTES, PROJECT, ROLES, SCOPE_COLUMN, SRC_DATASET, TABLES, sa_email
from common import sa_credentials  # noqa: E402  rls_config 會把 ca_agent/ 加進 sys.path

OPERATOR = os.environ.get("OPERATOR_EMAIL") or sys.exit("請先設定環境變數 OPERATOR_EMAIL（見 .env.example）")
CFG = bigquery.QueryJobConfig(maximum_bytes_billed=MAX_BILLED_BYTES, labels={"purpose": "rls-poc-verify"})


def scope_counts(client, dataset, table):
    sql = f"SELECT {SCOPE_COLUMN} AS s, COUNT(*) AS n FROM `{PROJECT}.{dataset}.{table}` GROUP BY 1"
    return Counter({r.s: r.n for r in client.query(sql, job_config=CFG).result()})


def total(client, dataset, table):
    return list(client.query(f"SELECT COUNT(*) AS n FROM `{PROJECT}.{dataset}.{table}`", job_config=CFG).result())[0].n


def expected(role, src_counts):
    """依角色的 filter 推出應該看到的各單位列數。"""
    flt = ROLES[role][1]
    if flt == "TRUE":
        return src_counts
    scope = flt.split("=")[1].strip().strip("'")
    return Counter({scope: src_counts[scope]})


def check_roles(me):
    results = []
    clients = {r: bigquery.Client(project=PROJECT, credentials=sa_credentials(sa_email(r))) for r in ROLES}
    for t in TABLES:
        scoped = any(f.name == SCOPE_COLUMN for f in me.get_table(f"{PROJECT}.{DATASET}.{t}").schema)
        if scoped:
            # 基準＝操作者（policy 是 TRUE）看到的副本全部列；不直接比原表，因為副本建立後原表每天會長
            src = scope_counts(me, DATASET, t)
            for role, c in clients.items():
                try:
                    got = scope_counts(c, DATASET, t)
                    want = expected(role, src)
                    results.append((f"[{role}] {t}", got == want, _fmt(got) + ("" if got == want else f"  應為 {_fmt(want)}")))
                except exceptions.GoogleAPICallError as e:
                    results.append((f"[{role}] {t}", False, _short(e)))
        else:
            n_src = total(me, DATASET, t)
            for role, c in clients.items():
                try:
                    n = total(c, DATASET, t)
                    results.append((f"[{role}] {t}（無 policy）", n == n_src, f"{n:,} 列"))
                except exceptions.GoogleAPICallError as e:
                    results.append((f"[{role}] {t}（無 policy）", False, _short(e)))

    # PR 明確篩別的單位：RLS 不報錯，只是 0 列
    if "pr" in clients:
        sql = (f"SELECT COUNT(*) AS n FROM `{PROJECT}.{DATASET}.fct_daily_traffic` "
               f"WHERE {SCOPE_COLUMN} = 'talks'")
        n = list(clients["pr"].query(sql, job_config=CFG).result())[0].n
        results.append(("[pr] 篩 talks → 應為 0 列", n == 0, f"{n:,} 列"))
    return results


def staleness(me):
    print("\n== 副本 vs 原表列數（原表每天會長，差異大時跑 setup_rls_poc.py --refresh）")
    for t in TABLES:
        print(f"  {t:<40} 副本 {total(me, DATASET, t):>8,}　原表 {total(me, SRC_DATASET, t):>8,}")


def list_policies(me):
    print("\n== INFORMATION_SCHEMA.ROW_ACCESS_POLICIES")
    sql = (f"SELECT table_name, row_access_policy_name, filter_predicate "
           f"FROM `{PROJECT}.{DATASET}.INFORMATION_SCHEMA.ROW_ACCESS_POLICIES` ORDER BY 1, 2")
    for r in me.query(sql, job_config=CFG).result():
        print(f"  {r.table_name:<40} {r.row_access_policy_name:<14} {r.filter_predicate}")


def demo_replace(me):
    """CREATE OR REPLACE TABLE 會刪掉 policy；DELETE + INSERT 不會。"""
    print("\n== 示範：重建表會刪掉 policy")
    t = f"{PROJECT}.{DATASET}.zz_rls_replace_demo"

    def n_policies():
        sql = (f"SELECT COUNT(*) AS n FROM `{PROJECT}.{DATASET}.INFORMATION_SCHEMA.ROW_ACCESS_POLICIES` "
               f"WHERE table_name = 'zz_rls_replace_demo'")
        return list(me.query(sql, job_config=CFG).result())[0].n

    try:
        me.query(f"CREATE OR REPLACE TABLE `{t}` AS SELECT 'talks' AS {SCOPE_COLUMN}, 1 AS x", job_config=CFG).result()
        me.query(f"CREATE ROW ACCESS POLICY demo ON `{t}` GRANT TO (\"serviceAccount:{sa_email('pr')}\") "
                 f"FILTER USING ({SCOPE_COLUMN} = 'talks')", job_config=CFG).result()
        # 表上有 policy 時，DELETE／UPDATE 要求執行者有 TRUE 的 policy（2026-12-18 實測：否則
        # "User does not have full access ... due to row access policies"），所以操作者要另外給一條
        me.query(f"CREATE ROW ACCESS POLICY demo_operator ON `{t}` GRANT TO (\"user:{OPERATOR}\") "
                 f"FILTER USING (TRUE)", job_config=CFG).result()
        before = n_policies()
        me.query(f"BEGIN TRANSACTION; DELETE FROM `{t}` WHERE TRUE; INSERT INTO `{t}` VALUES ('talks', 2); "
                 f"COMMIT TRANSACTION;", job_config=CFG).result()
        after_dml = n_policies()
        me.query(f"CREATE OR REPLACE TABLE `{t}` AS SELECT 'talks' AS {SCOPE_COLUMN}, 3 AS x", job_config=CFG).result()
        after_replace = n_policies()
        print(f"  建立後 {before} 個 → DELETE+INSERT 後 {after_dml} 個 → CREATE OR REPLACE 後 {after_replace} 個")
        return [("DELETE+INSERT 保留 policy", after_dml == before, f"{after_dml} 個"),
                ("CREATE OR REPLACE 刪掉 policy（預期如此）", after_replace == 0, f"{after_replace} 個")]
    finally:
        me.delete_table(t, not_found_ok=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--demo-replace", action="store_true", help="示範 CREATE OR REPLACE 會刪掉 policy")
    args = p.parse_args()
    me = bigquery.Client(project=PROJECT)
    results = check_roles(me)
    list_policies(me)
    staleness(me)
    if args.demo_replace:
        results += demo_replace(me)

    print()
    ok_all = True
    for name, ok, detail in results:
        ok_all &= ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name:<50} {detail}")
    print("\n結果：" + ("全部通過" if ok_all else "有失敗項目"))
    sys.exit(0 if ok_all else 1)


def _fmt(c):
    return "、".join(f"{k}={v:,}" for k, v in sorted(c.items())) or "0 列"


def _short(e):
    return getattr(e, "message", str(e)).splitlines()[0][:110]


if __name__ == "__main__":
    main()
