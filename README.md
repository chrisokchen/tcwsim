# tcwsim

以《Good, Better, Best》（Larsson, 2021）的方法評估叫牌制度。第一階段：台中王制對抗 1NT 與書中九種防禦的比較。

制度描述：bbDsl（另一個專案，需另外安裝，見下方「制度健檢」）。
開發計畫、研究紀錄、制度定義檔與研究資料放在私有資料夾（預設 `ccwLog/`，可用環境變數 `TCWSIM_PRIVATE` 指定），不進版控。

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

第一階段報告與稽核回應在私有資料夾（2026-11-30 依稽核修正後重跑）。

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
uv run tcwsim convert <放 mpAll .xls 的資料夾> data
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

## 研究流程（R1，2026-12-05）

| 模組 | 內容 | 位置 |
| --- | --- | --- |
| 計分核心 | 逐身價配對、四身價等權、缺格界限；雙明手缺格不當 0 墩 | `tcwsim/experiment/scoring.py`、`tcwsim/report/records.py` |
| 統計與判讀 | 每 24 副區間、缺失界限、判讀規則 v1 | `tcwsim/stats/freq_ci.py`、`tcwsim/stats/decide.py` |
| 設定檔與鎖定 | 實驗設定檔、三段鎖定（登錄／封存）、重現包 | `tcwsim/experiment/spec.py`、`manifest.py` |
| 局面引擎 | 公開狀態與記憶分開；舊模式（重演）與嚴格模式（不可評分要記原因）；研究掛鉤 | `tcwsim/engine/`、`tcwsim/opponents/after_1M.py` |
| 機會與牌池 | 1M 機會與分歧計數；逐批可續跑的牌池；雙明手快取 | `tcwsim/deal/predicates.py`、`tcwsim/experiment/freq.py`、`pool.py` |
| 特約比較 | 基準對候選、可證明才跳過的加速、最小與完整報告、研究用 PBN／LIN | `tcwsim/experiment/run_var.py`、`study.py`、`tcwsim/report/var_report.py`、`tcwsim/io/research.py` |
| 牌情研究 | 固定起點、候選叫品兩兩比較、研究規則以掛鉤提供 | `tcwsim/experiment/run_sit.py` |
| 健檢 v1.1 | 前後比較（`audit-diff`）、帶指紋的已審檔、三種比例 | `tcwsim/audit/` |

```bash
# 由私有產生器產生變體；基準版雜湊必須等於登錄值
.venv/Scripts/python -m tcwsim.cli variants <產生器資料夾> <輸出資料夾> --base-hash <前 12 碼以上> \
    --variant wide:TCW_ACCEPT=wide --variant tight:TCW_ACCEPT=tight
# 兩版健檢比較：消失的問題、新的問題、改變的叫序
.venv/Scripts/python -m tcwsim.cli audit-diff <舊版.yaml> <新版.yaml> -n 5000 --gold <標準答案> --out diff.md
# 從設定檔跑一個階段（pilot → main → holdout），結果在 <私有資料夾>/runs/<實驗名>/<階段>/
.venv/Scripts/python -m tcwsim.cli run-var <設定檔.yaml> --stage pilot
# 隔離重播：新的空資料夾、只用重現包、重解雙明手，逐桌比對包內結果
.venv/Scripts/python -m tcwsim.cli replay-pack <結果資料夾>/pack.zip <新資料夾> --stage pilot
# 逐叫重看一副
.venv/Scripts/python -m tcwsim.cli show <結果資料夾> <牌號> --cand <候選> --layer contest --style 保守
# commit 前檢查有沒有私有資料
.venv/Scripts/python tools/check_private.py
```

設定檔（`kind: variant`）中 `run-var` 會讀的選填欄位：`breakdown`（M／resp／vul）、`pending`
（列在報告第 11 節，封存後仍可改）、`standards.decision_rule`（v1；v2 在未評分的牌可能翻轉方向時，
結論首句寫「全體方向待定」）。還沒實作的欄位（`sensitivity`、`reference`、`source`、`review`、
`*_per_occurrence`）會被點名拒絕，不會默默略過。保留批次的報告以主跑結論為準，逐風格對照。

測試分組（`pyproject.toml` 的 markers）：

```bash
.venv/Scripts/python -m pytest -m "not private and not slow"   # 公開組：只用合成資料
.venv/Scripts/python -m pytest -m "private and not slow"       # 私有組：需要私有資料夾
.venv/Scripts/python -m pytest -m "private and slow"           # 舊研究的完整重演（數分鐘到數十分鐘）
```

`tests/private/` 裡是公開的測試骨架：制度檔名、邊界牌、預期叫序與研究規則都放在私有案例包
`<私有資料夾>/fixtures/cases.json`，沒有這個檔時整組略過。

## 通用無干擾引擎（R2，進行中）

| 模組 | 內容 | 位置 |
| --- | --- | --- |
| 無干擾拍賣 | 任一家發牌、任一身價；一方照定義檔叫、另一方全程 Pass；座位、已 Pass、身價的覆寫由 bbDsl 套用；共用收尾 v1；嚴格模式列不可評分 | `tcwsim/engine/uninterfered.py` |
| 和 bbDsl 比對 | 逐叫比對、收尾使用率、無法執行的項目、速度 | `tools/compare_bbdsl.py` |

需要 bbDsl 含 `choose_bid`、`bbdsl/core/contexts.py` 的版本（B1、B2、B4），以及開叫規則的座位、身價變數
（`seat`、`vul_us`、`vul_them`、`top4(花色)`，D2）。定義檔要把第三、四家與身價開叫寫進 `selection_rules`，
否則這些牌在嚴格模式列「不可評分」。

```bash
.venv/Scripts/python tools/compare_bbdsl.py <定義檔.yaml> -n 10000 --out compare.md
```

## 資料格式備忘

Hands 工作表的版面、花色字型代碼與編碼問題，見 `tcwsim/io/xls_hands.py` 開頭的說明。
Excel 的雙明手表是**部分表**：有填的數字都等於「DDS 墩數 − 6」，但有些可成的合約被省略成 `~`（或 `-`）。
