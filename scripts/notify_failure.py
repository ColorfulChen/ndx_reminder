#!/usr/bin/env python3
"""Send a Server酱 notification for a failed GitHub Actions run."""
import json
import os
import sys
import urllib.parse
import urllib.request


def send_failure_notification(sendkey, run_url, workflow, run_attempt, opener=None):
    description = (
        f"工作流：{workflow}\n\n"
        f"运行次数：{run_attempt}\n\n"
        f"程序运行失败，请查看日志：{run_url}"
    )
    data = urllib.parse.urlencode({
        "title": "纳指定投程序运行失败",
        "desp": description,
    }).encode()
    request = urllib.request.Request(
        f"https://sctapi.ftqq.com/{sendkey}.send",
        data=data,
    )
    open_url = opener or urllib.request.urlopen
    with open_url(request, timeout=15) as response:
        result = json.load(response)
    if result.get("code") != 0:
        raise RuntimeError("Server酱未能接收程序运行失败通知")


def main():
    sendkey = os.environ.get("SCT_SENDKEY", "")
    if not sendkey:
        print("未配置 SCT_SENDKEY，跳过运行失败通知")
        return 0

    send_failure_notification(
        sendkey,
        os.environ["GITHUB_RUN_URL"],
        os.environ["GITHUB_WORKFLOW"],
        os.environ["GITHUB_RUN_ATTEMPT"],
    )
    print("运行失败通知已发送")
    return 0


if __name__ == "__main__":
    sys.exit(main())
