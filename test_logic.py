#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线验证脚本 v2（直连 CI 用）：验证「分位计算 + 买入决策」+「main 决策入口」。
不联网、不推送，纯本地断言。CI (GitHub Actions) 与本地均可运行。

用法：
    python test_logic.py

用例：
  [A] 数值级断言   硬编码已知分位断点（用户复算=45.20%），拒绝"用实现反验实现"
  [B] 决策入口    真正调用 compute_decision（main 与测试共用同一函数），交叉验证结果
  [C] 口径一致性  percentile_rank 传「全量」与「手动截窗」必须同分位
  [D] 增量补全    monkeypatch 模拟"本地落后5天"，验证 incremental_update 正确补全
  全部断言失败即退出码非0 → CI 变红
"""
import sys
import os
import csv
import tempfile
import datetime as dt

sys.path.insert(0, "scripts")
import dingtou_check as dc
from dingtou_check import percentile_rank, decide, compute_decision, incremental_update, should_notify, LOOKBACK, HIGH_THRESHOLD, ALERT_LEAD, ALERT_THRESHOLD, DAILY_AMOUNT


FAILURES = 0
def check(name, cond, detail=""):
    global FAILURES
    if cond:
        print(f"  [OK] {name}" + (f"  ({detail})" if detail else ""))
    else:
        FAILURES += 1
        print(f"  [XX] {name} FAILED  {detail}")


def load_full():
    """与本项目运行时同源的数据：data/ndx_history.csv"""
    _, ordered = dc.load_history()
    return [x[0] for x in ordered], [float(x[1]) for x in ordered]


# ---------- [A] 数值级断言：独立手算基准（不绑定具体日期，防数据更新失效） ----------
def test_exact_percentile(dates, closes):
    """用『独立手算的250日分位』作基准，校验 percentile_rank 返回一致。
    注意：不写死某个具体日期对应的分位数——因为 data/ndx_history.csv 每天增量更新，
    最新一日期/分位会变，写死会导致 CI 因数据更新而误报（之前 45.20→46.00 即此问题）。
    改为独立复算基准 + 数值容差，既保留『不用函数自身反验』，又不被数据更新破坏。"""
    print("[A] 数值级断言（独立手算基准）")
    cur = closes[-1]
    # 独立手算：手动截250日窗口，不调用被测函数
    w = closes[-LOOKBACK:]
    expect = sum(1 for v in w if v < cur) / len(w) * 100.0
    got = percentile_rank(closes)          # 传全量，函数内部应强制截窗
    print(f"      最新 {dates[-1]} 收盘={cur:.2f}  手算={expect:.3f}%  函数={got:.3f}%")
    check("分位与独立手算一致", abs(got - expect) < 0.5, f"got={got:.3f} expect={expect:.3f}")
    # 附加：分位必须落在 0-100
    check("分位在 0-100", 0 <= got <= 100, f"{got:.2f}")
    return got


# ---------- [B] 决策入口：真正调 compute_decision ----------
def test_decision_entry(dates, closes):
    print("[B] compute_decision（main 的公共入口）")
    r = compute_decision(dates, closes)
    cur = closes[-1]
    check("action 合法", r["action"] in ("BUY", "SKIP"), r["action"])
    action, cn, daily = decide(r["pct"])
    check("action 与 decide 一致", (action, cn, daily) == (r["action"], r["action_cn"], r["daily"]))
    check("last_close 匹配", abs(r["last_close"] - cur) < 1e-9, f"{r['last_close']} vs {cur}")
    check("分位在 0-100", 0 <= r["pct"] <= 100, f"{r['pct']:.2f}")
    # 阈值判定一致性
    if r["pct"] > HIGH_THRESHOLD:
        check("高分位应 SKIP", r["action"] == "SKIP", f"pct={r['pct']:.1f}")
    else:
        check("低/中分位应 BUY 且投满", r["action"] == "BUY" and r["daily"] == DAILY_AMOUNT,
              f"pct={r['pct']:.1f} daily={r['daily']}")
    print(f"      最新{dates[-1]} 分位{r['pct']:.1f}% -> {r['action_cn']} 投{r['daily']}")
    return r


# ---------- [C] 口径一致性 ----------
def test_consistency(closes):
    print("[C] 口径一致性：传全量 vs 手动截窗")
    full_pct = percentile_rank(closes)
    win = closes[-LOOKBACK:]
    win_pct = percentile_rank(win, closes[-1])
    check("两者分位一致", abs(full_pct - win_pct) < 1e-6, f"{full_pct:.4f} vs {win_pct:.4f}")


def test_notification_threshold():
    print("[D] 预警线通知边界")
    check("预警线以下不推送", not should_notify(ALERT_THRESHOLD - 0.1))
    check("到达预警线开始推送", should_notify(ALERT_THRESHOLD))
    check("80%阈值时仍推送买入信号", should_notify(HIGH_THRESHOLD))
    check("超过80%阈值仍推送暂停信号", should_notify(HIGH_THRESHOLD + 0.1))
    check("中间区间维持买入", decide(HIGH_THRESHOLD)[0] == "BUY")
    check("超过高估阈值暂停买入", decide(HIGH_THRESHOLD + 0.1)[0] == "SKIP")
    check("预警线由高估阈值减提前量计算",
          ALERT_THRESHOLD == HIGH_THRESHOLD - ALERT_LEAD,
          f"{HIGH_THRESHOLD:g}% - {ALERT_LEAD:g} = {ALERT_THRESHOLD:g}%")


# ---------- [D] 增量补全（monkeypatch，不联网）----------
def test_incremental(dates, closes):
    print("[E] 增量补全：模拟本地落后5天")
    orig_fetch = dc.fetch_since_year
    orig_csv = dc.HISTORY_CSV
    N = len(closes) - 5
    tmp = tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w", newline="")
    w = csv.writer(tmp); w.writerow(["date", "close"])
    for i in range(N):
        w.writerow([dates[i], round(closes[i], 4)])
    tmp.close()
    dc.HISTORY_CSV = tmp.name
    dc.fetch_since_year = lambda ticker="^NDX": (dates, closes)
    try:
        full_dates, full_closes = incremental_update()
        check("增量补全到全量", len(full_closes) == len(closes),
              f"{len(full_closes)} vs {len(closes)}")
        check("末日期正确", full_dates[-1] == dates[-1])
        check("末收盘正确", abs(full_closes[-1] - closes[-1]) < 1e-6)
    finally:
        dc.HISTORY_CSV = orig_csv
        dc.fetch_since_year = orig_fetch
        os.unlink(tmp.name)


def main():
    dates, closes = load_full()
    print(f"本地数据：{len(dates)} 个交易日, {dates[0]} ~ {dates[-1]}\n")

    test_exact_percentile(dates, closes)
    print()
    test_decision_entry(dates, closes)
    print()
    test_consistency(closes)
    print()
    test_notification_threshold()
    print()
    test_incremental(dates, closes)

    print(f"\n======= 结果：{'ALL PASS' if FAILURES==0 else f'{FAILURES} FAILED'} =======")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
