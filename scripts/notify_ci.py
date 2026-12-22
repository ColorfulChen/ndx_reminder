#!/usr/bin/env python3
"""Send a Server酱 CI test notification with the latest stored NDX percentile."""
import os
import sys

from scripts.dingtou_check import HISTORY_CSV, SENDKEY, compute_decision, load_history, push_serverchan


def build_ci_message(dates, closes, run_url):
    if not closes:
        raise ValueError("NDX 历史数据为空，无法生成 CI 测试推送")

    decision = compute_decision(dates, closes)
    title = "纳指定投 CI 推送测试"
    description = (
        "这是一条 CI 成功测试推送。\n\n"
        f"NDX 最新数据日期：{decision['last_date']}\n\n"
        f"NDX 价格分位：{decision['pct']:.1f}%\n\n"
        f"CI 运行记录：{run_url}"
    )
    return title, description


def main():
    if not SENDKEY:
        print("未配置 SCT_SENDKEY，跳过 CI 测试推送")
        return 0

    _, ordered = load_history(HISTORY_CSV)
    dates = [date for date, _ in ordered]
    closes = [close for _, close in ordered]
    title, description = build_ci_message(
        dates,
        closes,
        run_url=os.environ["GITHUB_RUN_URL"],
    )
    ok, message = push_serverchan(title, description)
    if not ok:
        raise RuntimeError(message)
    print("CI 测试推送已发送")
    return 0


if __name__ == "__main__":
    sys.exit(main())
