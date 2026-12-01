"""Read Showdown-format sets, as exported by PKHeX and the Showdown teambuilder."""

import re

from .errors import ConfigError
from .rules import PER_STAT_CAP, TOTAL_CAP

SHOWDOWN_STATS = {
    "HP": "hp",
    "Atk": "atk",
    "Def": "def",
    "SpA": "spa",
    "SpD": "spd",
    "Spe": "spe",
}


def parse_showdown_set(text, where="set") -> dict:
    """Parse one Showdown-format set:

        Nickname (Species) (F) @ Item
        Ability: Some Ability
        SPs: 2 HP / 32 Atk / 32 Spe      (or "EVs: ...")
        Jolly Nature
        - Move ...

    Returns {"name", "item", "ability", "nature", "sp"}; fields the set leaves
    out are None (sp: {}). Moves, level, IVs, Tera Type etc. are ignored.

    An "SPs:" line is SP. An "EVs:" line is SP if it fits Champions' caps
    (each <= 32, total <= 66) -- PKHeX exports Champions spreads that way --
    and otherwise mainline EVs, converted to the SP giving the same level-50
    stat: (EV + 4) // 8, so 4 -> 1 and 252 -> 32.
    """
    lines = [line.strip() for line in str(text).strip().splitlines() if line.strip()]
    if not lines:
        raise ConfigError(f"{where} is empty")
    head, _, item = lines[0].partition(" @ ")
    head = re.sub(r"\s*\((M|F)\)$", "", head.strip())
    nicknamed = re.search(r"\(([^()]+)\)$", head)
    parsed = {
        "name": (nicknamed.group(1) if nicknamed else head).strip(),
        "item": item.strip() or None,
        "ability": None,
        "nature": None,
        "sp": {},
    }
    for line in lines[1:]:
        if line.startswith("Ability:"):
            parsed["ability"] = line.split(":", 1)[1].strip()
        elif line.endswith(" Nature"):
            parsed["nature"] = line.removesuffix(" Nature").strip()
        elif line.startswith(("EVs:", "SPs:")):
            parsed["sp"] = _parse_spread(line, where)
    return parsed


def set_overrides(text, skip_stats=(), where="set") -> dict:
    """{field: value} for every field a pasted set specifies (name, item,
    ability, nature, sp), with `skip_stats` dropped from its SP."""
    parsed = parse_showdown_set(text, where)
    overrides = {"name": parsed["name"]}
    for field in ("item", "ability", "nature"):
        if parsed[field] is not None:
            overrides[field] = parsed[field]
    if parsed["sp"]:
        overrides["sp"] = {
            stat: v for stat, v in parsed["sp"].items() if stat not in skip_stats
        }
    return overrides


def _parse_spread(line, where) -> dict:
    label, _, spread = line.partition(":")
    values = {}
    for part in spread.split("/"):
        match = re.fullmatch(r"\s*(\d+)\s+(\w+)\s*", part)
        if not match or match.group(2) not in SHOWDOWN_STATS:
            raise ConfigError(
                f"{where}: can't read {part.strip()!r} in {line!r}",
                hint="stats look like '32 Atk', using HP / Atk / Def / SpA / SpD / Spe",
            )
        values[SHOWDOWN_STATS[match.group(2)]] = int(match.group(1))
    fits_sp = (
        all(v <= PER_STAT_CAP for v in values.values())
        and sum(values.values()) <= TOTAL_CAP
    )
    if label == "EVs" and not fits_sp:
        values = {stat: min((v + 4) // 8, PER_STAT_CAP) for stat, v in values.items()}
    return values
