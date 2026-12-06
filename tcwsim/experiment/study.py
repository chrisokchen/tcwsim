"""Run a variant study from its spec file (plan R1-12): ``tcwsim run-var SPEC --stage``.

Stages and the three-stage lock (R1-3):
  pilot    registers the spec (first run only), deals ``standards.pilot_boards``
           natural deals from ``seeds.pilot``
  main     refuses if anything but the sample sizes changed since registration;
           seals the spec and input hashes, then deals ``standards.main_boards``
  holdout  refuses unless sealed and unchanged; deals ``standards.holdout_boards``

``*_boards`` count natural deals (N); opportunities are found among them. Each stage
writes, under ``<runs>/<name>/<stage>/``: the pool, results, the minimal and full
reports, the review sheet, notes.md (once) and a reproduction pack.

Supported in R1 (anything else is refused by name, not ignored): dealer N, openings
1H/1S, East by opponent style, South ``support_min``, all four vulnerabilities,
``breakdown`` by M / resp / vul, ``pending`` (open decisions for the report), rules
v1 / v2. Not yet: ``sensitivity``, ``reference``, ``source``, ``review``, the
``*_per_occurrence`` standards.
The holdout report takes the main sample's conclusion and checks it style by style.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path

from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import manifest as M
from tcwsim.experiment import run_var as RV
from tcwsim.experiment.pool import Condition, DDCache, Pool
from tcwsim.experiment.spec import SpecError, load_spec, private_root
from tcwsim.opponents import after_1M
from tcwsim.report import var_report as VR
from tcwsim.stats import decide as D

STAGES = {"pilot": ("standards.pilot_boards", "seeds.pilot"),
          "main": ("standards.main_boards", "seeds.main"),
          "holdout": ("standards.holdout_boards", "seeds.holdout")}


class StudyError(RuntimeError):
    pass


def _supported(spec) -> None:
    bad = []
    if spec.get("opportunity.dealer") != "N":
        bad.append("opportunity.dealer 只支援 N")
    if sorted(spec.get("opportunity.opening") or []) != ["1H", "1S"]:
        bad.append("opportunity.opening 只支援 [1H, 1S]")
    if spec.get("opportunity.east") != "style":
        bad.append("opportunity.east 只支援 style")
    south = spec.get("opportunity.south") or {}
    if set(south) - {"support_min"}:
        bad.append(f"opportunity.south 只支援 support_min（收到 {sorted(south)}）")
    if set(spec.get("styles")) - set(after_1M.STYLES):
        bad.append(f"styles 只支援 {list(after_1M.STYLES)}")
    if set(spec.get("layers")) - set(RV.LAYER):
        bad.append(f"layers 只支援 {list(RV.LAYER)}")
    for k in ("sensitivity", "reference", "source", "review",
              "standards.min_effect_per_occurrence", "standards.ci_halfwidth_per_occurrence"):
        if spec.get(k) is not None:
            bad.append(f"{k} 在 R1 的 run-var 還沒有實作（請先拿掉，不會默默略過）")
    vul = spec.get("scoring.vul")
    if vul is not None and sorted(vul) != sorted(["none", "NS", "EW", "both"]):
        bad.append("scoring.vul 只支援四種身價全算")
    extra = set(spec.get("breakdown") or []) - set(VR.BREAKDOWN_KEYS)
    if extra:
        bad.append(f"breakdown 不支援 {sorted(extra)}（可用：{list(VR.BREAKDOWN_KEYS)}）")
    want = spec.get("engine.opponents")
    if want and want != after_1M.VERSION:
        bad.append(f"engine.opponents 是 {want}，程式裡的對手規則是 {after_1M.VERSION}")
    if bad:
        raise StudyError("設定檔有 R1 不支援的內容：\n- " + "\n- ".join(bad))


def run_stage(spec_path, stage: str, runs: Path | None = None, *, batch: int = 100_000,
              dd_cache: Path | None = None, progress=print) -> Path:
    t0 = time.time()
    spec = load_spec(spec_path)
    if spec.kind != "variant":
        raise StudyError("run-var 只跑 kind: variant")
    _supported(spec)
    boards_key, seed_key = STAGES[stage]
    n, seed = spec.get(boards_key), spec.get(seed_key)
    if not n:
        raise SpecError(f"這個階段要先在設定檔寫 {boards_key}")
    root = Path(runs) if runs else private_root() / "runs"
    run_dir = root / spec.name
    paths = {"base": spec.resolve(spec.get("definitions.base"))}
    paths |= {c: spec.resolve(p) for c, p in spec.get("definitions.candidates").items()}
    hashes = {k: M.sha256_file(p) for k, p in paths.items()}

    lock = M.Lock(run_dir)
    if stage == "pilot":
        lock.register(spec)
    st = lock.check(spec, hashes)
    if stage == "main":
        if st.stage == "none":
            raise StudyError("還沒試跑（沒有登錄）")
        if st.changed:
            raise StudyError(f"登錄後改了不該改的內容：{', '.join(st.changed)}")
        lock.seal(spec, hashes)
    if stage == "holdout" and (st.stage != "sealed" or st.changed):
        raise StudyError("保留批次要在封存後、設定沒有改動時才能跑"
                         + (f"（改了：{', '.join(st.changed)}）" if st.changed else ""))
    timing = {"開始": 0.0}
    folder = run_dir / stage
    res, cands = compute(spec, paths, hashes, n, seed, folder, stage, batch=batch,
                         dd_cache=dd_cache or private_root() / "cache" / "dd",
                         progress=progress, timing=timing, t0=t0)
    layers, styles = list(spec.get("layers")), list(spec.get("styles"))
    names = list(cands)
    RV.save(res, folder, names, layers, styles, f"{spec.name}（{stage}）")

    std = VR.Standards(primary=spec.get("standards.primary"),
                       delta=spec.get("standards.min_effect_per24", 0.0),
                       target_half=spec.get("standards.ci_halfwidth_per24"),
                       rule=spec.get("standards.decision_rule", D.RULE_VERSION))
    main = None
    limits = ["對手規則 after_1M-v0.1 尚未經搭檔審閱",
              "東家第一輪固定 Pass（只用東家 Pass 的機會）"]
    if stage == "holdout":
        if (run_dir / "main" / "cells.json").exists():
            main, _ = RV.load(run_dir / "main")
        else:
            limits.append("找不到主跑結果，保留批次只能單獨判讀，沒有和主跑對照")
    head = VR.Header(title=f"{spec.name}（{stage}）", question=spec.get("question"),
                     hypothesis=spec.get("hypothesis") or "",
                     definitions=hashes, opponents=after_1M.VERSION,
                     seeds={stage: seed}, command=f"tcwsim run-var {spec_path} --stage {stage}",
                     status="內部試算")
    text, pbn = VR.render(res, names, layers, head, std, folder=str(folder),
                          validation=[f"鎖定狀態：{lock.check(spec, hashes).stage}"],
                          limits=limits, decisions=list(spec.get("pending") or []),
                          breakdown_keys=tuple(spec.get("breakdown") or ("M", "resp")),
                          main=main)
    review, ids = VR.review_sheet(res, names[0], std.primary, styles[0])
    VR.write(folder, text, pbn, review, ids, f"{spec.name}/{stage}", after_1M.VERSION)
    results = [folder / f for f in ("tables.jsonl.gz", "pairs.jsonl.gz", "cells.json",
                                    "report.md", "report-full.md")]
    M.pack(spec, paths, results, folder / "pack.zip")
    timing["報告與重現包"] = time.time() - t0
    (folder / "timing.txt").write_text(
        "\n".join(f"{k}\t{v:.1f}" for k, v in timing.items()) + "\n", encoding="utf-8")
    progress(f"完成：{folder}（共 {timing['報告與重現包']:.0f} 秒）")
    return folder


def compute(spec, paths: dict[str, Path], hashes: dict[str, str], n: int, seed: int,
            folder: Path, stage: str, *, batch: int, dd_cache: Path, progress=print,
            timing: dict | None = None, t0: float | None = None):
    """Pool, double-dummy tables, bidding and scoring of one stage. No lock, no report."""
    timing = {} if timing is None else timing
    t0 = time.time() if t0 is None else t0
    base = DefinitionBidder.load(paths["base"], cache=False)
    cands = {c: DefinitionBidder.load(paths[c], cache=False) for c in paths if c != "base"}
    support = (spec.get("opportunity.south") or {}).get("support_min", 4)
    cond = Condition(deals=n, seed=seed, batch=min(batch, n), support=support,
                     styles=list(spec.get("styles")), base=hashes["base"],
                     candidates={c: hashes[c] for c in cands}, opponents=after_1M.VERSION)
    pool = Pool(folder / "pool", cond)
    pool.build(base, cands)
    rows = pool.rows()
    timing["牌池"] = time.time() - t0
    progress(f"{stage}：{n:,} 副中有 {len(rows):,} 個機會（{timing['牌池']:.0f} 秒）")

    cache = DDCache.open(dd_cache)
    dd = cache.ensure(r.pbn for r in rows)
    timing["雙明手"] = time.time() - t0
    progress(f"雙明手：新解 {cache.solved:,} 副（{timing['雙明手']:.0f} 秒）")

    base_c = DefinitionBidder.load(paths["base"])
    cands_c = {c: DefinitionBidder.load(paths[c]) for c in cands}
    boards = [RV.Board.from_row(asdict(r), dd[r.pbn]) for r in rows]
    res = RV.run(boards, base_c, cands_c, layers=list(spec.get("layers")),
                 styles=list(spec.get("styles")), mode=spec.get("engine.mode", "strict"),
                 shortcut=spec.get("shortcut", "none"), experiment=spec.name, batch=stage,
                 n_natural=n)
    timing["叫牌與計分"] = time.time() - t0
    return res, list(cands)


def replay(pack_path, dest, stage: str, *, batch: int = 100_000, progress=print) -> list[str]:
    """Isolated replay (plan R1-14): only the pack, a new folder and a new
    double-dummy cache. Recomputes the stage and compares it with the packed results.
    Returns the differences (empty when everything matches)."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise StudyError(f"重播要用新的空資料夾：{dest} 已有內容")
    m, root = M.unpack(pack_path, dest)
    spec = load_spec(root / "spec.yaml")
    _supported(spec)
    want = M.Manifest(**json.loads((root / "manifest.json").read_text(encoding="utf-8")))
    if want.environment.get("endplay") != M.environment().get("endplay"):
        progress("注意：endplay 版本和重現包不同，雙明手可能不同")
    paths = {k: root / v["file"] for k, v in m.inputs.items()}
    hashes = {k: v["sha256"] for k, v in m.inputs.items()}
    boards_key, seed_key = STAGES[stage]
    n, seed = spec.get(boards_key), spec.get(seed_key)
    res, names = compute(spec, paths, hashes, n, seed, root / "replay", stage, batch=batch,
                         dd_cache=root / "dd", progress=progress)
    old, _ = RV.load(root / "results")
    layers, styles = list(spec.get("layers")), list(spec.get("styles"))
    diffs = []
    a = RV.main_table(res, names, layers, styles)
    b = RV.main_table(old, names, layers, styles)
    if a != b:
        diffs.append("主表不同")
    def key(t):
        return (t.arm, t.layer, t.style, t.board_id, t.vul)

    new_t = {key(t): asdict(t) for t in res.tables}      # every field, trace included
    old_t = {key(t): asdict(t) for t in old.tables}
    if new_t.keys() != old_t.keys():
        diffs.append(f"桌的集合不同：多 {len(new_t.keys() - old_t.keys())}、"
                     f"少 {len(old_t.keys() - new_t.keys())}")
    bad = [k for k in new_t.keys() & old_t.keys() if new_t[k] != old_t[k]]
    if bad:
        diffs.append(f"{len(bad)} 桌內容不同，例如 {min(bad)}")
    np_ = {(p.cand, p.layer, p.style, p.board_id): asdict(p) for p in res.pairs}
    op_ = {(p.cand, p.layer, p.style, p.board_id): asdict(p) for p in old.pairs}
    if np_ != op_:
        diffs.append("配對（逐身價 IMP、兩桌出處）不同")
    progress(f"重播：{len(new_t):,} 桌、{len(np_):,} 組配對；"
             + ("全部相同" if not diffs else "；".join(diffs)))
    return diffs
