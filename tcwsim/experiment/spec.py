"""Experiment specification files (PRD CMN-03, §8.3; plan R1-3).

An experiment is one YAML file. Unknown keys and wrong types are errors that name
the line, so a typo cannot silently fall back to a default (a misspelt option that
is ignored would run the baseline twice and still look complete).

R1 supports two kinds:
  variant    compare whole definitions (baseline vs candidates) on common opportunities
  situation  one hand class after a fixed prefix; force each candidate call

Paths inside a spec are relative to the private root (TCWSIM_PRIVATE, default ccwLog/).
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]


def private_root() -> Path:
    return Path(os.environ.get("TCWSIM_PRIVATE", ROOT / "ccwLog"))


class SpecError(ValueError):
    pass


# ----------------------------------------------------------------------- schema
# A field is (type, required, extra). type: str/int/float/bool/list/"map"/dict-of-fields.
# "map" = free mapping of names to values (checked by the consumer).
ANY = object()
STR, INT, FLOAT, BOOL, LIST, MAP = str, int, float, bool, list, "map"
NUM = (int, float)

ARMS = {"base": (STR, True, None), "candidates": (MAP, True, None)}
SCHEMA_COMMON: dict[str, Any] = {
    "name": (STR, True, None),
    "kind": (STR, True, ("variant", "situation")),
    "question": (STR, True, None),
    "hypothesis": (STR, False, None),
    "positive": (STR, False, ("candidate",)),
    "styles": (LIST, True, None),
    "layers": (LIST, True, None),
    "scoring": ({
        "type": (STR, True, ("imp",)),
        "view": (STR, False, ("NS",)),
        "vul": (LIST, False, None),
        "combine": (STR, False, ("mean",)),
    }, True, None),
    "standards": ({
        "primary": (STR, True, None),
        "min_effect_per24": (NUM, False, None),
        "min_effect_per_occurrence": (NUM, False, None),
        "ci_halfwidth_per24": (NUM, False, None),
        "ci_halfwidth_per_occurrence": (NUM, False, None),
        "pilot_boards": (INT, True, None),
        "main_boards": (INT, False, None),
        "holdout_boards": (INT, False, None),
        "decision_rule": (STR, True, ("v1", "v2")),
    }, True, None),
    "seeds": ({
        "freq": (INT, False, None), "pilot": (INT, True, None),
        "main": (INT, True, None), "holdout": (INT, True, None),
    }, True, None),
    "breakdown": (LIST, False, None),
    "pending": (LIST, False, None),       # open decisions, listed in report section 11
    "review": ({"boards": (INT, True, None), "rule": (STR, False, None)}, False, None),
    "engine": ({"mode": (STR, False, ("strict", "legacy")),
                "opponents": (STR, False, None)}, False, None),
}
SCHEMA_VARIANT = {
    "definitions": ({"base": (STR, True, None), "candidates": (MAP, True, None)}, True, None),
    "sensitivity": (MAP, False, None),
    "opportunity": ({
        "dealer": (STR, True, ("N",)),
        "opening": (LIST, True, None),
        "east": (STR, True, ("style", "always_pass")),
        "south": (MAP, False, None),
    }, True, None),
    "reference": (MAP, False, None),
    "shortcut": (STR, False, ("none", "first_response")),
    "source": ({"pools": (LIST, True, None), "kind": (STR, True, ("historical", "common"))},
               False, None),
}
SCHEMA_SITUATION = {
    "definition": (STR, True, None),
    "major": (STR, True, ("H", "S")),
    "prefix": (LIST, True, None),
    "south": (MAP, True, None),
    "bins": (LIST, True, None),
    "explore_bins": (LIST, False, None),
    "quota_per_bin": (INT, False, None),
    "candidates": (LIST, True, None),
    "baseline": (STR, True, None),
    "per24": (STR, False, ("not_estimated", "estimated")),
    "source": ({"pools": (LIST, True, None), "kind": (STR, True, ("historical", "common"))},
               False, None),
}
CANDIDATE = {
    "call": (STR, True, None),
    "modified": (BOOL, False, None),
    "public_meaning": (STR, False, None),
    "continuation": (STR, False, None),
    "bins": (LIST, False, None),
}
# fields that may change between pilot and main run (plan R1-3, stage 2)
ADJUSTABLE_AFTER_PILOT = ("standards.main_boards", "standards.holdout_boards", "pending")
# fields fixed at registration, before the pilot (stage 1)
REGISTERED = ("name", "kind", "question", "positive", "standards.primary",
              "standards.min_effect_per24", "standards.min_effect_per_occurrence",
              "standards.decision_rule", "seeds.pilot")


def _line(node: Any, key: Any) -> str:
    try:
        return f"第 {node.lc.key(key)[0] + 1} 行"
    except Exception:  # noqa: BLE001
        return "（行號不明）"


def _check(node: Any, schema: dict, where: str, errors: list[str]) -> None:
    if not isinstance(node, dict):
        errors.append(f"{where or '最上層'} 應該是對照表")
        return
    for k in node:
        if k not in schema:
            known = "、".join(schema)
            errors.append(f"{_line(node, k)}：不認得的欄位 {where}{k}（可用：{known}）")
    for k, (typ, required, extra) in schema.items():
        if k not in node:
            if required:
                errors.append(f"缺少必要欄位 {where}{k}")
            continue
        v = node[k]
        if isinstance(typ, dict):
            _check(v, typ, f"{where}{k}.", errors)
            continue
        if typ is MAP:
            if not isinstance(v, dict):
                errors.append(f"{_line(node, k)}：{where}{k} 應該是對照表")
            continue
        ok = isinstance(v, typ) and not (typ in (int, NUM) and isinstance(v, bool))
        if not ok:
            errors.append(f"{_line(node, k)}：{where}{k} 的型別不對（{type(v).__name__}）")
        elif extra and v not in extra:
            errors.append(f"{_line(node, k)}：{where}{k} = {v!r} 不是可用的值（{'、'.join(map(str, extra))}）")


@dataclass
class Spec:
    path: Path
    text: str
    data: dict[str, Any]

    @property
    def name(self) -> str:
        return self.data["name"]

    @property
    def kind(self) -> str:
        return self.data["kind"]

    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def resolve(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else private_root() / p

    # ------------------------------------------------------------- fingerprints
    def section_hash(self, fields: tuple[str, ...] | None = None,
                     exclude: tuple[str, ...] = ()) -> str:
        """Hash of the listed dotted fields (all fields when None) minus ``exclude``."""
        plain = json.loads(json.dumps(self.data, default=str))
        for ex in exclude:
            *parents, last = ex.split(".")
            cur = plain
            for p in parents:
                cur = cur.get(p, {})
            if isinstance(cur, dict):
                cur.pop(last, None)
        if fields is not None:
            plain = {f: _dotted(plain, f) for f in fields}
        blob = json.dumps(plain, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _dotted(d: dict, f: str) -> Any:
    cur: Any = d
    for p in f.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def _to_plain(x: Any) -> Any:
    if isinstance(x, dict):
        return {str(k): _to_plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_to_plain(v) for v in x]
    return x


def load_spec(path: str | Path) -> Spec:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    yaml = YAML()  # round-trip: keeps line numbers for messages
    try:
        node = yaml.load(text)
    except Exception as e:
        raise SpecError(f"{path.name}：YAML 格式錯誤：{e}") from e
    errors: list[str] = []
    kind = node.get("kind") if isinstance(node, dict) else None
    extra = SCHEMA_VARIANT if kind == "variant" else SCHEMA_SITUATION if kind == "situation" else {}
    _check(node, {**SCHEMA_COMMON, **extra}, "", errors)
    if kind == "situation" and isinstance(node, dict) and isinstance(node.get("candidates"), list):
        for i, c in enumerate(node["candidates"]):
            _check(c, CANDIDATE, f"candidates[{i}].", errors)
    if isinstance(node, dict) and isinstance(node.get("standards"), dict):
        prim = node["standards"].get("primary")
        if prim is not None and isinstance(node.get("layers"), list) and prim not in node["layers"]:
            errors.append(f"standards.primary = {prim!r} 不在 layers 裡")
    if errors:
        raise SpecError(f"{path.name} 有 {len(errors)} 個問題：\n  " + "\n  ".join(errors))
    return Spec(path, text, _to_plain(node))
