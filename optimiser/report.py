"""Everything the tool prints, and the sweep log. The calculation modules
return results; this module is the only one that writes them out.

The console gets short labelled lines with aligned values, coloured by rich in
a terminal (plain when piped, or with NO_COLOR set). No box-drawing dividers.
The sweep log stays plain text.
"""

from rich.console import Console
from rich.text import Text

from . import ROOT
from .defend import MOST_HITS
from .rules import TOTAL_CAP
from .sets import SHOWDOWN_STATS

LOG_FILE = ROOT / "outputs" / "outputs.txt"
SHOWDOWN_NAMES = {stat: name for name, stat in SHOWDOWN_STATS.items()}

TITLE, LABEL = "bold underline", "dim white"
# whether the defender lives: always, sometimes, never (rich falls back to the
# nearest colour on terminals without true colour)
GOOD, SOME, BAD = "#5fd75f", "#ffd75f", "#ff5f5f"
LABEL_WIDTH = 10


def error(message, hint=None):
    """A problem the user can fix (or a bug), on stderr."""
    _print(stderr=True)
    _print(("error:", f"bold {BAD}"), " ", message, stderr=True)
    if hint:
        _print(("hint:", "bold"), "  ", hint, stderr=True)


def created(path):
    _print(
        "Created ",
        (str(path), "bold"),
        " from the template. Fill it in, then run this again.",
    )


def mechanics_note(sv_only):
    """Say that the run uses SV mechanics, and which names made it."""
    if sv_only:
        verb = "is" if len(sv_only) == 1 else "are"
        _print(
            ("Note", "bold"),
            "  ",
            f"{', '.join(sv_only)} {verb}n't in Pokémon Champions, "
            "so this run uses Scarlet/Violet mechanics.",
        )


# --- defend: optimise / survive / frontier -----------------------------------


def optimise(job, runs):
    """optimise: the optimal spread per nature, with TUNER's pick."""
    mechanics_note(job.sv_only)
    for run in runs:
        _defender(job, run.nature, run.note)
        _result("OPTIMAL", run.row, job)
        if job.tuner:
            _tuned(run.tuned, run.row, job)
        if run.primary:
            _sweep_log(run.rows, job)


def survive(job, runs):
    """survive: the fewest SP that survive, per nature."""
    mechanics_note(job.sv_only)
    for run in runs:
        _defender(job, run.nature, run.note)
        if run.survives:
            title = "MINIMUM SP TO SURVIVE" + _hits_phrase(job)
            if job.survive_rolls < 16:
                title += f" ≥ {job.survive_rolls}/16 ROLLS"
            _result(title, run.row, job)
        else:
            _result(
                "NOT SURVIVABLE",
                run.row,
                job,
                "the least damage found",
                f"{TITLE} {BAD}",
            )
        if run.primary:
            _sweep_log(run.rows, job)


def frontier(job, f):
    """Print the frontier's key rows and write all of it to the sweep log.

    The console shows every 8 SP, plus the totals where survival first
    becomes possible, first meets SURVIVE_ROLLS, and first becomes certain;
    then one line on what each SP past the survival point still buys.
    """
    mechanics_note(job.sv_only)
    _defender(job, f.nature, f.note)
    _write_log(_frontier_log_line(total, row, job) for total, row in f.points)

    milestones = [(f.possible, "can survive")]
    if job.survive_rolls < 16:
        milestones += [
            (f.meets, f"survives {job.survive_rolls}/16 rolls"),
            (f.certain, "always survives"),
        ]
    else:  # meeting 16/16 *is* always surviving
        milestones.append((f.meets, "always survives"))
    notes = {}
    for total, note in milestones:
        if total is not None:
            notes.setdefault(total, []).append(note)
    last = f.points[-1][0]
    shown = [
        (total, row)
        for total, row in f.points
        if total % 8 == 0 or total == last or total in notes
    ]

    over = f", survival over {job.hits} hits" if job.hits > 1 else ""
    _print()
    _print(("FRONTIER", TITLE), (f"  best spread at each SP total added{over}", LABEL))
    width = max(len(_spread(row, job)) for _, row in shown)
    _print((f"  {'SP':>4}  {'Spread':<{width}}  {'Dealt':>6}  {'Survives':>8}", LABEL))
    for total, row in shown:
        note = f"  ← {', '.join(notes[total])}" if total in notes else ""
        _print(
            f"  {f'+{total}':>4}  {_spread(row, job):<{width}}  ",
            f"{row['pct'] * 100:5.1f}%  ",
            (f"{_odds_pct(row):7.1f}%", _odds_style(row)),
            (note, "bold"),
        )

    _print()
    lives = GOOD if job.survive_rolls == 16 else SOME  # always, or SURVIVE_ROLLS
    if f.meets is None:
        _print((f"Nothing up to +{last} SP survives.", BAD))
    elif f.per_sp is not None:
        _print(
            ("Survives from ", lives),
            (f"+{f.meets} SP", f"bold {lives}"),
            f"; after that, each extra SP cuts damage by {f.per_sp * 100:.2f}%"
            " on average.",
        )
    else:
        _print((f"Survives only at +{last} SP.", lives))
    _footer("Full frontier", LOG_FILE.relative_to(ROOT))


def _defender(job, nature, note):
    _print()
    _print(
        (f"{'Defender':<{LABEL_WIDTH}}", LABEL),
        (job.defender["name"], "bold"),
        f", {nature} nature",
        (f"  ({note})" if note else "", LABEL),
    )


def _result(title, row, job, detail="", title_style=TITLE, cost=None):
    """One titled block: the spread, its damage and survival, and the calcs.
    `cost`: the extra damage vs optimal, for TUNED."""
    _title(title, detail, title_style)
    added = sum(row["deltas"].values())
    extra = f"+{added} SP"
    if any(job.existing.values()):
        start = {stat: row["spread"][stat] - d for stat, d in row["deltas"].items()}
        extra += f" on top of {_spread_of(start, job)}"
    pct = row["pct"] * 100
    left = 100 - pct - row["chip"] / row["HP"] * 100
    dealt = Text(f"{pct:.1f}% dealt, ")
    dealt.append(
        f"{left:.1f}% left" if left > 0 else "max roll KOs", "" if left > 0 else BAD
    )
    if cost is not None:
        dealt.append(f", +{cost * 100:.2f}% vs optimal")
    lines = [
        ("Spread", Text(_spread(row, job), "bold"), Text(extra, LABEL)),
        (_damage_label(job), Text(f"{row['damage']} / {row['HP']} HP"), dealt),
    ]
    if row["chip"]:
        lines.append(
            (
                "Prior",
                Text(f"{row['chip']} HP already lost"),
                Text(f"{row['HP'] - row['chip']} HP left before the hit"),
            )
        )
    if job.survive_rolls < 16 or job.hits > 1 or row["effects"]:
        how = [f"{job.hits} hits"] if job.hits > 1 else []
        if row["effects"]:
            how.append(f"with {', '.join(row['effects'])}")
        lines.append(
            (
                "Survives",
                Text(f"{_odds_pct(row):.1f}% of rolls", _odds_style(row)),
                Text(", ".join(how), LABEL),
            )
        )
    if row.get("lives", 0) > 1:
        lives = f"{row['lives']}{'+' if row['lives'] == MOST_HITS else ''}"
        how = [f"≥ {job.survive_rolls}/16 rolls"] if job.survive_rolls < 16 else []
        if row["lives_effects"]:
            how.append(f"with {', '.join(row['lives_effects'])}")
        lines.append(
            ("Lives", Text(f"{lives} {_hits_unit(job)}"), Text(", ".join(how), LABEL))
        )
    width = max(len(value) for _, value, _ in lines)
    for label, value, extra in lines:
        gap = " " * (width - len(value) + 2) if extra else ""
        _print(_label(label), value, gap, extra)
    # the calculator's own description, exactly as it prints it, broken into
    # two lines after "vs. ": the attacker, then the defender and the result;
    # coloured by its KO verdict
    for i, attack in enumerate(row["attacks"]):
        style = _ko_style(attack["desc"])
        attacker, vs, rest = attack["desc"].partition("vs. ")
        _print(_label("Calc" if i == 0 else ""), (attacker + vs.rstrip(), style))
        if rest:
            _print(_label(""), (rest, style))


def _tuned(row, optimal, job):
    priority, tolerance = job.tuner["priority"].upper(), job.tuner.get("tolerance")
    if tolerance is None:
        among = "survivors"
        if job.survive_rolls < 16:
            among += f" of ≥ {job.survive_rolls}/16 rolls"
        detail = f"priority {priority}, most SP among {among}"
    else:
        detail = f"priority {priority}, within +{tolerance}% of optimal"

    if row is not None and row is not optimal:
        _result("TUNED", row, job, detail, cost=row["pct"] - optimal["pct"])
        return
    _title("TUNED", detail)
    if row is optimal:
        _print(("  Same as optimal.", LABEL))
    elif tolerance is None:
        _print(("  No surviving spread in this budget.", BAD))
    else:
        _print(("  No spread within tolerance.", LABEL))


def _sweep_log(rows, job):
    """Write every row searched to the sweep log and say where it is."""
    _write_log(_log_line(row, job) for row in rows)
    _footer("Sweep log", LOG_FILE.relative_to(ROOT))


def _odds_pct(row) -> float:
    surviving, total = row["odds"]
    return surviving / total * 100


def _ko_style(desc) -> str:
    """By the calc's KO verdict (after " -- "): red for a guaranteed OHKO,
    yellow for a chance to OHKO, green for anything else (2HKO or slower, or
    no damage)."""
    verdict = desc.rpartition(" -- ")[2] if " -- " in desc else ""
    if "OHKO" not in verdict:
        return GOOD
    return BAD if verdict.startswith("guaranteed") else SOME


def _odds_style(row) -> str:
    """Green if it always lives, yellow if it has a chance, red if never."""
    surviving, total = row["odds"]
    if surviving == total:
        return GOOD
    return SOME if surviving else BAD


def _spread(row, job) -> str:
    """'4 HP / 28 Def'."""
    return _spread_of(row["spread"], job)


def _spread_of(sp, job) -> str:
    return " / ".join(f"{sp[s]} {SHOWDOWN_NAMES[s]}" for s in ["hp", *job.stats])


def _damage_label(job) -> str:
    if len(job.attackers) == 1:
        return "Damage"
    return "Worst" if job.combine == "each" else "Combined"


def _hits_unit(job) -> str:
    """What Lives counts: 'hits', 'turns' or 'hits of each attack'."""
    if len(job.attackers) == 1:
        return "hits"
    return "hits of each attack" if job.combine == "each" else "turns"


def _hits_phrase(job) -> str:
    """'', ' 2 HITS', ' 2 TURNS', ' EACH HIT' or ' 2 HITS OF EACH ATTACK'."""
    several = len(job.attackers) > 1
    if several and job.combine == "each":
        return f" {job.hits} HITS OF EACH ATTACK" if job.hits > 1 else " EACH HIT"
    if job.hits > 1:
        return f" {job.hits} {'TURNS' if several else 'HITS'}"
    return ""


# --- build -------------------------------------------------------------------


def build(b):
    """build: the answer as a ready-to-paste set, the nature and SP summary,
    then every goal re-checked against the whole spread."""
    mechanics_note(b.sv_only)
    if b.nature is None:
        _infeasible(b)
        return
    used = sum(b.sp.values())
    item = f" @ {b.base['item']}" if b.base["item"] else ""
    _title("BEST SPREAD")
    _print()
    _print((f"{b.base['name']}{item}", "bold"))
    if b.base["ability"]:
        _print(f"Ability: {b.base['ability']}")
    _print((sp_line(b.sp), "bold"))
    _print(f"{b.nature} Nature")
    _print()
    if b.base["nature"]:
        why = "fixed by POKEMON"
    elif len(b.winners) == len(b.natures):
        why = "any nature works"
    elif len(b.winners) > 1:
        why = f"also works: {', '.join(b.winners[1:])}"
    else:
        why = ""
    _print(_label("Nature"), b.nature, (f"  ({why})" if why else "", LABEL))
    _print(
        _label("SP used"),
        f"{used} of {TOTAL_CAP}",
        (f"  ({TOTAL_CAP - used} left to spend)", LABEL),
    )

    _title("GOALS")
    width = max(len(g["label"]) for g in b.goals)
    for g, ok, facts in b.checks:
        _print(
            "  ",
            ("✓" if ok else "✗", f"bold {GOOD if ok else BAD}"),
            "  ",
            (f"{g['label']:<{width}}", "" if ok else BAD),
            "  ",
            _goal_detail(g, facts),
        )
    if not all(ok for _, ok, _ in b.checks):
        _print()
        _print(
            (
                "A goal fails with the whole spread even though it passed on its"
                " own -- usually an ability that depends on the full spread (e.g."
                " Protosynthesis boosting the highest stat). Adjust that stat by"
                " hand.",
                "bold",
            )
        )


def _goal_detail(g, facts) -> str:
    if g["kind"] == "outspeed":
        return f"{facts['speed']} vs {facts['target']} Speed"
    hits = g["hits"]
    times, each = (f" x{hits}", " each") if hits > 1 else ("", "")
    up_to = f"up to {facts['max_pct'] * 100:.1f}%{each}"
    chance = facts["chance"] * 100
    if g["kind"] == "ko":
        what = "OHKO" if hits == 1 else f"{hits}HKO"
        return f"{g['move']['name']}{times}: {up_to}, {what} on {chance:.1f}% of rolls"
    return f"{g['move']['name']}{times}: {up_to}, survives {chance:.1f}% of rolls"


def _infeasible(b):
    _title("NO SPREAD MEETS EVERY GOAL", style=f"{TITLE} {BAD}")
    if b.over_cap:
        nature, sp = b.over_cap
        need = sum(sp.values())
        _print(
            _label("Cheapest"),
            f"{need} SP with {nature}",
            (f"  ({need - TOTAL_CAP} over the {TOTAL_CAP} cap)", BAD),
        )
        _print(_label(""), sp_line(sp))
        return
    for label in b.impossible:
        _print(
            "  ",
            ("✗", f"bold {BAD}"),
            "  ",
            label,
            ("  impossible even at max SP", LABEL),
        )
    if not b.impossible:
        _print("  Each goal is possible alone, but not all together within the caps.")


def sp_line(sp) -> str:
    parts = [
        f"{sp[s]} {SHOWDOWN_NAMES[s]}" for s in SHOWDOWN_STATS.values() if sp.get(s)
    ]
    return "SPs: " + (" / ".join(parts) if parts else "none")


# --- shared ------------------------------------------------------------------


def _title(title, detail="", style=TITLE):
    _print()
    _print((title, style), (f"  {detail}" if detail else "", LABEL))


def _label(label) -> tuple[str, str]:
    return f"  {label:<{LABEL_WIDTH}}", LABEL


def _footer(label, path):
    _print()
    _print((f"{label}  ", LABEL), str(path))


def _print(*parts, stderr=False):
    """One line from `parts` (text, or (text, style) pairs). A fresh Console
    each time, so it sees the current stdout / stderr: redirected output (the
    tests) is plain, and a terminal gets colour. soft_wrap: rich never breaks a
    line itself."""
    console = Console(stderr=stderr, highlight=False, emoji=False, soft_wrap=True)
    console.print(Text.assemble(*parts))


# --- sweep log (plain text) --------------------------------------------------


def _log_line(row, job) -> str:
    stats = ["hp", *job.stats]
    head = " / ".join(f"+{row['deltas'][s]:>2} {s.upper()}" for s in stats)
    totals = "/".join(str(row["spread"][s]) for s in stats)
    parts = [f"{head}  (totals {totals})"]
    if len(row["attacks"]) > 1:
        parts += [
            f"move{i}={attack['damage'] / row['HP'] * 100:.1f}%"
            for i, attack in enumerate(row["attacks"], 1)
        ]
        label = "worst" if job.combine == "each" else "sum"
    else:
        label = "dealt"
    parts.append(f"{label}={row['pct'] * 100:.2f}%")
    return "  ".join(parts)


def _frontier_log_line(total, row, job) -> str:
    spread = " / ".join(f"{row['spread'][s]} {s.upper()}" for s in ["hp", *job.stats])
    surviving, combos = row["odds"]
    return (
        f"+{total:<3} {spread:<24} "
        f"{row['pct'] * 100:5.1f}%   survives {surviving / combos * 100:5.1f}%"
    )


def _write_log(lines):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOG_FILE.write_text("".join(line + "\n" for line in lines))
