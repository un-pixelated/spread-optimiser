"""The persistent Node process (bridge.js) that runs @smogon/calc.

It starts on the first calc and is reused for every calc after that, which
is what makes brute-force sweeps fast.
"""

import json
import subprocess

from . import ROOT
from .errors import BridgeError, CalcError, did_you_mean

_node = None
_names = {}  # (gen, table) -> every name in it, fetched on the first unknown name
_gen = 0  # 0: Pokémon Champions; 9: Scarlet/Violet (see use_mechanics)


def calc_damage(attacker, defender, move, field, desc=False, no_item=False) -> dict:
    """One damage calc: rolls, max damage, the defender's facts; with `desc`
    the calc's description (slow for multi-hit moves), with `no_item` the
    rolls once the defender's item is gone."""
    request = {"attacker": attacker, "defender": defender, "move": move}
    options = {"field": field, "desc": desc, "noItem": no_item}
    return _request({**request, **options})


def calc_speed(pokemon, field) -> int:
    """`pokemon`'s final Speed on `field` (item, ability and weather applied)."""
    return _request({"kind": "speed", "pokemon": pokemon, "field": field})["speed"]


def use_mechanics(names) -> list[str]:
    """Pick the mechanics for this run from every name it uses ({table:
    [name, ...]}, tables species / items / abilities / moves): Champions,
    unless some name exists only in Scarlet/Violet, which @smogon/calc's
    Champions mode would ignore. Returns those names (empty for Champions)."""
    global _gen
    _gen = 0
    missing = _request({"kind": "champions", "names": names})["missing"]
    missing = list(dict.fromkeys(missing))  # a name used twice is named once
    if missing:
        _gen = 9
    return missing


def _request(request) -> dict:
    global _node
    if _node is None:
        _node = _start()
    try:
        _node.stdin.write(json.dumps({**request, "gen": _gen}) + "\n")
        _node.stdin.flush()
        line = _node.stdout.readline()
    except BrokenPipeError:
        line = ""
    if not line:
        _node = None
        raise BridgeError(
            "the damage calculator (bridge.js) stopped unexpectedly",
            hint="Node's own error message is printed above",
        )
    result = json.loads(line)
    if "error" in result:
        raise CalcError(result["error"] + _suggestion(result.get("unknown")))
    return result


def _start():
    if not (ROOT / "node_modules" / "@smogon" / "calc").is_dir():
        raise BridgeError(
            "the damage calculator isn't installed",
            hint="run `npm install` in the repo folder",
        )
    try:
        return subprocess.Popen(
            ["node", str(ROOT / "bridge.js")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError:
        raise BridgeError(
            "Node.js isn't installed (there's no `node` on your PATH)",
            hint="install it from https://nodejs.org, then run `npm install`",
        ) from None


def _suggestion(unknown) -> str:
    if not unknown:
        return ""
    key = (_gen, unknown["table"])
    if key not in _names:
        _names[key] = _request({"kind": "names", "table": key[1]})["names"]
    return did_you_mean(unknown["name"], _names[key])
