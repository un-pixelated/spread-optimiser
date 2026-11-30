"""Console output and the sweep log for the defensive search.

Output is plain labelled lines -- no box-drawing dividers.
"""

from . import ROOT
from .survival import meets_survival

LOG_FILE = ROOT / "outputs" / "outputs.txt"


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


def frontier(points, job):
    """Print the frontier's key rows and write all of it to the sweep log.

    `points` is [(total, row)], ascending. The console shows every 8 SP, plus
    the totals where survival first becomes possible, first meets
    SURVIVE_ROLLS, and first becomes certain; then one line on what each SP
    past the survival point still buys.
    """

    def line(total, row, note=""):
        surviving, combos = row["odds"]
        return (
            f"+{total:<3} {spread_text(row, job, deltas=False):<24} "
            f"{row['pct'] * 100:5.1f}%   survives {surviving / combos * 100:5.1f}%"
            + note
        )

    _write_log(line(total, row) for total, row in points)

    def first(test):
        return next((total for total, row in points if test(row)), None)

    meets = first(lambda r: meets_survival(r["odds"], job.survive_rolls))
    milestones = [(first(lambda r: r["odds"][0] > 0), "can survive")]
    if job.survive_rolls < 16:
        milestones += [
            (meets, f"survives {job.survive_rolls}/16 rolls"),
            (first(lambda r: r["odds"][0] == r["odds"][1]), "always survives"),
        ]
    else:  # meeting 16/16 *is* always surviving
        milestones.append((meets, "always survives"))
    notes = {}
    for total, note in milestones:
        if total is not None:
            notes.setdefault(total, []).append(note)
    last = points[-1][0]

    print()
    over = f"; survival over {job.hits} hits" if job.hits > 1 else ""
    print(f"FRONTIER  (best spread at each total SP added{over})")
    for total, row in points:
        if total % 8 == 0 or total == last or total in notes:
            note = f"   <- {', '.join(notes[total])}" if total in notes else ""
            print("  " + line(total, row, note))

    print()
    if meets is None:
        print(f"Nothing up to +{last} SP survives.")
    elif meets < last:
        by_total = dict(points)
        per_sp = (by_total[meets]["pct"] - by_total[last]["pct"]) * 100 / (last - meets)
        print(
            f"Survives from +{meets} SP; past that, each extra SP lowers "
            f"damage by {per_sp:.2f}% on average."
        )
    else:
        print(f"Survives only at +{last} SP.")
    print()
    print(f"Full frontier: {LOG_FILE.relative_to(ROOT)}")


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
