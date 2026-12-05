"""Turn one engine table into a ``TableRun`` record with its NS score (plan R1-5/R1-8)."""

from __future__ import annotations

from tcwsim.engine.situation import BoardRun
from tcwsim.experiment.scoring import MissingDD, score_contract, tricks_for
from tcwsim.report import records as R


def table_run(run: BoardRun, *, dd, vul: str, pbn: str, arm: str, layer: int | str,
              style: str, mode: str, experiment: str = "", batch: str = "",
              board_id: str = "") -> R.TableRun:
    """Score a finished table. A missing double-dummy cell makes it unscorable
    (reason MISSING_DD) instead of being read as zero tricks."""
    t = R.TableRun(experiment=experiment, batch=batch, arm=arm, layer=str(layer), style=style,
                   vul=vul, fingerprint=R.fingerprint(pbn), board_id=board_id,
                   calls=list(run.calls), state=run.state, reason=run.reason, mode=mode,
                   trace=run.trace)
    if run.state == R.UNSCORABLE:
        return t
    c = run.contract
    if c is not None:
        t.contract = f"{c.level}{c.strain}{'X' * c.doubled}"
        t.declarer, t.doubled = c.declarer, c.doubled
    try:
        t.ns_score = score_contract(c, dd, vul)
        t.tricks = tricks_for(dd, c.declarer, c.strain) if c is not None else None
    except MissingDD:
        t.state, t.reason, t.ns_score = R.UNSCORABLE, R.MISSING_DD, None
    return t
