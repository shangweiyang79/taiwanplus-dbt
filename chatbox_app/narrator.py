"""深入分析：用 CA API 的 FAST 模式取數，再由 Gemini Flash 依同一套業務規則撰寫分析。

為什麼不用 CA API 的 THINKING 模式（2026-10-15 實測）：
- THINKING 一題約 32–34 秒，其中「讀完資料後撰寫分析」就占 20–22 秒，而且資料要等到最後才一起送回。
- FAST 取數（約 10–15 秒）＋ gemini-3.8-flash 撰寫（約 6–7.5 秒，可串流）總共約 18–21 秒；
  3 題判斷型問題的品質與 THINKING 相當。
- 撰寫規則直接讀已部署 agent 的 system_instruction，不在這裡另存一份。
- 實測模型偶爾會抄錯數字（例如 2,345,678 寫成 2,345,123），所以 prompt 要求逐字照抄，
  並用 unmatched_numbers 檢查回答中的數字是否都能在查詢結果裡找到。
- 模型也會算錯（2026-12-01 q7：四平台合計 119,990,130 寫成 120,490,130），所以合計、佔比、
  與上一期的變化改由 derived.py 用程式算好放進 prompt，模型只能照抄、不可自己計算。
"""
import json
import re
from functools import lru_cache

from google import genai
from google.cloud import geminidataanalytics as gda
from google.genai import types

from ca_client import _CJK
from config import AGENT_NAME, NARRATOR_MODEL, PROJECT
from derived import derive

TASK = """

## 你現在的工作
根據使用者的問題與下面的「查詢結果」撰寫分析：
- 只能使用「查詢結果」和「程式計算的推算值」裡的數字；引用時逐字照抄（含千分位、小數與百分比），不可改寫或憑記憶重打。
- **不可自己做任何計算**（加總、相減、相除、成長率、佔比都不行）。需要的合計、小計、佔比、與上一期的變化都在「程式計算的推算值」裡；那裡沒有的推算值就不要寫，改列原始數字。
- 跨平台合計只在使用者問「總共／合計多少」時才引用，而且要註明各平台觀看門檻不同、只能看量級；其他問題不要寫跨平台合計，更不可拿它當開頭結論，也不要寫某平台佔全部的百分比。
- 先給一兩句結論，再條列各單位 / 各平台的數字依據。精簡，不要重複列同樣的數字。
- 若查詢結果不足以回答，直接說明缺什麼，不要猜。
- 最後一行附「查詢範圍：範圍｜指標（每日流量或影片層）｜期間｜來源表」。
"""


@lru_cache(maxsize=1)
def _gemini(credentials):
    # 要重複使用同一個 client：臨時建立的 client 會在串流讀完前被回收，
    # 出現「Cannot send a request, as the client has been closed」（2026-10-15 評估時踩到）
    return genai.Client(vertexai=True, project=PROJECT, location="global", credentials=credentials)


@lru_cache(maxsize=1)
def _rules(credentials):
    agent = gda.DataAgentServiceClient(credentials=credentials).get_data_agent(name=AGENT_NAME)
    return agent.data_analytics_agent.published_context.system_instruction + TASK


def narrate(credentials, question, results, history=(), context=""):
    """串流產生分析文字（generator of str）。history：同一對話中先前的問題，讓追問有上下文。
    context：附在問題前的額外說明（roles.py 的資料權限提示），不參與語言判斷。"""
    data = "\n\n".join(
        f"SQL:\n{r.get('sql') or '（命中範例查詢）'}\n結果（JSON）:\n{json.dumps(r['rows'], ensure_ascii=False)}"
        for r in results if r["rows"]
    )
    prior = "".join(f"- {q}\n" for q in history[-3:])
    figures, _ = derive(results)
    prompt = (f"先前的問題（供理解追問的上下文）：\n{prior}\n" if prior else "") + f"{context}問題：{question}\n\n查詢結果：\n{data}"
    prompt += f"\n\n程式計算的推算值（已驗算，直接照抄）：\n{figures or '（無：查詢結果只有一列或沒有可加總的數字）'}"
    if not _CJK.search(question):
        # prompt 框架是中文，英文問題要明講用英文回答（英文版的深入分析沒有進評估題組）
        prompt += '\n\nAnswer in English, including the final "Query scope:" line.'
    stream = _gemini(credentials).models.generate_content_stream(
        model=NARRATOR_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=_rules(credentials),
            temperature=0.2,
            thinking_config=types.ThinkingConfig(thinking_level="low"),
        ),
    )
    for chunk in stream:
        if chunk.text:
            yield chunk.text


def unmatched_numbers(answer, results):
    """回答中帶千分位的整數（≥ 1,000），在查詢結果與程式推算值（derived.py）裡都找不到的。只做提醒。"""
    # 擷取回答數字時不含正負號（「月減 -785,272」抓到 785,272），所以比對用絕對值；
    # 小數四捨五入成整數也算對得上（6,708.75 小時寫成「約 6,709 小時」）
    raw = [float(v) for r in results for row in r["rows"] for v in row.values()
           if isinstance(v, (int, float)) and not isinstance(v, bool)]
    values = {abs(round(v)) for v in raw + list(derive(results)[1])}
    # 排除「約 1,000 萬」這種概數寫法
    found = [int(n.replace(",", "")) for n in re.findall(r"(?<![\d.])\d{1,3}(?:,\d{3})+(?![\d.,])(?!\s*[萬億])", answer)]
    return sorted({n for n in found if n not in values})
