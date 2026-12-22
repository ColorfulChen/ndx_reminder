#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
纳指100 每日定投判断提醒
====================================================
策略：纳指100收盘价在过去250个交易日(约1年)的价格分位
  - 分位 > 70% → 高估，今日不投
  - 分位 <= 70% → 今日投满 225 元

数据存储（本项目的改进点）：
  - 收盘价历史以 CSV 存在仓库 `data/ndx_history.csv`
  - 每次运行**只增量拉取「本地最后日期之后」的最新收盘价**，追加回 CSV。
  - 随后把文件 push 回仓库（见 workflow），实现长期持久化、可回溯，
    避免每次全量拉历史、也降低对上游数据源的依赖。

数据源：yfinance (Yahoo Finance)，纳指100 ticker = ^NDX（失败自动回退直连 chart 接口）
推送：Server酱 (sct.ftqq.com)，配置 SCT_SENDKEY
运行方式：GitHub Actions 定时 (cron) + workflow_dispatch 手动

依赖：python 3.10+, yfinance, requests
"""
import os
import csv
import json
import sys
import datetime as dt
import requests
from pathlib import Path

# ---------- 配置 ----------
# 以上参数均可用环境变量覆盖（尤其是通过 GitHub Actions 的 env 传入），便于不改代码调参。
SENDKEY = os.environ.get("SCT_SENDKEY", "")      # Server酱 Turbo 的 SendKey
TICKER = os.environ.get("DINGTOU_TICKER", "^NDX")        # 纳斯达克100 的 yfinance ticker
LOOKBACK = int(os.environ.get("DINGTOU_LOOKBACK", "250"))  # 分位计算窗口（交易日）
HIGH_THRESHOLD = float(os.environ.get("DINGTOU_THRESHOLD", "80.0"))  # 高估阈值(%): 分位>此值则不投
ALERT_LEAD = float(os.environ.get("DINGTOU_ALERT_LEAD", "15.0"))  # 开始推送的提前量(百分点)
ALERT_THRESHOLD = HIGH_THRESHOLD - ALERT_LEAD
DAILY_AMOUNT = float(os.environ.get("DINGTOU_DAILY", "225"))  # 每日定投额度(元)
SENDKEY_URL = "https://sctapi.ftqq.com/{key}.send"   # Server酱 Turbo 推送URL

BASE_DIR = Path(__file__).resolve().parent.parent
HISTORY_CSV = BASE_DIR / "data" / "ndx_history.csv"   # 本地全量收盘价历史


# ---------- 本地 CSV 读写 ----------
def load_history(csv_path=HISTORY_CSV):
    """读取本地历史收盘价。(返回 dict date->close 和 有序list(tuple))"""
    if not csv_path.exists():
        return {}, []
    date2close = {}
    ordered = []
    with open(csv_path, newline="") as f:
        r = csv.reader(f)
        next(r, None)  # 跳过表头
        for row in r:
            if len(row) < 2:
                continue
            dt_, val = row[0].strip(), float(row[1])
            if dt_ not in date2close:
                date2close[dt_] = val
                ordered.append((dt_, val))
    ordered.sort(key=lambda x: x[0])
    return date2close, ordered


def save_history(date2close, ordered, csv_path=HISTORY_CSV):
    """把有序数据写回 CSV（带表头）。"""
    ordered.sort(key=lambda x: x[0])
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "close"])
        for dt_, val in ordered:
            w.writerow([dt_, round(val, 4)])


# ---------- 增量拉取新数据 ----------
def fetch_since_year(ticker=TICKER):
    """拉取覆盖最近约1年+的收盘价，返回 (dates, closes) 旧->新。
    用于增量：我们会筛掉本地已存在的日期，只追加新的。"""
    errs = []
    # 方式A: yfinance
    try:
        import yfinance as yf
        df = yf.Ticker(ticker).history(period="1y", interval="1d",
                                       auto_adjust=False, timeout=20)
        if df is not None and not df.empty:
            df = df[["Close"]].dropna()
            dates = [d.strftime("%Y-%m-%d") for d in df.index]
            closes = [float(v) for v in df["Close"].tolist()]
            return dates, closes
    except Exception as e:
        errs.append(f"yfinance: {e}")
    # 方式B: 直连 chart 接口
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1y&interval=1d"
        hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
        r = requests.get(url, headers=hdr, timeout=20)
        r.raise_for_status()
        res = r.json()["chart"]["result"][0]
        ts = res["timestamp"]
        raw = res["indicators"]["quote"][0]["close"]
        dates, closes = [], []
        for t, c in zip(ts, raw):
            if c is None:
                continue
            dates.append(dt.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d"))
            closes.append(float(c))
        if dates:
            return dates, closes
    except Exception as e2:
        errs.append(f"chart: {e2}")
    raise RuntimeError("增量取数失败：" + "；".join(errs))


def incremental_update():
    """读本地历史 -> 增量拉取新数据 -> 追加写回。
    返回 (full_dates, full_closes) 即合并后的完整序列(旧->新)。"""
    date2close, ordered = load_history()
    # 本地最后日期（若无则从空开始）
    last_local = ordered[-1][0] if ordered else None

    # 拉新数据（近1年）
    new_dates, new_closes = fetch_since_year()

    added = 0
    for d_, v in zip(new_dates, new_closes):
        if last_local is None or d_ > last_local:
            if d_ not in date2close:
                date2close[d_] = v
                ordered.append((d_, v))
                added += 1

    if added:
        save_history(date2close, ordered)
        print(f"[数据更新] 本地新增 {added} 条，历史现共 {len(ordered)} 条")
    else:
        print(f"[数据更新] 无新增数据（本地最新 {last_local}），历史保持 {len(ordered)} 条")

    ordered.sort(key=lambda x: x[0])
    dates = [x[0] for x in ordered]
    closes = [x[1] for x in ordered]
    return dates, closes


# ---------- 判断 ----------
def percentile_rank(values, cur=None, window=LOOKBACK):
    """返回 cur(默认最新值) 在『最近 window 个交易日』中的价格分位(0-100)。
    内部强制只取传入序列的最后 window 个做窗口——即使调用方误传了全量历史，
    也不会把窗口外更久远的价格掺进分母，从源头杜绝『口径漂移』。

    用法：percentile_rank(all_closes)              # 自动取最近LOOKBACK个
          percentile_rank(all_closes, cur=某价)    # 指定当前价
          percentile_rank(all_closes, window=120)  # 自定义窗口
    """
    if cur is None:
        cur = values[-1]
    # 强约束：只取最近 window 个交易日作为比较基准
    w = list(values[-window:]) if len(values) >= window else list(values)
    n = len(w)
    if n == 0:
        return 50.0
    below = sum(1 for v in w if v < cur)
    return below / n * 100.0


def decide(percentile):
    if percentile > HIGH_THRESHOLD:
        return "SKIP", "高估暂停", 0
    else:
        return "BUY", "正常买入", DAILY_AMOUNT


def should_notify(percentile):
    """预警线以下不推送；到达预警线后每日推送买入/暂停信号。"""
    return percentile >= ALERT_THRESHOLD


def compute_decision(dates, closes):
    """纯决策函数：输入完整日期/收盘序列，输出 (指标dict) 供 main 与测试共用。
    分位 = percentile_rank 用最近 LOOKBACK 日窗口，不含历史掺水。"""
    last_date = dates[-1]
    last_close = closes[-1]
    win = closes[-LOOKBACK:]
    win_d = dates[-LOOKBACK:]
    pct = percentile_rank(closes)          # 内部强制近 LOOKBACK 窗口
    action, action_cn, daily = decide(pct)
    hi, lo = max(win), min(win)
    hi_date = win_d[win.index(hi)]
    lo_date = win_d[win.index(lo)]
    return {
        "last_date": last_date, "last_close": last_close,
        "pct": pct, "action": action, "action_cn": action_cn, "daily": daily,
        "notify": should_notify(pct),
        "hi": hi, "lo": lo, "hi_date": hi_date, "lo_date": lo_date, "win_len": len(win),
    }


# ---------- 推送 ----------
def push_serverchan(title, desp):
    if not SENDKEY:
        return False, "未配置 SCT_SENDKEY，跳过推送（本地调试可看输出）"
    url = SENDKEY_URL.format(key=SENDKEY)
    try:
        r = requests.post(url, data={"title": title, "desp": desp}, timeout=15)
        j = r.json()
        if j.get("code") == 0:
            return True, "推送成功"
        return False, f"推送失败: {j.get('message', r.text)}"
    except Exception as e:
        return False, f"推送异常: {e}"


def main():
    # 1) 增量更新本地历史，得到完整序列
    dates, closes = incremental_update()
    if len(closes) < 40:
        print(f"历史数据不足：仅 {len(closes)} 条。")
        sys.exit(1)

    # 2) 统一决策入口（与测试共用同一路径）
    r = compute_decision(dates, closes)
    last_date = r["last_date"]; last_close = r["last_close"]
    pct = r["pct"]; action = r["action"]; action_cn = r["action_cn"]; daily = r["daily"]
    hi = r["hi"]; lo = r["lo"]; hi_date = r["hi_date"]; lo_date = r["lo_date"]
    win_len = r["win_len"]

    line = f"**{action_cn}**（今日{'投满' if daily else '不投'} {f'¥{daily}' if daily else ''}）"
    desp = (
        f"### {action_cn}\n\n"
        f"- **信号**：{ '🔴 不投' if action=='SKIP' else '🟢 投 ¥{daily}' }\n"
        f"- 最新价（{last_date}）：**{last_close:.2f}**\n"
        f"- 今日 NDX（{last_date}）近{win_len}日价格分位：**{pct:.1f}%**\n"
        f"  - 分位 > {HIGH_THRESHOLD:.0f}% → 高估暂停\n"
        f"  - 分位 ≤ {HIGH_THRESHOLD:.0f}% → 正常买入\n"
        f"- 区间参考：近{win_len}日最高 {hi:.0f}（{hi_date}），最低 {lo:.0f}（{lo_date}）\n\n"
        f"---\n数据来源：Yahoo Finance (^NDX) · 历史数据本地缓存 · 策略：250日分位高估暂停\n"
        f"运行时间：{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )

    title = f"纳指定投提醒：{action_cn} ¥{daily}" if daily else f"纳指定投提醒：{action_cn} 今日不投"

    print(f"日期={last_date} 收盘={last_close:.2f} 分位={pct:.1f}% 动作={action_cn} 今日={daily}")
    print(f"窗口={win_len}日 最高={hi:.0f}({hi_date}) 最低={lo:.0f}({lo_date})")
    print(f"历史共{len(closes)}条 策略：分位>{HIGH_THRESHOLD}%高估暂停 | 否则投满¥{DAILY_AMOUNT}")

    if not r["notify"]:
        print(f"分位低于预警线 {ALERT_THRESHOLD:.1f}%，跳过推送")
        return

    ok, msg = push_serverchan(title, desp)
    print(f"Server酱: {msg}")
    if not ok and SENDKEY:
        sys.exit(2)


if __name__ == "__main__":
    main()
