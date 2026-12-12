from gtrending import fetch_repos
import pandas as pd
from datetime import datetime
import os
import re
import requests
from dotenv import load_dotenv

load_dotenv()
FEISHU_WEBHOOK = os.getenv("FEISHU_WEBHOOK", "")

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE, "output")
LOG_PATH = os.path.join(BASE, "run.log")
os.makedirs(OUT_DIR, exist_ok=True)

# 历史 csv 保留天数（可用环境变量 KEEP_CSV_DAYS 覆盖），超过则自动清理
KEEP_CSV_DAYS = int(os.getenv("KEEP_CSV_DAYS", "90"))
# run.log 超过该体积时只保留最近 LOG_KEEP_LINES 行，避免无限膨胀
LOG_MAX_BYTES = 512 * 1024
LOG_KEEP_LINES = 500


def log(msg):
    t = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{t}] {msg}\n"
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line)
    print(line, end="")
    try:
        if os.path.getsize(LOG_PATH) > LOG_MAX_BYTES:
            with open(LOG_PATH, "r", encoding="utf-8") as f:
                tail = f.readlines()[-LOG_KEEP_LINES:]
            with open(LOG_PATH, "w", encoding="utf-8") as f:
                f.writelines(tail)
    except Exception:
        pass


def send_feishu(text):
    if not FEISHU_WEBHOOK:
        log("未配置飞书webhook，跳过推送")
        return
    payload = {
        "msg_type": "text",
        "content": {"text": text}
    }
    try:
        resp = requests.post(FEISHU_WEBHOOK, json=payload, timeout=10)
        # 飞书即使 token 无效也返回 HTTP 200，必须看响应体里的 code 才能判断成功
        try:
            data = resp.json()
        except Exception:
            data = {}
        code = data.get("code")
        if resp.status_code == 200 and code == 0:
            log("✅ 飞书推送成功")
        else:
            msg = data.get("msg") or resp.text[:200]
            log(f"❌ 飞书推送失败：HTTP {resp.status_code}，code={code}，msg={msg}")
    except Exception as e:
        log(f"❌ 飞书推送异常：{e}")


def clean_text(value):
    """去掉抓取内容里的换行与多余空白。"""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def cleanup_old_csvs():
    """删除超过 KEEP_CSV_DAYS 天的历史 csv，控制仓库体积。"""
    removed = 0
    now = datetime.now()
    for fname in sorted(os.listdir(OUT_DIR)):
        if not (fname.startswith("github_trend_") and fname.endswith(".csv")):
            continue
        m = re.search(r"_(\d{8})\.csv$", fname)
        if not m:
            continue
        try:
            d = datetime.strptime(m.group(1), "%Y%m%d")
        except ValueError:
            continue
        if (now - d).days > KEEP_CSV_DAYS:
            try:
                os.remove(os.path.join(OUT_DIR, fname))
                removed += 1
            except Exception:
                pass
    if removed:
        log(f"🧹 已清理 {removed} 个超过 {KEEP_CSV_DAYS} 天的历史 csv")


def get_yesterday_df():
    files = [f for f in os.listdir(OUT_DIR) if f.startswith("github_trend_daily_") and f.endswith(".csv")]
    if not files:
        return None
    files.sort(reverse=True)
    for fname in files:
        try:
            return pd.read_csv(os.path.join(OUT_DIR, fname), encoding="utf-8-sig")
        except Exception:
            continue
    return None


def run(since="daily", max_push=10):
    try:
        repos = fetch_repos(since=since)
        rows = []
        for r in repos:
            rows.append({
                "repo": r["fullname"],
                "url": r["url"],
                "description": clean_text(r.get("description")),
                "language": clean_text(r.get("language")),
                "stars": r.get("stars"),
                "forks": r.get("forks")
            })
        today_df = pd.DataFrame(rows)
        today_set = set(today_df["repo"])

        yesterday_df = get_yesterday_df()
        add_list = []
        drop_list = []
        if yesterday_df is not None:
            yesterday_set = set(yesterday_df["repo"])
            add_list = sorted(list(today_set - yesterday_set))
            drop_list = sorted(list(yesterday_set - today_set))

        fname = os.path.join(OUT_DIR, f"github_trend_{since}_{datetime.now().strftime('%Y%m%d')}.csv")
        today_df.to_csv(fname, index=False, encoding="utf-8-sig")
        log(f"✅ 今日抓取完成：{fname}，总数：{len(today_df)}")

        msg = f"【GitHub Trending 每日播报】\n今日上榜总数：{len(today_df)}\n"
        if add_list:
            msg += f"\n🆕 新增上榜({len(add_list)}，展示前{max_push}个):\n"
            for name in add_list[:max_push]:
                row = today_df[today_df["repo"] == name].iloc[0]
                msg += f"- {name} | {row['url']}\n"
            if len(add_list) > max_push:
                msg += f"...还有 {len(add_list) - max_push} 条新增，详见csv\n"
        else:
            msg += "\n🆕 今日无新增上榜项目\n"

        if drop_list:
            msg += f"\n❌ 掉榜移出({len(drop_list)}):\n"
            for name in drop_list[:max_push]:
                msg += f"- {name}\n"
            if len(drop_list) > max_push:
                msg += f"...还有 {len(drop_list) - max_push} 条掉榜\n"
        else:
            msg += "\n❌ 今日无项目掉榜\n"

        log(msg)
        send_feishu(msg)
        cleanup_old_csvs()

    except Exception as e:
        err_msg = f"❌ 抓取脚本异常：{str(e)}"
        log(err_msg)
        send_feishu(err_msg)


if __name__ == "__main__":
    run("daily")
