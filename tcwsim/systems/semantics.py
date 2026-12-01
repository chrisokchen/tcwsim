"""Semantics of every entry call: what it shows and how the advancer continues.

kind:
  pen        penalty double
  nat        natural suit ``known[0]`` (5+)
  two        both suits in ``known`` (4+ each, 5-4 or better)
  anchor     ``known[0]`` plus one unknown suit among ``options``; advancer relays with
             ``relay`` ("step" = next denomination, "2N" = 2NT asks, "ladder" = TCW P/C)
  unknown    one unknown long suit among ``options``; advancer relays with ``relay``
  minors     both minors 5-5
  transfer   Ripcord transfer: shows ``known[0]`` (5+)
  rip2c      Ripcord 2♣: diamonds or both majors
  suction    Suction: one-suiter ``known[0]`` or the two-suiter ``options``
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Sem:
    kind: str
    known: tuple[str, ...] = ()
    options: tuple[str, ...] = ()
    relay: str | None = None
    min_len: int = 4  # promised length of each known suit


PEN = Sem("pen")
MIN55 = Sem("minors", ("D", "C"), min_len=5)


def nat(s: str) -> Sem:
    return Sem("nat", (s,), min_len=5)


def two(a: str, b: str) -> Sem:
    return Sem("two", (a, b))


SEMANTICS: dict[str, dict[str, Sem]] = {
    "NAT": {"X": PEN, "2N": MIN55, "2S": nat("S"), "2H": nat("H"), "2D": nat("D"),
            "2C": nat("C")},
    "AST": {"X": PEN, "2N": MIN55, "2C": Sem("anchor", ("H",), ("D", "C"), "step"),
            "2D": Sem("anchor", ("S",), ("H", "D", "C"), "step"), "2H": nat("H"),
            "2S": nat("S"), "3C": Sem("nat", ("C",), min_len=6),
            "3D": Sem("nat", ("D",), min_len=6)},
    "BRZ": {"2N": MIN55, "2H": two("S", "H"), "2C": two("C", "H"), "2D": two("D", "H"),
            "2S": Sem("anchor", ("S",), ("D", "C"), "2N"),
            "X": Sem("unknown", (), ("S", "H", "D", "C"), "2C")},
    "CAP": {"X": PEN, "2N": MIN55, "2D": two("S", "H"),
            "2H": Sem("anchor", ("H",), ("D", "C"), "2N"),
            "2S": Sem("anchor", ("S",), ("D", "C"), "2N"),
            "3C": Sem("nat", ("C",), min_len=6),
            "2C": Sem("unknown", (), ("D", "H", "S"), "2D")},
    "DONT": {"2N": MIN55, "2H": two("S", "H"),
             "2S": Sem("anchor", ("S",), ("D", "C"), "2N"),
             "2D": Sem("anchor", ("D",), ("H", "S"), "step"),
             "2C": Sem("anchor", ("C",), ("D", "H", "S"), "step"),
             "X": Sem("unknown", (), ("S", "H", "D", "C"), "2C")},
    "LDY": {"X": PEN, "2N": MIN55, "2C": two("S", "H"), "3C": Sem("nat", ("C",), min_len=6),
            "2S": nat("S"), "2H": nat("H"), "2D": nat("D")},
    "MLD": {"X": PEN, "2N": MIN55, "2C": two("S", "H"),
            "2D": Sem("unknown", (), ("H", "S"), "2H", min_len=6),
            "2S": nat("S"), "2H": nat("H"), "3C": Sem("nat", ("C",), min_len=6),
            "3D": Sem("nat", ("D",), min_len=6)},
    "RIP": {"2N": MIN55, "2S": Sem("anchor", ("S",), ("D", "C"), "2N"),
            "3C": two("C", "H"), "3D": two("D", "H"), "2C": Sem("rip2c"),
            "2H": Sem("transfer", ("S",), min_len=5), "2D": Sem("transfer", ("H",), min_len=5),
            "X": Sem("transfer", ("C",), min_len=5)},
    "SUC": {"X": PEN, "2C": Sem("suction", ("D",), ("H", "S")),
            "2D": Sem("suction", ("H",), ("S", "C")),
            "2H": Sem("suction", ("S",), ("C", "D")),
            "2S": Sem("suction", ("C",), ("D", "H")),
            "2N": Sem("suction2", (), ("C", "H", "D", "S"))},
}
_TCW = {"2N": MIN55, "X": Sem("anchor", ("S",), ("H", "D", "C"), "ladder"),
        "3H": Sem("nat", ("H",), min_len=7), "3S": Sem("nat", ("S",), min_len=7),
        "2D": two("D", "H"), "2C": two("C", "H"), "2H": Sem("nat", ("H",), min_len=6),
        "2S": Sem("nat", ("S",), min_len=6), "3D": Sem("nat", ("D",), min_len=6),
        "3C": Sem("nat", ("C",), min_len=6)}
SEMANTICS["TCW-A"] = _TCW
SEMANTICS["TCW-B"] = _TCW
# experimental variants (v1.1 §21 #36 and #31)
SEMANTICS["TCW-C"] = {**_TCW, "3D": Sem("nat", ("D",), min_len=7),
                      "3C": Sem("nat", ("C",), min_len=7)}
SEMANTICS["TCW-S1"] = {**_TCW, "X": PEN, "2S": Sem("anchor", ("S",), ("H", "D", "C"), "2N")}
SEMANTICS["TCW-CS1"] = {**SEMANTICS["TCW-S1"], "3D": Sem("nat", ("D",), min_len=7),
                        "3C": Sem("nat", ("C",), min_len=7)}


def semantics(code: str, call: str) -> Sem:
    return SEMANTICS[code][call]
