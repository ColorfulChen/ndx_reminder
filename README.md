# 纳指每日定投提醒（Server酱推送）

每天自动判断"今天该不该买纳斯达克100指数基金"，通过 **Server酱** 推送到你的微信。

## 策略逻辑

- 取纳指100指数（`^NDX`）最近 **250 个交易日**的收盘价
- 计算今日收盘价在这个窗口内的 **价格分位**（0~100%）
- **分位 > 80%** → 高估，今日**不投**
- **分位 ≤ 80%** → **投满 225 元**

> 说明：价格分位与 PE 分位方向高度一致，且无需付费数据源即可实时计算，故用价格分位作信号。数据来自 Yahoo Finance（免费、无需 key）。

### 数据存储方式（避免每次全量拉取）
- 纳指100收盘价历史以 CSV 存在仓库 `data/ndx_history.csv`（已预置到 2026-12-02，共 733 条）
- 每次运行**只增量拉取「本地最后日期之后」的最新收盘价**（忽略已存在日期），追加回 CSV
- workflow 运行完后自动 `git push` 把更新后的数据文件推回仓库 → **数据在仓库中持久化、可回溯**
- 好处：不重复拉历史、对上游数据源几乎零依赖、历史数据仓库自带一份

## 效果（用 2025-01 ~ 2026-12 真实数据回测）

默认策略为**分位>80%不投**，回测结果：

| 方案 | 累计收益 | 最大回撤 | 夏普 | 买入日占比 |
|---|---|---|---|---|
| 固定定投 225/天 | +6.05% | 13.18% | 0.068 | 100% |
| **高估暂停（阈值80%，本方案）** | **+12.95%** | **9.31%** | **0.217** | 约43% |

> 阈值参考：60%→收益+16.81%/夏普0.30（资金效率最高）；80%→绝对收益最高(+¥5,800)、回撤最小；85%→投入更多但边际收益递减。各档回撤均在9%~11%，都不算大。

---

## 一、前期准备

### 1. 注册 Server酱（Turbo 版）
1. 打开 **https://sct.ftqq.com/** 用微信扫码登录
2. 进入「SendKey」页面，复制你的 SendKey（形如 `SCTXXXXXXXX...` 的长串）
   - 这是你的私有凭据，不要泄露到代码或公开仓库

### 2. 准备 GitHub 仓库
把本目录内容推到一个 **GitHub 私有仓库**（建议私有，避免任何敏感信息暴露）。

---

## 二、配置 GitHub Secret

1. 在 GitHub 仓库页面进入 **Settings → Secrets and variables → Actions**
2. 点击 **New repository secret**
3. Name 填：`SCT_SENDKEY`
4. Value 填：你刚才复制的 Server酱 SendKey
5. 保存

> 脚本用 `secrets.SCT_SENDKEY` 读取，不用把它写进代码。

---

## 三、使用

### 首次手动测试
在仓库的 **Actions** 标签页，选中「纳指每日定投提醒」工作流，点 **Run workflow** 手动触发一次。
- 如果正常，几秒后你的微信会收到一条推送。
- 报错则在 Actions 运行日志里查看。

### 每日自动运行
工作流已在 `.github/workflows/daily-check.yml` 配置：
```yaml
- cron: '0 10 * * 1-5'
```
- 周一至周五 **北京时间 18:00** 自动运行一次
- 此时美股上一交易日已收盘，正好在 A 股交易日前一晚决定次日是否定投
- 无需你手动操作，只要仓库存在且有该 workflow，GitHub 就会按时触发

---

## 四、文件说明

| 文件 | 作用 |
|---|---|
| `scripts/dingtou_check.py` | 核心脚本：增量更新本地数据→算分位→判定→推Server酱 |
| `data/ndx_history.csv` | 纳指100收盘价历史（仓库持久化，脚本每次增量更新并 push）|
| `.github/workflows/daily-check.yml` | GitHub Actions 定时任务（每日推送提醒 + push 数据文件）|
| `.github/workflows/ci-test.yml` | **CI 流水线**：每次推送代码/PR 自动跑测试 |
| `requirements.txt` | 依赖（yfinance、requests） |
| `.gitignore` | 忽略临时与本地凭据文件 |
| `test_logic.py` | 核心逻辑测试（分位/决策/增量，无需联网）|

> `test_logic.py` 不联网、不推送，用仓库内 `data/ndx_history.csv` 的真实历史验证判断逻辑。**已接入 CI**：每次 push 代码或发 PR 时，GitHub Actions 会自动运行它，有断言失败会标红并阻止合并，防止口径漂移等问题回归。

> **初始化提示**：`data/ndx_history.csv` 已预置完整历史（733条），首次上传仓库时记得把它一起 commit（`.gitignore` 不会忽略它）。之后每次 workflow 运行会自动把新收盘价追加进文件并 push 回仓库。

---

## 五、自定义

### 策略参数（推荐通过 workflow 的 env 配置，无需改代码）

各参数在 `.github/workflows/daily-check.yml` 的 `env` 段配置，也支持环境变量覆盖脚本默认值：

| 环境变量 | 默认值 | 含义 |
|---|---|---|
| `DINGTOU_THRESHOLD` | 80 | 高估阈值(%)：分位 > 此值则当日不投 |
| `DINGTOU_DAILY` | 225 | 每日定投额度(元) |
| `DINGTOU_LOOKBACK` | 250 | 分位计算窗口（交易日） |
| `DINGTOU_TICKER` | ^NDX | 标的指数 ticker |

> 脚本已改为从环境变量读取，`workflow` 的 `env` 段是推荐改法（改完 commit 即可）。改 `.py` 里也可，但会被 env 覆盖。

### 运行频率
- **运行时间**：`.github/workflows/daily-check.yml` 里 `cron` 表达式（当前为周一至周五北京18:00）

---

## 常见问题

**Q：推送没收到？**
- 先手动 Run workflow 看日志是否报错
- 检查 Secret 名是否为 `SCT_SENDKEY` 且无多余空格
- 检查 Server酱「消息通道」里微信推送是否启用、是否被折返/折叠

**Q：Actions 不自动运行？**
- 免费版 GitHub 仓库只要近 60 天内有提交即可触发 cron
- 长时间不提交，可手动 Run workflow 一次维持激活

> 免责声明：本程序仅作个人定投决策提醒参考，不构成投资建议。市场有风险，决策需自行判断。
