# tcwsim

以《Good, Better, Best》（Larsson, 2021）的方法評估叫牌制度。第一階段：台中王制對抗 1NT 與書中九種防禦的比較。

開發計畫：`D:\0memo\0notes\Bridge\ccwLog\1129plan-GBBimplement_Opus55.md`
制度描述：bbDsl（`D:\myCode\bridge\bbDsl`）

## 安裝

```bash
uv sync --extra dev
uv run pytest
```

## 已完成的模組

| 模組 | 內容 | 位置 |
| --- | --- | --- |
| M0 | 專案骨架、uv 環境（Python 3.12、endplay 0.5.12、xlrd 2.0.1） | `pyproject.toml` |
| M1 | 比賽 .xls 的 Hands 工作表 → PBN／LIN；發牌者與身價檢查；唯一缺牌補全；去重 | `tcwsim/io/` |
| M2 | DDS 完整結果表（批次）；Law 77 計分；IMP 換算 | `tcwsim/dd/` |
| M3 | 向量化發牌器，無偏條件發牌（整副拒絕抽樣），可重現 | `tcwsim/deal/` |
| M4 | 手牌評估（HCP、牌型、LTC、控制數）、已顯示資訊模型 | `tcwsim/hand/` |
| M5（進場） | 11 種對抗 1NT 方案的第一叫；靜態分析與簽核文件（2026-11-29 已簽核） | `tcwsim/systems/`、`defs/REVIEW.md` |
| M5（後續） | 進場叫品語意表（接力、P/C、問叫的依據） | `tcwsim/systems/semantics.py` |
| M6 | 拍賣核心；叫牌引擎（東西家 1NT 系統、南北腳本、共用自然叫牌器）；抽樣審查檔 | `tcwsim/bidding/`、`tcwsim/report/samples.py`、`defs/auctions/` |

| M5（變體） | 實驗變體 TCW-C、TCW-S1、TCW-CS1（回答 v1.1 §21 #36、#31；未簽核） | `tcwsim/systems/defenses.py` |
| M5（v1.2） | 正式方案 `TCW-12`（2026-11-29 決定）：強 NT＝TCW-C，弱 NT＝TCW-CS1，依牌局自動切換 | `defenses.RESOLVED` |
| M7 | 合理性檢查器（GBB 五項＋資訊一致性），含植入錯誤測試 | `tcwsim/sanity/` |
| M9 | 兩室配對對抗、雙明手快取 | `tcwsim/match/runner.py` |
| M10 | IMP 向量化、bootstrap 區間、每 24 副換算、1NT 開叫率、進場叫品歸因 | `tcwsim/stats/` |

```bash
# 先備妥「開叫前 1–3 家 P」三層的牌與雙明手（每層約 8–11 分鐘，之後快取）
uv run python scripts/build_strata.py --n 10000
# 實驗：每 24 副依開叫位置分四層加權（省略 --strata 則用舊口徑：只算第一家開叫）
uv run python scripts/experiment.py E1 --n 20000 --strata 10000          # 重現 GBB 第 16 章（含閘門）
uv run python scripts/experiment.py E2 --n 20000 --strata 10000          # 加入台中王制，強 NT
uv run python scripts/experiment.py E3 --n 20000 --strata 10000 --weak   # 弱 NT
uv run python scripts/experiment.py E5 --n 20000 --strata 10000 --codes TCW-A,TCW-12,CAP,NAT
# 歸因：A 對 B 的得失集中在哪些進場叫品、兩室第一個不同的叫品
uv run python scripts/diagnose.py TCW-A NAT --n 20000
# 合理性檢查器標記率
uv run python scripts/sanity_rates.py 5000
```

第一階段報告：`D:\0memo\0notes\Bridge\ccwLog\1129sim-anti1NT_Opus55.md`（2026-11-30 依稽核修正後重跑，見其 §7.6）
稽核回應：`D:\0memo\0notes\Bridge\ccwLog\1130fix-GBBaudit_replyByOpus55.md`

```bash
# 大量驗證：合法性、已顯示資訊一致性、迫叫被 P、未完成（強、弱 NT 各 N 副 × 14 方案）
uv run python scripts/bulk.py 10000
# 重新產生抽樣審查檔
uv run python -m tcwsim.report.samples defs/auctions
```

```bash
# 重新產生簽核文件（每種條件 2 萬副）
uv run python -m tcwsim.systems.entry_report 20000 defs/REVIEW.md
```

## 用法

```bash
# 轉檔：讀 mpAll 的所有 .xls，輸出各賽事 PBN、去重後的總 PBN／LIN 與轉檔紀錄
uv run tcwsim convert D:/myCode/bridge/mpAll data
```

```bash
# 制度健檢（第二階段）：找 bbDsl 定義檔的缺口、重疊、工作預設與程式做不到的地方
# 需要 bbDsl：uv pip install --python .venv/Scripts/python.exe -e ../bbDsl（uv sync 之後要重裝）
.venv/Scripts/python -m tcwsim.cli audit <定義檔.yaml> -n 10000 --out audit.md
#   --gold <標準答案檔>    搭檔親填的叫序逐叫比對（格式見 tcwsim/audit/gold.py）
#   --reviewed <已審檔>    搭檔看過、確認順序沒問題的重疊，不再列出
#   --show <種子>          重演一副，逐叫列出符合的叫品
```

輸出（`data/`，不進版控）：

- `<賽事>.pbn`：各賽事的牌，附 DDS 結果表（`OptimumResultTable`）
- `mpAll-unique.pbn`、`mpAll-unique.lin`：去重後的全部牌
- `convert-log.md`：統計、異常板、補全紀錄、DDS 與 Excel 雙明手表的交叉驗證

## 驗證紀錄（2026-11-29）

- 單元測試 143 項通過（2026-11-30）。內容包括：發牌分佈對照精確理論值、11 種防禦的黃金測試、植入錯誤測試、稽核回歸測試、「東家不偷看」不變性測試；其中計分與 endplay 計分器窮舉比對 7 線 × 5 門 × 3 種加倍 × 2 種身價 × 14 種墩數，全部一致
- 51 個 .xls 中 39 個讀到牌；1,818 個板位 → 合法 1,729 → 不重複 1,244 副（空白 89、自動補全 1）
- 發牌者、身價標記與板號推算：0 項不符
- Excel 雙明手表有數字的 9,788 格與 DDS：**0 項不符**
- PBN、LIN 經 endplay 讀回：1,244／1,244 副的牌、發牌者、身價一致

## 資料格式備忘

Hands 工作表的版面、花色字型代碼與編碼問題，見 `tcwsim/io/xls_hands.py` 開頭的說明。
Excel 的雙明手表是**部分表**：有填的數字都等於「DDS 墩數 − 6」，但有些可成的合約被省略成 `~`（或 `-`）。
