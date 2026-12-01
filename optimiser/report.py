"""Everything the tool prints, and the sweep log. The calculation modules
return results; this module is the only one that writes them out.

Output is plain labelled lines -- no box-drawing dividers.
"""

import sys

from . import ROOT
from .rules import TOTAL_CAP
from .sets import SHOWDOWN_STATS

LOG_FILE = ROOT / "outputs" / "outputs.txt"
SHOWDOWN_NAMES = {stat: name for name, stat in SHOWDOWN_STATS.items()}


def error(message, hint=None):
    """A problem the user can fix (or a bug), on stderr."""
    red, bold, reset = (
        ("\033[31m", "\033[1m", "\033[0m") if sys.stderr.isatty() else ("",) * 3
    )
    print(f"\n{red}{bold}error:{reset} {message}", file=sys.stderr)
    if hint:
        print(f"{bold}hint:{reset}  {hint}", file=sys.stderr)


def created(path):
    print(f"Created {path} from the template. Fill it in, then run this again.")


def mechanics_note(sv_only):
    """Say that the run uses SV mechanics, and which names made it."""
    if sv_only:
        verb = "is" if len(sv_only) == 1 else "are"
        print(
            f"Note: {', '.join(sv_only)} {verb}n't in Pokémon Champions -- "
            "using Scarlet/Violet mechanics."
        )


def optimise(job, runs):
    """optimise: the optimal spread per nature, with TUNER's pick."""
    mechanics_note(job.sv_only)
    for run in runs:
        nature_header(run.nature, run.note)
        result("OPTIMAL", run.row, job)
        if job.tuner:
            tuned(run.tuned, run.row, job)
        if run.primary:
            sweep_log(run.rows, job)


def survive(job, runs):
    """survive: the fewest SP that survive, per nature."""
    mechanics_note(job.sv_only)
    for run in runs:
        nature_header(run.nature, run.note)
        survivor(run.row, run.survives, job)
        if run.primary:
            sweep_log(run.rows, job)


def nature_header(nature, note=None):
    print()
    print(f"Defender nature: {nature}" + (f"  ({note})" if note else ""))


def result(title, row, job, damage_suffix="", spread_suffix=""):
    """One labelled block: the spread, its damage and survival, and the calcs."""
    print()
    print(title)
    _line("Spread:", spread_text(row, job, spread_suffix))
    pct = row["pct"] * 100
    remaining = 100 - pct - row["chip"] / row["HP"] * 100
    _line(
        _damage_label(job),
        f"{row['damage']} / {row['HP']} HP  "
        f"({pct:.1f}% dealt, {remaining:.1f}% remaining{damage_suffix})",
    )
    if row["chip"]:
        _line(
            "Prior:",
            f"{row['chip']} HP already lost, "
            f"{row['HP'] - row['chip']} HP left before the hit",
        )
    if job.survive_rolls < 16 or job.hits > 1 or row["effects"]:
        surviving, total = row["odds"]
        hits = f"{job.hits} hits on " if job.hits > 1 else ""
        effects = f"  (with {', '.join(row['effects'])})" if row["effects"] else ""
        _line(
            "Survives:",
            f"{hits}{surviving / total * 100:.1f}% of damage rolls{effects}",
        )
    for i, attack in enumerate(row["attacks"]):
        _line("Calc:" if i == 0 else "", attack["desc"])


def tuned(row, optimal, job):
    priority, tolerance = job.tuner["priority"].upper(), job.tuner.get("tolerance")
    if tolerance is None:
        among = "survivors"
        if job.survive_rolls < 16:
            among += f" of >= {job.survive_rolls}/16 rolls"
        title = f"TUNED  (priority: {priority}, max SP among {among})"
    else:
        title = f"TUNED  (priority: {priority}, tolerance: +{tolerance}%)"

    if row is None or row is optimal:
        print()
        print(title)
        if row is optimal:
            print("  Same as optimal.")
        elif tolerance is None:
            print("  No surviving spread found in this budget.")
        else:
            print("  No spread found within tolerance.")
        return
    cost = (row["pct"] - optimal["pct"]) * 100
    result(title, row, job, damage_suffix=f", +{cost:.2f}% vs optimal")


def survivor(row, survives, job):
    """survive's answer: the cheapest surviving spread, or the best failure."""
    if not survives:
        title = "NOT SURVIVABLE"
    else:
        title = "MINIMUM SP TO SURVIVE" + _hits_phrase(job)
        if job.survive_rolls < 16:
            title += f" >= {job.survive_rolls}/16 ROLLS"
    total = sum(row["deltas"].values())
    result(title, row, job, spread_suffix=f", total +{total} SP")


def sweep_log(rows, job):
    """Write every row searched to the sweep log and say where it is."""
    _write_log(_log_line(row, job) for row in rows)
    print()
    print(f"Sweep log: {LOG_FILE.relative_to(ROOT)}")


def frontier(job, f):
    """Print the frontier's key rows and write all of it to the sweep log.

    The console shows every 8 SP, plus the totals where survival first
    becomes possible, first meets SURVIVE_ROLLS, and first becomes certain;
    then one line on what each SP past the survival point still buys.
    """
    mechanics_note(job.sv_only)
    nature_header(f.nature, f.note)

    def line(total, row, note=""):
        surviving, combos = row["odds"]
        return (
            f"+{total:<3} {spread_text(row, job, deltas=False):<24} "
            f"{row['pct'] * 100:5.1f}%   survives {surviving / combos * 100:5.1f}%"
            + note
        )

    _write_log(line(total, row) for total, row in f.points)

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

    print()
    over = f"; survival over {job.hits} hits" if job.hits > 1 else ""
    print(f"FRONTIER  (best spread at each total SP added{over})")
    for total, row in f.points:
        if total % 8 == 0 or total == last or total in notes:
            note = f"   <- {', '.join(notes[total])}" if total in notes else ""
            print("  " + line(total, row, note))

    print()
    if f.meets is None:
        print(f"Nothing up to +{last} SP survives.")
    elif f.per_sp is not None:
        print(
            f"Survives from +{f.meets} SP; past that, each extra SP lowers "
            f"damage by {f.per_sp * 100:.2f}% on average."
        )
    else:
        print(f"Survives only at +{last} SP.")
    print()
    print(f"Full frontier: {LOG_FILE.relative_to(ROOT)}")


def build(b):
    """build: the answer as a ready-to-paste set, the nature and SP summary,
    then every goal re-checked against the whole spread."""
    mechanics_note(b.sv_only)
    if b.nature is None:
        _infeasible(b)
        return
    used = sum(b.sp.values())
    item = f" @ {b.base['item']}" if b.base["item"] else ""
    print()
    print("BEST SPREAD")
    print()
    print(f"{b.base['name']}{item}")
    if b.base["ability"]:
        print(f"Ability: {b.base['ability']}")
    print(sp_line(b.sp))
    print(f"{b.nature} Nature")
    print()
    if b.base["nature"]:
        print(f"Nature:   {b.nature}  (fixed by POKEMON)")
    elif len(b.winners) == len(b.natures):
        print(f"Nature:   {b.nature}  (any nature works)")
    elif len(b.winners) > 1:
        print(f"Nature:   {b.nature}  (also works: {', '.join(b.winners[1:])})")
    else:
        print(f"Nature:   {b.nature}")
    print(f"SP used:  {used} of {TOTAL_CAP}  ({TOTAL_CAP - used} left to spend)")

    print()
    print("GOALS")
    width = max(len(g["label"]) for g in b.goals)
    for g, ok, facts in b.checks:
        detail = _goal_detail(g, facts)
        print(f"  {'ok   ' if ok else 'FAILS'}  {g['label']:<{width}}  {detail}")
    if not all(ok for _, ok, _ in b.checks):
        print()
        print(
            "A goal fails with the whole spread even though it passed on its own --"
            " usually an ability that depends on the full spread (e.g. Protosynthesis"
            " boosting the highest stat). Adjust that stat by hand."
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
        return f"{g['move']['name']}{times}: {up_to}, {chance:.1f}% to {what}"
    return f"{g['move']['name']}{times}: {up_to}, survives {chance:.1f}% of rolls"


def _infeasible(b):
    print()
    print("NO SPREAD MEETS EVERY GOAL")
    if b.over_cap:
        nature, sp = b.over_cap
        need = sum(sp.values())
        print(
            f"  Cheapest: {need} SP with {nature} -- {need - TOTAL_CAP} over the 66 cap"
        )
        print(f"  {sp_line(sp)}")
        return
    for label in b.impossible:
        print(f"  Impossible even at max SP: {label}")
    if not b.impossible:
        print("  Each goal is possible alone, but not all together within the caps")


def sp_line(sp) -> str:
    parts = [
        f"{sp[s]} {SHOWDOWN_NAMES[s]}" for s in SHOWDOWN_STATS.values() if sp.get(s)
    ]
    return "SPs: " + (" / ".join(parts) if parts else "none")


def spread_text(row, job, suffix="", deltas=True) -> str:
    """'4 HP / 28 DEF  (+4 HP / +28 DEF)'."""
    stats = ["hp", *job.stats]
    text = " / ".join(f"{row['spread'][s]} {s.upper()}" for s in stats)
    if not deltas:
        return text
    added = " / ".join(f"+{row['deltas'][s]} {s.upper()}" for s in stats)
    return f"{text}  ({added}{suffix})"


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


def _damage_label(job) -> str:
    if len(job.attackers) == 1:
        return "Damage:"
    return "Worst:" if job.combine == "each" else "Combined:"


def _hits_phrase(job) -> str:
    """'', ' 2 HITS', ' 2 TURNS', ' EACH HIT' or ' 2 HITS OF EACH ATTACK'."""
    several = len(job.attackers) > 1
    if several and job.combine == "each":
        return f" {job.hits} HITS OF EACH ATTACK" if job.hits > 1 else " EACH HIT"
    if job.hits > 1:
        return f" {job.hits} {'TURNS' if several else 'HITS'}"
    return ""


def _line(label, text):
    print(f"  {label:<11}{text}")


def _write_log(lines):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOG_FILE.write_text("".join(line + "\n" for line in lines))
