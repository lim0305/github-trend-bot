from gtrending import fetch_repos
import pandas as pd
from datetime import datetime
import os
import requests
from dotenv import load_dotenv

load_dotenv()
FEISHU_WEBHOOK = os.getenv("FEISHU_WEBHOOK", "")

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE, "output")
LOG_PATH = os.path.join(BASE, "run.log")
os.makedirs(OUT_DIR, exist_ok=True)


def log(msg):
    t = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{t}] {msg}\n"
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line)
    print(line, end="")


def send_feishu(text):
    if not FEISHU_WEBHOOK:
        log("未配置飞书webhook，跳过推送")
        return
    payload = {
        "msg_type": "text",
        "content": {"text": text}
    }
    try:
        requests.post(FEISHU_WEBHOOK, json=payload, timeout=10)
    except Exception as e:
        log(f"飞书推送失败：{e}")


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
                "description": r.get("description", ""),
                "language": r.get("language", ""),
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

    except Exception as e:
        err_msg = f"❌ 抓取脚本异常：{str(e)}"
        log(err_msg)
        send_feishu(err_msg)


if __name__ == "__main__":
    run("daily")
