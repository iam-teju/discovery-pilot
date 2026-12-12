"""Tag one source item with the occasion schema, then verify and derive.

The model proposes labels. The code in `finalize` decides what survives:
  - a label is kept only if its quote is found in the source text
  - quotes are replaced with the exact span from the source text
  - whether a later booking counts as a qualifying return is derived from
    verified occasion fields, never taken from the model directly
"""
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from schema import TagResult

SYSTEM_PROMPT = """You tag public posts about home services in India (cleaning, AC and appliance repair, plumber, electrician, carpenter, salon, massage, pest control, painting). "UC" means Urban Company (formerly UrbanClap).

You are given an ITEM written by one author. You may also be given CONTEXT: the thread title or the post the item replies to, written by someone else.

Extract only what the item states. Never infer.

Evidence rules:
1. Every labelled value needs a quote: words copied exactly from the ITEM that support that specific label. If the item does not support a label, set value to "unknown", quote to "" and context_quote to "".
2. Use CONTEXT only to interpret the item, never as evidence of what the author experienced. If you needed the context to understand a label (for example the item says "They did a great job at mine" and the context shows the thread is about bathroom cleaning, or the item says "Yes" to a question about Urban Company electricians), give the item's words in quote and the context's words in context_quote. Otherwise leave context_quote as "".
3. If the item itself names a service, use the item's service, not the thread's. A reply about fridge cleaning in a thread about bathroom cleaning is about fridge cleaning.
4. A quote that supports one label does not support another. "Called our plumber" supports who handled the need. It says nothing about satisfaction.

Occasions:
5. An occasion is one need at home or in personal care and how it was handled. Set specificity to "specific_occasion" only when the author describes one identifiable need at one time. A general statement such as "I have used their plumbers, carpenters and cleaners many times" is NOT a set of occasions: put each service in services_used with the quote, and create no occasion for it unless a specific one is also described.
6. handled_by is who ended up dealing with the need: "uc", "local_provider", "same_pro_directly" (the same professional booked outside the app), "other_app", "diy", "deferred". If the author is still deciding, it is "unknown".
7. job_result is what the author says happened to the job: "done"; "done_with_problem" (the work was done but something went wrong, such as damage); "visited_not_resolved" (someone came but the need was not fixed); "not_booked_or_not_started" (the author tried or planned but nothing took place); otherwise "unknown". A visit is not a completed job. Never assume the platform's booking status.
8. who_booked: first-person wording such as "I booked" or "I used" supports "author". A booking by a spouse, parent, flatmate or anyone else is "other_household_member".
9. eligibility: "redo_or_warranty" for a free redo or warranty visit; "refund_received" when the author says money was refunded; "refund_offered_not_taken" when a refund was offered and declined or not received. Otherwise "unknown".
10. reasons explain why an option was or was not used for this need. For each, set about_option to the option the reason is about and direction to "for" or "against". "Local electricians don't have time for small jobs" is about local_provider, against. "I'm scared of wires so I can't do it myself" is about diy, against. A reason against one option is not a reason for another: do not add a "for uc" reason unless the author states one.
11. feedback is what the author liked or disliked about a service, in their words. Put it on the occasion it describes, or in general_feedback when it is not about one occasion. Feedback is not a reason for choosing a provider.

Repeat behaviour:
12. Keep these separate:
   - intent: what the author says they will do in future.
   - reported_use: "used_more_than_once" only if the author says so; "used_once" only if the author says they used UC a single time or never again. "It was my first time booking" describes that occasion and leaves later use unknown.
   - repeat_links: the gap between two different, specific UC bookings that are both listed as occasions.
   - non_returns: an explicit statement that no further UC booking followed a UC booking.
13. repeat_links: add one only when the item describes two different specific UC bookings. anchor_index and later_index must differ. Give the timing evidence as literal quotes: timing_quote for relative wording ("six weeks after", "ten days later", "a year later"), and anchor_date_quote and later_date_quote for when each booking happened ("in April", "In June"). Use "" for any that are absent. Set gap to your reading of that evidence, or "unknown" if the text gives no timing. A warranty period, a price or any other number is not a gap between bookings.
14. non_returns: add one only when the author says they did not book UC again after a UC booking (for example "never booked again", "didn't book UC again for four months"). Silence is not a non-return. The statement_quote must be the words that say no booking was made. Set period only if the text states how long, and quote those words in period_quote. Put the stated reason for not booking again in the non_return's reasons.
15. A positive review does not mean the customer returned. "Great AC service" has no repeat_links and no non_returns.
16. "I won't use UC again" is intent only. It is not a non_return, because it says nothing about what has happened.

Item level:
17. relevance: "customer_account" if the author describes their own experience of a home service; "general_household_discussion" if they discuss or ask about home services without describing their own use; "professional_post" if written by a service professional about their work; "noise" if unrelated or spam. For "noise" and "professional_post", return no occasions.
18. city, household and found_uc_via: only if stated, otherwise "unknown".
"""

CLAIM_FIELDS = ("category", "stage", "trigger", "uc_considered", "uc_attempted",
                "handled_by", "job_result", "who_booked", "outcome", "eligibility")
JOB_DONE = ("done", "done_with_problem")

# A timing quote must contain some expression of time, not just any words.
TIME_RE = re.compile(
    r"\d|\b(day|days|week|weeks|month|months|year|years|fortnight|later|after|"
    r"next|ago|since|within|yesterday|today|january|february|march|april|may|"
    r"june|july|august|september|october|november|december|jan|feb|mar|apr|jun|"
    r"jul|aug|sep|sept|oct|nov|dec|summer|winter|monsoon|diwali)\b", re.I)


NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "couple": 2, "three": 3, "four": 4,
             "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "eleven": 11, "twelve": 12}
DURATION_RE = re.compile(
    r"\b(\d+|" + "|".join(NUM_WORDS) + r")\s+(?:of\s+)?(day|week|month|year)s?\b", re.I)
NEXT_RE = re.compile(r"\b(?:next|following)\s+(day|week|month)\b", re.I)
# Qualifiers that change what a stated duration means.
MORE_RE = re.compile(r"(more than|over|at least|upwards of|not less than)\s*$", re.I)
LESS_RE = re.compile(r"(less than|under|within|inside|not even|not more than|at most)\s*$", re.I)
HEDGE_RE = re.compile(r"(about|around|roughly|almost|nearly|approximately|approx\.?|some|maybe|like|barely)\s*$", re.I)
MORE_AFTER_RE = re.compile(r"^\s*(or more|\+|plus)", re.I)
HEDGE_AFTER_RE = re.compile(r"^\s*(or so|odd|-?ish)", re.I)
BIG = 10 ** 6
# Wording that asserts no booking was made. "No trouble booking" does not match.
ABSENCE_RE = re.compile(
    r"(n't|\bnot|\bnever|\bstopped|\bno longer)\b(?:\s+\w+){0,3}?\s+"
    r"(book|use|using|order|return|go back|went back|gone back|come back|came back|open|need|call)\w*"
    r"|\bonly once\b|\bno (?:more|further|other|second) (?:booking|order|service)s?\b"
    r"|\bnothing else came up\b", re.I)
MONTH_DAYS = {"january": 31, "february": 29, "march": 31, "april": 30, "may": 31,
              "june": 30, "july": 31, "august": 31, "september": 30,
              "october": 31, "november": 30, "december": 31}
MONTHS = list(MONTH_DAYS)
MONTH_RE = re.compile(r"\b(" + "|".join(m[:3] + r"(?:" + m[3:] + r")?" for m in MONTHS) + r")\b", re.I)
YEAR_RE = re.compile(r"\b((?:19|20)\d\d)\b")


def find_match(text: str, quote: str):
    """Locate `quote` in `text`, ignoring case and whitespace differences."""
    tokens = quote.split()
    if not tokens:
        return None
    return re.search(r"\s+".join(re.escape(t) for t in tokens), text, re.I)


def find_span(text: str, quote: str) -> Optional[str]:
    """Return the exact span of `text` matching `quote`, or None.

    What is returned, stored and displayed is always the original source text.
    """
    m = find_match(text, quote)
    return text[m.start():m.end()] if m else None


def duration_range(span: str, before: str = "", after: str = "") -> Optional[Tuple[int, int]]:
    """Smallest and largest number of days an explicit duration can mean.

    `before` and `after` are the source text around the span, so a qualifier
    such as "more than" is seen even when the quote starts at the number.
    Returns None when the wording is approximate or not an explicit duration.
    """
    m = DURATION_RE.search(span)
    if m:
        raw = m.group(1).lower()
        n = int(raw) if raw.isdigit() else NUM_WORDS[raw]
        unit = m.group(2).lower()
        lo, hi = {"day": (n, n), "week": (7 * n, 7 * n),
                  "month": (30 * n - 2, 31 * n), "year": (365 * n, 366 * n)}[unit]
        prefix = (before + span[:m.start()])[-30:]
        suffix = (span[m.end():] + after)[:12]
        if HEDGE_RE.search(prefix) or HEDGE_AFTER_RE.search(suffix):
            return None
        if MORE_RE.search(prefix) or MORE_AFTER_RE.search(suffix):
            at_least = re.search(r"at least|not less than", prefix, re.I) or MORE_AFTER_RE.search(suffix)
            return (lo if at_least else lo + 1), BIG
        if LESS_RE.search(prefix):
            inclusive = re.search(r"within|inside|not more than|at most", prefix, re.I)
            return 0, (hi if inclusive else hi - 1)
        return lo, hi
    m = NEXT_RE.search(span)
    if m:
        return {"day": (1, 1), "week": (1, 13), "month": (1, 61)}[m.group(1).lower()]
    return None


def month_gap_range(anchor_span: str, later_span: str,
                    anchor_year: Optional[int] = None,
                    later_year: Optional[int] = None) -> Optional[Tuple[int, int]]:
    """Day range between any date in one named month and any date in a later one.

    With both years given, the real distance is used. With no years, the later
    month is taken as the next occurrence. With only one year, returns None.
    """
    a, b = MONTH_RE.search(anchor_span), MONTH_RE.search(later_span)
    if not a or not b:
        return None
    i = next(k for k, m in enumerate(MONTHS) if m.startswith(a.group(1).lower()[:3]))
    j = next(k for k, m in enumerate(MONTHS) if m.startswith(b.group(1).lower()[:3]))
    if (anchor_year is None) != (later_year is None):
        return None
    if anchor_year is not None:
        steps = (later_year - anchor_year) * 12 + (j - i)
        if steps < 0:
            return None
        if steps == 0:
            return 0, MONTH_DAYS[MONTHS[i]] - 1
    else:
        steps = (j - i) % 12
        if steps == 0:
            return None  # same month name and no years: cannot tell
    between = [MONTHS[(i + s) % 12] for s in range(1, steps)]
    mid_hi = sum(MONTH_DAYS[m] for m in between)
    mid_lo = sum(28 if m == "february" else MONTH_DAYS[m] for m in between)
    return 1 + mid_lo, (MONTH_DAYS[MONTHS[i]] - 1) + mid_hi + MONTH_DAYS[MONTHS[j]]


def window_from_range(lo: int, hi: int) -> str:
    """A later booking counts if it falls within 90 days of the anchor."""
    if hi <= 90:
        return "within_90_days"
    if lo > 90:
        return "more_than_90_days"
    return "unknown"


def finalize(text: str, result: Dict[str, Any], context: str = "") -> List[str]:
    """Verify quotes, drop unsupported claims, derive return status.

    `text` is the item. `context` is the thread title or parent post, if any.
    A claim must always be supported by words from the item. Words from the
    context can only be cited as what was used to interpret it.

    Mutates `result` in place and returns a list of problems found.
    """
    problems: List[str] = []

    def check_claim(path: str, c: Dict[str, str]) -> None:
        if c["value"] == "unknown":
            c["quote"], c["context_quote"] = "", ""
            return
        span = find_span(text, c.get("quote", ""))
        if span is None:
            problems.append(f"{path}: '{c['value']}' not supported by a quote in the item, set to unknown")
            c["value"], c["quote"], c["context_quote"] = "unknown", "", ""
            return
        c["quote"] = span
        cq = c.get("context_quote", "")
        if cq.strip():
            cspan = find_span(context, cq) if context else None
            if cspan is None:
                problems.append(f"{path}: context quote not found in the context, removed")
            c["context_quote"] = cspan or ""

    def check_quoted(path: str, entries: List[Dict[str, str]], label_key: str) -> List[Dict[str, str]]:
        kept = []
        for e in entries:
            span = find_span(text, e["customer_words"])
            if span is None:
                problems.append(f"{path} '{e[label_key]}': quote not in item, dropped")
            else:
                e["customer_words"] = span
                kept.append(e)
        return kept

    def check_reasons(path: str, reasons: List[Dict[str, str]]) -> List[Dict[str, str]]:
        return check_quoted(f"{path}.reason", reasons, "theme")

    for name in ("intent", "reported_use"):
        check_claim(name, result[name])

    occs = result["occasions"]
    for i, occ in enumerate(occs):
        for field in CLAIM_FIELDS:
            check_claim(f"occasion[{i}].{field}", occ[field])
        occ["reasons"] = check_reasons(f"occasion[{i}]", occ["reasons"])
        occ["feedback"] = check_quoted(f"occasion[{i}].feedback", occ["feedback"], "polarity")
    result["services_used"] = check_quoted("services_used", result["services_used"], "category")
    result["general_feedback"] = check_quoted("general_feedback", result["general_feedback"], "polarity")

    def handled(i: int) -> str:
        return occs[i]["handled_by"]["value"]

    def specific(i: int) -> bool:
        return occs[i]["specificity"] == "specific_occasion"

    def uc_job_done(i: int) -> str:
        """Yes only when the item says UC handled this specific need and the
        job was done. A visit that did not resolve the need is not a yes."""
        if (specific(i) and handled(i) == "uc"
                and occs[i]["job_result"]["value"] in JOB_DONE):
            return "yes"
        return "unknown"

    def booker(i: int) -> str:
        return occs[i]["who_booked"]["value"]

    links = []
    for link in result["repeat_links"]:
        a, b = link["anchor_index"], link["later_index"]
        if not (0 <= a < len(occs) and 0 <= b < len(occs)):
            problems.append("repeat_link: index out of range, dropped")
            continue
        if a == b:
            problems.append("repeat_link: anchor and later booking are the same occasion, dropped")
            continue
        if not (specific(a) and specific(b)):
            problems.append("repeat_link: one of the occasions is a general statement, not a specific booking, dropped")
            continue
        if handled(a) not in ("uc", "unknown") or handled(b) not in ("uc", "unknown"):
            problems.append("repeat_link: one of the occasions was not handled by UC, dropped")
            continue

        matches = {}
        for key in ("timing_quote", "anchor_date_quote", "later_date_quote"):
            matches[key] = find_match(text, link[key])
            link[key] = text[matches[key].start():matches[key].end()] if matches[key] else ""

        def around(m):
            return text[max(0, m.start() - 30):m.start()], text[m.end():m.end() + 12]

        def year_near(m):
            y = YEAR_RE.search(text[m.start():m.end() + 10])
            return int(y.group(1)) if y else None

        # Where the words state an explicit duration or two month names, the
        # code computes the window and overrides the model.
        rng, basis = None, "none"
        if matches["timing_quote"]:
            rng = duration_range(link["timing_quote"], *around(matches["timing_quote"]))
            basis = "computed_from_stated_duration"
        if rng is None and matches["anchor_date_quote"] and matches["later_date_quote"]:
            rng = month_gap_range(
                link["anchor_date_quote"], link["later_date_quote"],
                year_near(matches["anchor_date_quote"]), year_near(matches["later_date_quote"]))
            basis = "computed_from_month_names"
        if rng is not None:
            computed = window_from_range(*rng)
            if link["gap"] != computed:
                problems.append(
                    f"repeat_link: model said '{link['gap']}' but the stated timing "
                    f"means '{computed}', corrected")
            link["gap"] = computed
        elif link["gap"] != "unknown":
            quotes = " ".join(link[k] for k in ("timing_quote", "anchor_date_quote", "later_date_quote"))
            if TIME_RE.search(quotes):
                basis = "model_extracted_needs_review"
            else:
                problems.append("repeat_link: timing not supported by words that state time, set to unknown")
                link["gap"], basis = "unknown", "none"
        else:
            basis = "none"

        # Derived from verified occasion fields, not from the model.
        anchor_completed = uc_job_done(a)
        later_completed = uc_job_done(b)
        if "unknown" in (booker(a), booker(b)):
            same_customer = "unknown"
        elif booker(a) == booker(b) == "author":
            same_customer = "yes"
        elif booker(a) != booker(b):
            same_customer = "no"
        else:  # both by "another household member": may or may not be one person
            same_customer = "unknown"
        later_elig = occs[b]["eligibility"]["value"]
        later_excluded = later_elig == "redo_or_warranty"
        refund_received = later_elig == "refund_received"
        # A confirmed yes or no about timing needs a computed gap. A gap that
        # rests only on the model's reading is held back for human review.
        gap_confirmed = basis.startswith("computed")
        if same_customer == "no" or later_excluded:
            qualifying = "no"
        elif link["gap"] == "unknown":
            qualifying = "unknown"
        elif not gap_confirmed:
            qualifying = "needs_review"
        elif link["gap"] == "more_than_90_days":
            qualifying = "no"
        elif anchor_completed == "yes" and later_completed == "yes" and same_customer == "yes":
            # Whether a refund voids the booking depends on the refund, which a
            # public post rarely makes clear. A person decides.
            qualifying = "needs_review" if refund_received else "yes"
        else:
            qualifying = "unknown"
        link["derived"] = {
            "gap_basis": basis,
            "anchor_completed": anchor_completed,
            "later_completed": later_completed,
            "same_customer_booked": same_customer,
            "later_is_redo_or_refund": ("redo or warranty visit" if later_excluded else
                                        "refund received" if refund_received else "not stated"),
            "qualifying_return": qualifying,
        }
        links.append(link)
    result["repeat_links"] = links

    non_returns = []
    for nr in result["non_returns"]:
        a = nr["anchor_index"]
        if not 0 <= a < len(occs):
            problems.append("non_return: index out of range, dropped")
            continue
        span = find_span(text, nr["statement_quote"])
        if span is None:
            problems.append("non_return: statement quote not in text, dropped")
            continue
        nr["statement_quote"] = span
        statement_ok = bool(ABSENCE_RE.search(span))
        if not statement_ok:
            problems.append(
                "non_return: quoted words do not clearly say that no booking was made, "
                "held for review")
        pm = find_match(text, nr["period_quote"])
        nr["period_quote"] = text[pm.start():pm.end()] if pm else ""
        rng = duration_range(
            nr["period_quote"], text[max(0, pm.start() - 30):pm.start()],
            text[pm.end():pm.end() + 12]) if pm else None
        if rng is not None:
            lo, hi = rng
            computed = ("at_least_90_days" if lo >= 90 else
                        "less_than_90_days" if hi < 90 else "unknown")
            if nr["period"] != computed:
                problems.append(
                    f"non_return: model said '{nr['period']}' but the stated period "
                    f"means '{computed}', corrected")
            nr["period"], basis = computed, "computed_from_stated_duration"
        elif nr["period"] != "unknown" and TIME_RE.search(nr["period_quote"]):
            basis = "model_extracted_needs_review"
        else:
            if nr["period"] != "unknown":
                problems.append("non_return: period not supported by words that state time, set to unknown")
            nr["period"], basis = "unknown", "none"
        nr["reasons"] = check_reasons("non_return", nr["reasons"])
        if nr["period"] != "at_least_90_days" or uc_job_done(a) != "yes":
            lapse = "unknown"
        elif statement_ok and basis.startswith("computed"):
            lapse = "yes"
        else:
            lapse = "needs_review"
        nr["derived"] = {
            "statement_basis": "matches_absence_wording" if statement_ok else "model_extracted_needs_review",
            "period_basis": basis,
            "lapse_established": lapse,
        }
        non_returns.append(nr)
    result["non_returns"] = non_returns
    return problems


def tag_item(text: str, context: str = "", client=None, model: str = None
             ) -> Tuple[Dict[str, Any], List[str], Dict[str, int]]:
    """Returns (finalized result, problems, token usage).

    `context` is optional: the thread title or the post the item replies to.
    """
    if client is None:
        from openai import OpenAI
        client = OpenAI()
    model = model or os.environ.get("OPENAI_MODEL")
    if not model:
        raise RuntimeError("Set OPENAI_MODEL to a model that supports structured outputs.")

    context = (context or "").strip()
    user = ""
    if context:
        user += ("CONTEXT (written by someone else; use only to interpret the item):\n"
                 f"{context}\n\n")
    user += f"ITEM (the author's own words):\n{text}"
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
    parse = getattr(client.chat.completions, "parse", None) or client.beta.chat.completions.parse
    completion = parse(model=model, messages=messages, response_format=TagResult)
    parsed = completion.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("Model returned no parsed result (possible refusal).")

    result = parsed.model_dump()
    problems = finalize(text, result, context)
    usage = {
        "input_tokens": completion.usage.prompt_tokens,
        "output_tokens": completion.usage.completion_tokens,
    }
    return result, problems, usage
