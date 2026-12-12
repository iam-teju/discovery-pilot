"""Tag a CSV of items and write results to a private JSONL file.

Input columns: id, source, url, date, rating, subset, context, text
  context is optional: the thread title or the post the item replies to.
  subset is "ordinary" or "challenge". Challenge items are deliberately chosen
  test cases and are excluded from frequency counts.

Run:  python batch.py private/pilot_items.csv private/pilot_tagged.jsonl

Keep both files out of the public repo (the private/ folder is git-ignored).
"""
import csv
import json
import sys

from tagger import tag_item


def main(in_path: str, out_path: str) -> None:
    tokens_in = tokens_out = n = errors = 0
    with open(in_path, newline="", encoding="utf-8") as f, \
            open(out_path, "w", encoding="utf-8") as out:
        for row in csv.DictReader(f):
            text = (row.get("text") or "").strip()
            if not text:
                continue
            try:
                result, problems, usage = tag_item(text, (row.get("context") or "").strip())
            except Exception as e:  # keep going, record the failure
                errors += 1
                out.write(json.dumps({"id": row.get("id"), "error": str(e)}) + "\n")
                continue
            n += 1
            tokens_in += usage["input_tokens"]
            tokens_out += usage["output_tokens"]
            meta = {k: row.get(k, "") for k in ("id", "source", "url", "date", "rating", "subset")}
            out.write(json.dumps({**meta, "result": result, "quote_problems": problems},
                                 ensure_ascii=False) + "\n")
            print(f"tagged {meta['id']}: {len(result['occasions'])} occasion(s), "
                  f"{len(problems)} quote problem(s)")
    print(f"\n{n} items tagged, {errors} errors")
    if n:
        print(f"tokens: {tokens_in} in, {tokens_out} out "
              f"(average {tokens_in // n} in, {tokens_out // n} out per item)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python batch.py <input.csv> <output.jsonl>")
    main(sys.argv[1], sys.argv[2])
