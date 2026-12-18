"""ca_agent 各腳本共用的常數與憑證。"""
import os
import sys

import google.auth
from google.auth import impersonated_credentials

PROJECT = os.environ.get("GCP_PROJECT") or sys.exit("請先設定環境變數 GCP_PROJECT（GCP 專案 ID，見 .env.example）")
LOCATION = "global"  # CA API 沒有亞洲 endpoint；global 可查 asia-east1 的 dataset
PARENT = f"projects/{PROJECT}/locations/{LOCATION}"
# 設 CA_AGENT_ID 可改用測試 agent（例如 news-dept-social-test），先測再部署到正式版
AGENT_ID = os.environ.get("CA_AGENT_ID", "news-dept-social")
AGENT_NAME = f"{PARENT}/dataAgents/{AGENT_ID}"
SA_EMAIL = f"data-chatbox-ro@{PROJECT}.iam.gserviceaccount.com"
MAX_BILLED_BYTES = 5 * 1024**3

_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def operator_credentials():
    """操作者自己的 ADC。gcloud 預設的 quota project 可能是別的專案，改掛本專案。"""
    creds, _ = google.auth.default(scopes=_SCOPES)
    return creds.with_quota_project(PROJECT)


def sa_credentials(email=SA_EMAIL):
    """模擬 SA，預設是唯讀 SA data-chatbox-ro（操作者需在該 SA 上有 serviceAccountTokenCreator）。"""
    return impersonated_credentials.Credentials(
        source_credentials=operator_credentials(),
        target_principal=email,
        target_scopes=_SCOPES,
        lifetime=3600,
    )
