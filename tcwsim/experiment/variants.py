"""Build definition variants with a private generator (plan R1-4, CMN-02).

The generator is a script in a private folder (e.g. a ``build.py`` that writes one
bbDsl file). Variants differ only by environment switches, e.g. ``TCW_ACCEPT=tight``.
This module runs the script once per variant into an output folder, records the
hashes, and checks that the variant with no switches reproduces the registered
baseline byte for byte: if it does not, the generator has changed and every variant
built from it is suspect.

Safety: the output path is always passed in ``out_var`` (the generator's default may
point at the live definition), and switches inherited from the calling shell that
start with ``env_prefix`` are removed, so a stray ``TCW_ACCEPT`` cannot leak in.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

BASE = "base"


class VariantError(RuntimeError):
    pass


@dataclass
class Built:
    name: str
    env: dict[str, str]
    path: str
    sha256: str


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def parse_variant(text: str) -> tuple[str, dict[str, str]]:
    """'tight:TCW_ACCEPT=tight' or 'b:TCW_1M4M=B,TCW_ACCEPT=wide' -> (name, env)."""
    name, _, rest = text.partition(":")
    name = name.strip()
    if not name or name == BASE:
        raise VariantError(f"變體名稱不能是空的或 {BASE!r}：{text!r}")
    env: dict[str, str] = {}
    for item in filter(None, (x.strip() for x in rest.split(","))):
        k, eq, v = item.partition("=")
        if not eq or not k:
            raise VariantError(f"開關要寫成 名稱=值：{item!r}")
        env[k] = v
    if not env:
        raise VariantError(f"變體 {name} 沒有任何開關，會和基準版相同")
    return name, env


def source_hashes(src: Path) -> dict[str, str]:
    return {p.name: sha256(p)[:12] for p in sorted(Path(src).glob("*.py"))}


def build(src: Path, out: Path, variants: dict[str, dict[str, str]], *, base_hash: str,
          script: str = "build.py", out_var: str = "TCW_OUT", env_prefix: str = "TCW_",
          python: str = sys.executable, timeout: int = 600) -> list[Built]:
    """Build the baseline and each variant into ``out``; write ``variants.json``."""
    if len(base_hash) < 12:
        raise VariantError("登錄的基準雜湊至少要 12 碼")
    src, out = Path(src).resolve(), Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    clean = {k: v for k, v in os.environ.items() if not k.startswith(env_prefix)}
    built: list[Built] = []
    for name, env in [(BASE, {}), *variants.items()]:
        target = out / f"{name}.bbdsl.yaml"
        if target.exists():
            target.unlink()
        run_env = {**clean, **env, out_var: str(target), "PYTHONUTF8": "1"}
        r = subprocess.run([python, script], cwd=src, env=run_env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           check=False)
        if r.returncode != 0 or not target.exists():
            raise VariantError(f"產生 {name} 失敗（結束碼 {r.returncode}）：\n{r.stderr[-2000:]}")
        built.append(Built(name, env, str(target), sha256(target)))
    base = built[0]
    if not base.sha256.startswith(base_hash.lower()):
        raise VariantError(f"基準版雜湊 {base.sha256[:12]} 不等於登錄值 {base_hash[:12]}："
                           "產生器已經改過，變體不可信")
    same = [b.name for b in built[1:] if b.sha256 == base.sha256]
    if same:
        raise VariantError(f"這些變體和基準版逐位元相同，開關可能沒有作用：{', '.join(same)}")
    manifest = {"source": str(src), "script": script, "source_files": source_hashes(src),
                "base_hash": base_hash, "variants": [asdict(b) for b in built]}
    (out / "variants.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
    return built
