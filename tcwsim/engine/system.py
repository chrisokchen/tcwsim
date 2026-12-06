"""North-South bidding from a bbDsl definition (plan R1-5).

One reading of "does this hand fit this call": bbDsl's own matcher. The bidder also
returns the chosen node's facts (status, forcing, conditions bbDsl skips), so the
engine can trace the call and tell when the choice cannot be trusted.

Unsupported conditions (R1, bbDsl b14d413): bbDsl ignores some hand fields
(``tcwsim.audit.core.UNCHECKED``, e.g. suit quality), i.e. treats them as met. A
node carrying one of them therefore wins whenever its checked part matches, and the
choice is undeterminable exactly when the *chosen* node has such a field. A lower
node with an unchecked field never changes the call. After bbDsl reports these
itself (plan R2, B4) this check moves there.
"""

from __future__ import annotations

from typing import Any

from tcwsim.audit import core
from tcwsim.engine.hand import Hand

se = core.se


class DefinitionBidder:
    def __init__(self, doc: Any, hcp_override: dict[str, int] | None = None,
                 cache: bool = True):
        self.doc = doc
        self.use_cache = cache      # off for frequency counts over millions of deals
        self.pats = doc.definitions.patterns if doc.definitions else None
        # hand (PBN) -> points used by the conditions, e.g. useful points for one seat
        self.hcp_override = hcp_override or {}
        self._cache: dict[tuple, tuple[str, core.NodeInfo | None]] = {}

    @classmethod
    def load(cls, path, cache: bool = True) -> DefinitionBidder:
        return cls(core.load(path), cache=cache)

    def tree(self, me: Hand, path: list[str]) -> tuple[str, core.NodeInfo | None]:
        """What the definition bids with no interference: (bbDsl bid, node facts)."""
        hcp = self.hcp_override.get(me.pbn())
        key = (me.pbn(), hcp, tuple(path))
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        node = se._navigate_tree(self.doc, path) if path else None
        cands = se._get_candidates(node, self.doc)
        rules = self.doc.selection_rules if node is None else None
        hand = me.bb(hcp)
        bid, _ = se._select_bid(hand, cands, rules, shape_patterns=self.pats)
        n = se._find_node_by_bid(cands, bid)
        info = core.node_info(n, tuple(path) + (bid,)) if n is not None else None
        if self.use_cache:
            self._cache[key] = (bid, info)
        return bid, info

    def intent(self, me: Hand, path: list[str]) -> str:
        return self.tree(me, path)[0]

    def choose(self, me: Hand, path: list[str], ctx: Any) -> tuple[Any, core.NodeInfo | None]:
        """bbDsl's choice for a side that has bid ``path`` so far (R2): overrides in
        force for ``ctx`` (a ``bbdsl.core.contexts.BiddingContext``) are applied,
        and the selection says what bbDsl could not run (B1, B4).

        Returns (Selection or None, facts of the chosen node). None means the
        path has left the tree (an earlier call came from the fallback): there is
        nothing to choose from, and ``_get_candidates`` would wrongly offer the
        openings again."""
        hcp = self.hcp_override.get(me.pbn())
        key = ("ctx", me.pbn(), hcp, tuple(path), ctx)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        node = se.navigate(self.doc, path, ctx) if path else None
        if path and node is None:
            out: tuple[Any, core.NodeInfo | None] = (None, None)
        else:
            cands = se._get_candidates(node, self.doc)
            rules = self.doc.selection_rules if node is None else None
            sel = se.choose_bid(me.bb(hcp), cands, rules, self.pats, parent=node,
                                context=ctx, named=self.doc.contexts)
            info = (core.node_info(sel.node, (*path, sel.bid))
                    if sel.node is not None else None)
            out = (sel, info)
        if self.use_cache:
            self._cache[key] = out
        return out
