"""Deterministic helpers for the Day 3 master-data generators (suppliers, customers, contractors).

No call here depends on the clock, the environment or an unseeded random source: every random
choice comes from `random.Random` seeded with a fixed string, and the pools are plain tuples, so
two seed runs build identical rows in identical order.
"""

import random
import re
import unicodedata

MAX_CODE_STEM = 6
MAX_SUFFIX_DIGITS = 3


def rng_for(label: str) -> random.Random:
    """A random source seeded from a fixed label (str seeds are hashed with SHA-512: stable)."""
    # The seed text is frozen: changing it changes every generated name, code and figure.
    return random.Random(f"meridian-demo-day03-{label}")


def ascii_upper(text: str) -> str:
    """Upper-case A-Z0-9 only (accents folded, spaces and punctuation dropped)."""
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Z0-9]", "", folded.upper())


class CodeRegistry:
    """Hands out party code stems that are unique within one party type (and so group-wide)."""

    def __init__(self, kind: str, reserved: tuple[str, ...] = ()) -> None:
        self.kind = kind
        self.used: set[str] = set(reserved)

    def make(self, country: str, name_part: str) -> str:
        stem = ascii_upper(name_part)[:MAX_CODE_STEM]
        if len(stem) < 2:
            stem = (stem + "XX")[:2]
        candidate = f"{self.kind}-{country}-{stem}"
        number = 1
        while candidate in self.used:
            number += 1
            keep = 12 - len(str(number))
            candidate = f"{self.kind}-{country}-{stem[:keep]}{number}"
        self.used.add(candidate)
        return candidate


def pick_pairs(
    rng: random.Random,
    prefixes: tuple[str, ...],
    tails: tuple,
    count: int,
    reserved: set[tuple[str, str]],
) -> list[tuple[str, object]]:
    """`count` distinct (prefix, tail) pairs in a fixed pseudo-random order, skipping reserved.

    `tails` items may be a string or a tuple whose first element is the tail text.
    """
    pairs = [
        (prefix, tail)
        for prefix in prefixes
        for tail in tails
        if (prefix, tail if isinstance(tail, str) else tail[0]) not in reserved
    ]
    if count > len(pairs):
        raise ValueError(f"only {len(pairs)} distinct names available, {count} requested")
    rng.shuffle(pairs)
    return pairs[:count]
