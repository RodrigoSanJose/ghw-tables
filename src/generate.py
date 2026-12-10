"""
Compute the tables and write them for the website.  From the repository folder, run

    python3 src/generate.py

It does the following:
  1. start with the trivial bounds  r <= d_r <= p_m  for every code of src/parameters.py;
  2. read the computed values of data/manual.csv;
  3. apply all the rules of src/rules.py to all the codes, again and again, until a full pass
     changes nothing;
  4. check that every lower bound is at most the corresponding upper bound;
  5. apply [SJ26b, Thm. 1.1] to the remaining open weights, saving their previous lower bounds;
  6. print a summary, and write the tables for the website in docs/data/.

Everything is computed from scratch every time, so never edit the files in docs/data/ by hand.

"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from formulas import B, dim_PRM, p
from parameters import codes
from rules import RULES
from table import Table

REPOSITORY = Path(__file__).resolve().parent.parent
MANUAL = REPOSITORY.joinpath("data", "manual.csv")
REFERENCES = REPOSITORY.joinpath("data", "references.csv")
OUTPUT = REPOSITORY.joinpath("docs", "data")

MANUAL_COLUMNS = ["q", "d", "m", "r", "lower", "upper", "source", "note"]
REFERENCES_COLUMNS = ["key", "citation", "link"]
REFERENCE_METADATA_COLUMNS = ["title", "short_title"]
EXACT_WEIGHT_RULE = "SJ26b Thm. 1.1"


def read_references(path):
    """Read citations and links, with optional title and short_title for publication analytics."""
    references = {}
    # "utf-8-sig" also accepts the files saved by Excel, which start with an invisible character.
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        columns = reader.fieldnames or []
        if (columns[:3] != REFERENCES_COLUMNS or len(set(columns)) != len(columns)
                or any(column not in REFERENCE_METADATA_COLUMNS for column in columns[3:])):
            sys.exit(f"{path.name}: expected {','.join(REFERENCES_COLUMNS)}, optionally followed by "
                     + ",".join(REFERENCE_METADATA_COLUMNS))
        for row in reader:
            reference = {"citation": row["citation"], "link": row["link"]}
            for column in REFERENCE_METADATA_COLUMNS:
                value = (row.get(column) or "").strip()
                if value:
                    reference[column] = value
            references[row["key"]] = reference
    return references


def read_computed_values(table, path, references):
    """Read data/manual.csv into table.computed, checking every line.

    The columns are  q, d, m, r, lower, upper, source, note.  An empty `lower` (or `upper`) means
    that the line only gives an upper (or a lower) bound.  The source must be a key of
    data/references.csv.  A note that contains a comma must be written between double quotes.
    The program stops with a message if a line is not valid.
    """
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != MANUAL_COLUMNS:
            sys.exit(f"{path.name}: the first line must be  {','.join(MANUAL_COLUMNS)}")
        for row in reader:
            where = f"{path.name}, line {reader.line_num}"
            # csv.DictReader puts the extra columns of a line under the key None, and gives the
            # value None to the missing ones.
            if None in row or None in row.values():
                sys.exit(f"{where}: a line must have the 8 columns {','.join(MANUAL_COLUMNS)} "
                         f"(write the note between double quotes if it contains a comma).")
            try:
                q, d, m, r = int(row["q"]), int(row["d"]), int(row["m"]), int(row["r"])
                lower = int(row["lower"]) if row["lower"].strip() else None
                upper = int(row["upper"]) if row["upper"].strip() else None
            except ValueError:
                sys.exit(f"{where}: q, d, m, r, lower and upper must be whole numbers "
                         f"(lower or upper may be empty).")
            if (q, d, m) not in table.codes:
                sys.exit(f"{where}: PRM_{q}({d},{m}) is not in the tables (see src/parameters.py).")
            if not 1 <= r <= dim_PRM(q, d, m):
                sys.exit(f"{where}: r must be between 1 and k_d(m) = {dim_PRM(q, d, m)}.")
            if lower is None and upper is None:
                sys.exit(f"{where}: give a lower bound, an upper bound, or both.")
            if lower is not None and upper is not None and lower > upper:
                sys.exit(f"{where}: the lower bound is larger than the upper bound.")
            if row["source"] not in references:
                sys.exit(f"{where}: the source '{row['source']}' is not a key of {REFERENCES.name}.")
            entry = {"r": r, "lower": lower, "upper": upper, "source": row["source"], "note": row["note"]}
            if (q, d, m) not in table.computed:
                table.computed[q, d, m] = []
            table.computed[q, d, m].append(entry)


def fill(table):
    """Apply all the rules to all the codes, again and again, until a full pass changes nothing.
    Returns the number of passes."""
    passes = 0
    while True:
        passes += 1
        changes = 0
        for q, d, m in table.codes:             # by q, then m, then d (see table.py)
            for rule in RULES:
                changes += rule(table, q, d, m)
        print(f"Pass {passes}: {changes} changes.")
        if changes == 0:
            return passes


def all_entries(table):
    """The list of all the pairs (code, r) of the table, with code = (q, d, m) and 1 <= r <= k_d(m)."""
    entries = []
    for code in table.codes:
        for r in range(1, len(table.lower[code])):
            entries.append((code, r))
    return entries


def check(table):
    """Stop if some lower bound is larger than the corresponding upper bound.  Otherwise return the
    list of counterexamples to [SJ26, Conj. 6.9], i.e. the upper bounds smaller than B_r(q, d, m)."""
    contradictions = []
    counterexamples = []
    for code, r in all_entries(table):
        q, d, m = code
        name = f"d_{r}(PRM_{q}({d},{m}))"
        lower, upper = table.lower[code][r], table.upper[code][r]
        if lower > upper:
            contradictions.append(f"{name}: lower bound {lower} {table.lower_reason[code][r]} is larger "
                                  f"than the upper bound {upper} {table.upper_reason[code][r]}")
        bound = B(q, d, m, r)
        if upper < bound:
            counterexamples.append(f"{name} <= {upper} < B_r = {bound}, by {table.upper_reason[code][r]}")
    if contradictions:
        print("\nCONTRADICTIONS (a computed value or a formula must be wrong):")
        for text in contradictions:
            print("  " + text)
        sys.exit(1)
    return counterexamples


def apply_exact_weights(table):
    """Apply [SJ26b, Thm. 1.1] after the independent bounds reach a fixed point."""
    open_entries = []
    for code, r in all_entries(table):
        q, d, m = code
        upper = table.upper[code][r]
        bound = B(q, d, m, r)
        if upper != bound:
            reason = table.upper_reason[code][r]
            raise ValueError(f"d_{r}(PRM_{q}({d},{m})): upper bound {upper} from {reason} differs from "
                             f"B_r = {bound}, the exact value by [SJ26b, Thm. 1.1].")
        if table.lower[code][r] < upper:
            open_entries.append((code, r))

    for code, r in open_entries:
        reason = {"rule": EXACT_WEIGHT_RULE, "previous": table.lower[code][r],
                  "previous_reason": table.lower_reason[code][r]}
        table.improve_lower(code, r, table.upper[code][r], reason)


def print_report(table):
    """Print a summary of the tables."""
    weights = Counter()           # number of weights, for each q
    exact = Counter()             # number of exact weights, for each q
    settled = Counter()           # number of weights settled by [SJ26b, Thm. 1.1], for each q
    lower_rules = Counter()       # how many lower bounds come from each rule
    upper_rules = Counter()
    trivial = 0
    for code, r in all_entries(table):
        q = code[0]
        weights[q] += 1
        if table.is_exact(code, r):
            exact[q] += 1
        lower_rule = table.lower_reason[code][r]["rule"]
        upper_rule = table.upper_reason[code][r]["rule"]
        if lower_rule == EXACT_WEIGHT_RULE:
            settled[q] += 1
        lower_rules[lower_rule] += 1
        upper_rules[upper_rule] += 1
        if lower_rule == "trivial" or upper_rule == "trivial":
            trivial += 1

    total, total_exact = sum(weights.values()), sum(exact.values())
    print(f"\n{len(table.codes)} codes, {total} weights: {total_exact} exact, "
          f"including {sum(settled.values())} settled by [SJ26b, Thm. 1.1].")
    for q in sorted(weights):
        print(f"  q = {q}: {weights[q]} weights, {exact[q]} exact, {settled[q]} settled by [SJ26b].")
    print("Lower bounds by rule: " + ", ".join(f"{rule}: {n}" for rule, n in lower_rules.most_common()))
    print("Upper bounds by rule: " + ", ".join(f"{rule}: {n}" for rule, n in upper_rules.most_common()))
    if trivial:
        print(f"WARNING: {trivial} weights still have a trivial bound.")


def write_json(path, data):
    """Write data to a JSON file, in a compact form.  The same data always gives the same file."""
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, separators=(",", ":"))
        file.write("\n")


def write_website_data(table, references, folder):
    """Write one file q{q}_m{m}.json for each pair (q, m), with all the codes PRM_q(d, m), and an
    index file index.json.  The files of a previous run are deleted first."""
    folder.mkdir(parents=True, exist_ok=True)
    for old_file in folder.glob("*.json"):
        old_file.unlink()

    # degrees[q, m] = the list of degrees d of the codes PRM_q(d, m) in the tables.  A Python
    # dictionary remembers the order in which its keys were added, so the tables are written
    # (and listed in index.json) by q, then m.
    degrees = {}
    for q, d, m in table.codes:
        if (q, m) not in degrees:
            degrees[q, m] = []
        degrees[q, m].append(d)

    index = {"references": references, "tables": []}
    for q, m in degrees:
        data = {"q": q, "m": m, "n": p(q, m), "codes": []}
        exact = settled = total = 0
        for d in degrees[q, m]:
            code = (q, d, m)
            data["codes"].append({"d": d, "k": dim_PRM(q, d, m),
                                  "lower": table.lower[code], "upper": table.upper[code],
                                  "lower_reason": table.lower_reason[code],
                                  "upper_reason": table.upper_reason[code]})
            for r in range(1, dim_PRM(q, d, m) + 1):
                total += 1
                if table.is_exact(code, r):
                    exact += 1
                    if table.lower_reason[code][r]["rule"] == EXACT_WEIGHT_RULE:
                        settled += 1
        file_name = f"q{q}_m{m}.json"
        write_json(folder.joinpath(file_name), data)
        index["tables"].append({"q": q, "m": m, "n": p(q, m), "degrees": degrees[q, m], "file": file_name,
                                "weights": total, "exact": exact, "settled": settled})
    write_json(folder.joinpath("index.json"), index)
    print(f"\nWrote {len(index['tables'])} tables and index.json in {folder}.")


def main():
    table = Table(codes())
    references = read_references(REFERENCES)
    read_computed_values(table, MANUAL, references)
    passes = fill(table)
    print(f"Nothing changed in pass {passes}, so the independent bounds are complete.")
    counterexamples = check(table)
    if counterexamples:
        sys.exit("Upper bounds below the exact value from [SJ26b, Thm. 1.1]:\n  "
                 + "\n  ".join(counterexamples))
    try:
        apply_exact_weights(table)
    except ValueError as error:
        sys.exit(str(error))
    print_report(table)
    write_website_data(table, references, OUTPUT)


if __name__ == "__main__":
    main()
