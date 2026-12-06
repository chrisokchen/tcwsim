"""Pre-registration lock and reproduction pack (PRD CMN-04, VAR-08; plan R1-3).

Three stages
  1 register  before the pilot: question, primary comparison, threshold, decision
              rule and pilot seed are fixed (``registration.json``)
  2 pilot     afterwards only the sample sizes in ADJUSTABLE_AFTER_PILOT may change
  3 seal      before the main run the whole analysis setting and the fingerprints of
              every input are sealed (``sealed.json``); the holdout is revealed only
              after the main result and the decision rule are sealed

A change to anything that can change the conclusion needs a new experiment name;
``check`` reports what changed so the report can say "標準被改過".

The pack holds copies of the inputs, not only their hashes, so a clean directory can
rebuild the result without reaching back into the private tree.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import time
import zipfile
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any

from tcwsim.experiment.spec import ADJUSTABLE_AFTER_PILOT, REGISTERED, Spec

ROOT = Path(__file__).resolve().parents[2]


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def environment() -> dict[str, Any]:
    env: dict[str, Any] = {"python": platform.python_version(), "platform": platform.platform()}
    for pkg in ("endplay", "numpy", "bbdsl", "ruamel.yaml"):
        try:
            env[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            env[pkg] = None
    env["tcwsim_git"] = _git(ROOT, "rev-parse", "HEAD")
    diff = _git(ROOT, "diff", "HEAD", "--", "tcwsim", "tools")
    env["tcwsim_dirty"] = hashlib.sha256(diff.encode()).hexdigest()[:16] if diff else ""
    try:
        import bbdsl
        env["bbdsl_git"] = _git(Path(bbdsl.__file__).resolve().parents[1], "rev-parse", "HEAD")
    except ImportError:
        env["bbdsl_git"] = None
    return env


def _git(cwd: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                              encoding="utf-8", check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


# --------------------------------------------------------------------------- lock
@dataclass
class LockState:
    stage: str                      # none | registered | sealed
    changed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.changed


class Lock:
    """Keeps registration.json and sealed.json in the run directory."""

    def __init__(self, run_dir: str | Path):
        self.dir = Path(run_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.reg = self.dir / "registration.json"
        self.seal_file = self.dir / "sealed.json"

    def register(self, spec: Spec) -> None:
        if self.reg.exists():
            return
        self._write(self.reg, {"time": _now(), "fields": {f: spec.get(f) for f in REGISTERED},
                               "hash": spec.section_hash(REGISTERED), "spec": spec.data})

    def seal(self, spec: Spec, inputs: dict[str, str]) -> None:
        if self.seal_file.exists():
            return
        self._write(self.seal_file, {"time": _now(), "spec_hash": spec.section_hash(),
                                     "spec": spec.data, "inputs": inputs})

    def check(self, spec: Spec, inputs: dict[str, str] | None = None) -> LockState:
        changed: list[str] = []
        stage = "none"
        if self.reg.exists():
            stage = "registered"
            reg = json.loads(self.reg.read_text(encoding="utf-8"))
            # after the pilot only the adjustable sample sizes may move
            changed += changes_after_pilot(reg["spec"], spec.data)
        if self.seal_file.exists():
            stage = "sealed"
            sealed = json.loads(self.seal_file.read_text(encoding="utf-8"))
            old = Spec(spec.path, "", sealed["spec"])
            for f in _diff_fields(old.data, spec.data):
                if f not in changed and f not in REPORT_ONLY:
                    changed.append(f)
            for name, h in (inputs or {}).items():
                if sealed["inputs"].get(name) not in (None, h):
                    changed.append(f"input:{name}")
        return LockState(stage, changed)

    @staticmethod
    def _write(path: Path, obj: Any) -> None:
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str),
                        encoding="utf-8", newline="\n")


# report text that may change even after sealing (it does not touch any number)
REPORT_ONLY = ("pending",)


def _diff_fields(a: Any, b: Any, prefix: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            out += _diff_fields(a.get(k), b.get(k), f"{prefix}{k}.")
        return out
    return [] if a == b else [prefix.rstrip(".")]


def changes_after_pilot(registered_spec: dict, current: dict) -> list[str]:
    """Fields changed since registration other than the adjustable sample sizes."""
    return [f for f in _diff_fields(registered_spec, current) if f not in ADJUSTABLE_AFTER_PILOT]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


# --------------------------------------------------------------------------- pack
@dataclass
class Manifest:
    experiment: str
    created: str
    spec_text: str
    inputs: dict[str, dict[str, str]]       # logical name -> {"file": pack path, "sha256": ...}
    environment: dict[str, Any]
    seeds: dict[str, Any]
    schema: int = 1


def build_manifest(spec: Spec, inputs: dict[str, str | Path]) -> Manifest:
    files = {name: {"file": f"inputs/{name}{_suffix(p)}", "sha256": sha256_file(p),
                    "source": str(p)} for name, p in inputs.items()}
    return Manifest(spec.name, _now(), spec.text, files, environment(),
                    dict(spec.get("seeds", {})))


def _suffix(p: str | Path) -> str:
    s = "".join(Path(p).suffixes[-2:])
    return s or ""


def pack(spec: Spec, inputs: dict[str, str | Path], results: list[str | Path],
         out: str | Path) -> Path:
    """Write a zip with manifest.json, the spec, copies of the inputs and results."""
    m = build_manifest(spec, inputs)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(m.__dict__, ensure_ascii=False, indent=1))
        z.writestr("spec.yaml", spec.text)
        for name, p in inputs.items():
            z.write(p, m.inputs[name]["file"])
        for r in results:
            z.write(r, f"results/{Path(r).name}")
    return out


def unpack(pack_path: str | Path, dest: str | Path) -> tuple[Manifest, Path]:
    """Extract a pack and verify every input against its recorded hash."""
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    with zipfile.ZipFile(pack_path) as z:
        z.extractall(dest)
    raw = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    m = Manifest(**raw)
    for name, info in m.inputs.items():
        got = sha256_file(dest / info["file"])
        if got != info["sha256"]:
            raise ValueError(f"input {name} does not match its hash")
    return m, dest
