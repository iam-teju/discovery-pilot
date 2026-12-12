"""Compare the engine's output with the hand labels for the golden set.

The hand labels answer five questions per item with a letter. This script
turns the engine's structured output into the same letters, then reports
agreement as counts per question and lists every disagreement.

Run:  python score_golden.py private/golden_tagged.jsonl private/golden_labels.csv

Q1 Did the writer use Urban Company for what they describe?
   A specific occasion / B only in general terms / C no, or someone else / D not clear
Q2 What happened to the job?
   A done / B done with a problem / C came but not done properly / D not stated
Q3 How many times have they used Urban Company, by their own words?
   A once / B more than once / C not stated
Q4 Overall feeling
   A satisfied / B mixed / C unsatisfied / D not stated
Q5 A returned within 90 days / B 90 days or more without booking / C neither established
"""
import csv
import json
import sys

OTHER_PROVIDERS = ("local_provider", "same_pro_directly", "other_app", "diy")
QUESTIONS = {
    "q1": "Used Urban Company?",
    "q2": "What happened to the job",
    "q3": "Times used",
    "q4": "Overall feeling",
    "q5": "90-day status",
}
# The letter that means "the text does not say", per question.
NOT_STATED = {"q1": "D", "q2": "D", "q3": "C", "q4": "D", "q5": "C"}


def engine_letters(r):
    occs = r["occasions"]
    uc_specific = [o for o in occs if o["specificity"] == "specific_occasion"
                   and o["handled_by"]["value"] == "uc"]
    uc_general = [o for o in occs if o["specificity"] == "general_statement"
                  and o["handled_by"]["value"] == "uc"]
    other = [o for o in occs if o["handled_by"]["value"] in OTHER_PROVIDERS]

    if uc_specific:
        q1 = "A"
    elif uc_general or r["services_used"] or r["reported_use"]["value"] != "unknown":
        q1 = "B"
    elif other:
        q1 = "C"
    else:
        q1 = "D"

    q2 = "D"
    if uc_specific:
        q2 = {"done": "A", "done_with_problem": "B", "visited_not_resolved": "C"}.get(
            uc_specific[0]["job_result"]["value"], "D")

    q3 = {"used_once": "A", "used_more_than_once": "B"}.get(r["reported_use"]["value"], "C")

    signals = set()
    for o in occs:
        v = o["outcome"]["value"]
        if v == "satisfied":
            signals.add("+")
        elif v == "unsatisfied":
            signals.add("-")
        elif v == "mixed":
            signals.update("+-")
        for fb in o["feedback"]:
            signals.add("+" if fb["polarity"] == "liked" else "-")
    for fb in r["general_feedback"]:
        signals.add("+" if fb["polarity"] == "liked" else "-")
    q4 = {frozenset("+"): "A", frozenset("-"): "C", frozenset("+-"): "B"}.get(
        frozenset(signals), "D")

    if any(l["derived"]["qualifying_return"] == "yes" for l in r["repeat_links"]):
        q5 = "A"
    elif any(n["derived"]["lapse_established"] == "yes" for n in r["non_returns"]):
        q5 = "B"
    else:
        q5 = "C"
    return {"q1": q1, "q2": q2, "q3": q3, "q4": q4, "q5": q5}


def main(tagged_path, labels_path):
    with open(labels_path, newline="", encoding="utf-8") as f:
        human = {row["id"]: row for row in csv.DictReader(f)}
    engine, errors, review_flags = {}, [], []
    with open(tagged_path, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            if "error" in rec:
                errors.append(rec["id"])
                continue
            engine[rec["id"]] = engine_letters(rec["result"])
            r = rec["result"]
            if (any(l["derived"]["qualifying_return"] == "needs_review" for l in r["repeat_links"])
                    or any(n["derived"]["lapse_established"] == "needs_review" for n in r["non_returns"])):
                review_flags.append(rec["id"])

    ids = [i for i in human if i in engine]
    print(f"Items scored: {len(ids)} of {len(human)} labelled")
    if errors:
        print(f"Items the engine failed on: {', '.join(errors)}")

    print("\nAgreement by question (counts)")
    print(f"{'question':28} {'agree':>6} {'of':>4}   {'human found an answer':>22} {'engine matched it':>18} {'engine said not stated':>23}")
    disagreements = []
    for q, name in QUESTIONS.items():
        agree = sum(human[i][q] == engine[i][q] for i in ids)
        answered = [i for i in ids if human[i][q] != NOT_STATED[q]]
        matched = sum(human[i][q] == engine[i][q] for i in answered)
        silent = sum(engine[i][q] == NOT_STATED[q] for i in answered)
        print(f"{name:28} {agree:>6} {len(ids):>4}   {len(answered):>22} {matched:>18} {silent:>23}")
        for i in ids:
            if human[i][q] != engine[i][q]:
                disagreements.append((i, name, human[i][q], engine[i][q]))

    claimed = [i for i in ids if engine[i]["q5"] != "C"]
    unsupported = [i for i in claimed if human[i]["q5"] == "C"]
    print(f"\n90-day claims by the engine: {len(claimed)}")
    print(f"  of which the human found no such evidence: {len(unsupported)} {unsupported if unsupported else ''}")
    print(f"90-day claims held for human review: {len(review_flags)} {review_flags if review_flags else ''}")

    print(f"\nDisagreements: {len(disagreements)}")
    for i, name, h, e in sorted(disagreements, key=lambda d: (int(d[0][1:]) if d[0][1:].isdigit() else 0, d[1])):
        print(f"  {i:4} {name:28} human {h}   engine {e}")

    out = tagged_path.rsplit(".", 1)[0] + "_scores.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id"] + [f"human_{q}" for q in QUESTIONS] + [f"engine_{q}" for q in QUESTIONS])
        for i in ids:
            w.writerow([i] + [human[i][q] for q in QUESTIONS] + [engine[i][q] for q in QUESTIONS])
    print(f"\nPer-item letters written to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python score_golden.py <tagged.jsonl> <labels.csv>")
    main(sys.argv[1], sys.argv[2])
