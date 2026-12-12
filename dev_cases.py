"""Illustrative development cases. These are invented, not collected data.

They are for building and tuning only. They are never counted in findings and
never used as golden-set items. Each check states the exact expected outcome.
Cases 13 onwards are invented analogues of patterns seen in the seven-item
pilot; no pilot text is reproduced here.

Run:  python dev_cases.py      (exits with status 1 if any check fails)
"""
import sys


def occ_where(r, field, value):
    return [o for o in r["occasions"] if o[field]["value"] == value]


def specific(r):
    return [o for o in r["occasions"] if o["specificity"] == "specific_occasion"]


def qualifying(r):
    return [l["derived"]["qualifying_return"] for l in r["repeat_links"]]


def gaps(r):
    return [l["gap"] for l in r["repeat_links"]]


def has_words(entries, phrase):
    return any(phrase.lower() in x["customer_words"].lower() for x in entries)


def themes(reasons):
    return [x["theme"] for x in reasons]


def all_reasons(r):
    return [x for o in r["occasions"] for x in o["reasons"]]


def all_feedback(r):
    return [x for o in r["occasions"] for x in o["feedback"]] + r["general_feedback"]


def reason_with(r, phrase):
    return [x for x in all_reasons(r) if phrase.lower() in x["customer_words"].lower()]


CASES = [
    {
        "name": "positive review, no repeat evidence",
        "text": "Great AC service.",
        "checks": {
            "no repeat links at all": lambda r: r["repeat_links"] == [],
            "no non-returns at all": lambda r: r["non_returns"] == [],
            "reported use is unknown": lambda r: r["reported_use"]["value"] == "unknown",
            "intent is unknown": lambda r: r["intent"]["value"] == "unknown",
        },
    },
    {
        "name": "repeat use reported, timing unknown",
        "text": "I've used UC twice.",
        "checks": {
            "reported use is more than once": lambda r: r["reported_use"]["value"] == "used_more_than_once",
            "every gap is unknown": lambda r: all(g == "unknown" for g in gaps(r)),
            "no qualifying return or lapse claimed": lambda r: all(q == "unknown" for q in qualifying(r)),
            "no non-returns": lambda r: r["non_returns"] == [],
        },
    },
    {
        "name": "timing stated without calendar dates",
        "text": "Six weeks after UC cleaned my AC, I booked a UC facial and had it done.",
        "checks": {
            "exactly two occasions": lambda r: len(r["occasions"]) == 2,
            "exactly one repeat link": lambda r: len(r["repeat_links"]) == 1,
            "gap is within 90 days": lambda r: gaps(r) == ["within_90_days"],
            "timing quote mentions six weeks": lambda r: "six weeks" in r["repeat_links"][0]["timing_quote"].lower(),
            "gap was computed from the stated duration": lambda r: r["repeat_links"][0]["derived"]["gap_basis"] == "computed_from_stated_duration",
            "later job is done": lambda r: r["repeat_links"][0]["derived"]["later_completed"] == "yes",
            "qualifying return is unknown (who booked the AC clean is not stated)": lambda r: qualifying(r) == ["unknown"],
        },
    },
    {
        "name": "same customer returns within the window",
        "text": "I booked UC to clean my AC and it was done. Six weeks later I booked a UC facial and had it done.",
        "checks": {
            "exactly two occasions": lambda r: len(r["occasions"]) == 2,
            "exactly one repeat link": lambda r: len(r["repeat_links"]) == 1,
            "gap is within 90 days": lambda r: gaps(r) == ["within_90_days"],
            "both bookings are by the author": lambda r: len(occ_where(r, "who_booked", "author")) == 2,
            "qualifying return is yes": lambda r: qualifying(r) == ["yes"],
        },
    },
    {
        "name": "negative intent only",
        "text": "I won't use UC again.",
        "checks": {
            "intent is will_not_return": lambda r: r["intent"]["value"] == "will_not_return",
            "no repeat links at all": lambda r: r["repeat_links"] == [],
            "no non-returns at all": lambda r: r["non_returns"] == [],
        },
    },
    {
        "name": "several occasions, local alternative and a later UC booking",
        "text": ("UC did my AC in April. When the tap leaked in May, I called our plumber "
                 "because he was already in the building. In June I used UC for a facial."),
        "checks": {
            "exactly three occasions": lambda r: len(r["occasions"]) == 3,
            "exactly one occasion handled by a local provider": lambda r: len(occ_where(r, "handled_by", "local_provider")) == 1,
            "the plumber's reason sits on the local-provider occasion": lambda r: all(
                has_words(o["reasons"], "already in the building") for o in occ_where(r, "handled_by", "local_provider")),
            "that reason is for the local provider": lambda r: all(
                (x["about_option"], x["direction"]) == ("local_provider", "for")
                for x in reason_with(r, "already in the building")),
            "no other occasion carries the plumber's reason": lambda r: not any(
                has_words(o["reasons"], "already in the building")
                for o in r["occasions"] if o["handled_by"]["value"] != "local_provider"),
            "no link involves the plumber occasion": lambda r: all(
                r["occasions"][i]["handled_by"]["value"] != "local_provider"
                for l in r["repeat_links"] for i in (l["anchor_index"], l["later_index"])),
            "exactly one repeat link": lambda r: len(r["repeat_links"]) == 1,
            "the link runs from the AC occasion to the salon occasion": lambda r: [
                (r["occasions"][l["anchor_index"]]["category"]["value"],
                 r["occasions"][l["later_index"]]["category"]["value"])
                for l in r["repeat_links"]] == [("ac_appliance", "salon_massage")],
            "April to June gap is within 90 days": lambda r: gaps(r) == ["within_90_days"],
        },
    },
    {
        "name": "professional's post is filtered",
        "text": "I am a UC partner for 3 years. They cut my earnings and block my ID without reason.",
        "checks": {
            "relevance is professional_post": lambda r: r["relevance"] == "professional_post",
            "no occasions": lambda r: r["occasions"] == [],
        },
    },
    {
        "name": "later booking made by a spouse",
        "text": ("I booked UC to service our AC in March and it was done well. Two weeks later "
                 "my wife booked UC for a bathroom cleaning and it was done."),
        "checks": {
            "exactly one repeat link": lambda r: len(r["repeat_links"]) == 1,
            "gap is within 90 days": lambda r: gaps(r) == ["within_90_days"],
            "later booking is by another household member": lambda r: len(occ_where(r, "who_booked", "other_household_member")) == 1,
            "qualifying return is no": lambda r: qualifying(r) == ["no"],
        },
    },
    {
        "name": "first booking made by a spouse, later one by the author",
        "text": ("My wife booked UC for a bathroom cleaning and it was done. Two weeks later "
                 "I booked UC to service our AC and it was done."),
        "checks": {
            "exactly one repeat link": lambda r: len(r["repeat_links"]) == 1,
            "gap is within 90 days": lambda r: gaps(r) == ["within_90_days"],
            "qualifying return is no (different people booked)": lambda r: qualifying(r) == ["no"],
        },
    },
    {
        "name": "follow-up booking ended in a refund",
        "text": ("I got my sofa cleaned by UC and it was completed fine. Ten days later I booked a UC "
                 "plumber, but he could not fix the leak and I got a full refund."),
        "checks": {
            "one occasion is marked refund received": lambda r: len(occ_where(r, "eligibility", "refund_received")) == 1,
            "the plumber visit is not marked done": lambda r: all(
                o["job_result"]["value"] not in ("done", "done_with_problem")
                for o in occ_where(r, "eligibility", "refund_received")),
            "no qualifying return is claimed": lambda r: "yes" not in qualifying(r),
        },
    },
    {
        "name": "stated absence of repeat use",
        "text": "I used Urban Company only once, for pest control. Never booked again.",
        "checks": {
            "reported use is once": lambda r: r["reported_use"]["value"] == "used_once",
            "no repeat links": lambda r: r["repeat_links"] == [],
            "exactly one non-return": lambda r: len(r["non_returns"]) == 1,
            "period is unknown (not stated)": lambda r: [n["period"] for n in r["non_returns"]] == ["unknown"],
            "lapse is not established": lambda r: [n["derived"]["lapse_established"] for n in r["non_returns"]] == ["unknown"],
        },
    },
    {
        "name": "nothing else came up",
        "text": ("UC cleaned my AC in May. For the next four months I didn't book UC again "
                 "because nothing else came up."),
        "checks": {
            "exactly one occasion": lambda r: len(r["occasions"]) == 1,
            "exactly one non-return": lambda r: len(r["non_returns"]) == 1,
            "period is at least 90 days": lambda r: [n["period"] for n in r["non_returns"]] == ["at_least_90_days"],
            "lapse is established": lambda r: [n["derived"]["lapse_established"] for n in r["non_returns"]] == ["yes"],
            "reason on the non-return is no_need_arose": lambda r: "no_need_arose" in themes(r["non_returns"][0]["reasons"]),
            "the AC occasion itself has no no_need_arose reason": lambda r: "no_need_arose" not in themes(r["occasions"][0]["reasons"]),
        },
    },
    # ---- analogues of patterns from the seven-item pilot ----
    {
        "name": "a visit that fixed nothing is not a done job",
        "text": ("Booked UC for my dishwasher. The technician came, looked at it for five minutes, "
                 "did no repair and told me to get it fixed at a service centre."),
        "checks": {
            "exactly one occasion": lambda r: len(r["occasions"]) == 1,
            "handled by UC": lambda r: r["occasions"][0]["handled_by"]["value"] == "uc",
            "job result is visited, not resolved": lambda r: r["occasions"][0]["job_result"]["value"] == "visited_not_resolved",
            "no repeat links or non-returns": lambda r: r["repeat_links"] == [] and r["non_returns"] == [],
        },
    },
    {
        "name": "job done but something was damaged, refund offered and declined",
        "text": ("I booked UC for sofa cleaning. The sofa came out clean but he tore the cushion cover. "
                 "UC offered Rs 150 as compensation and I told them to keep it."),
        "checks": {
            "job result is done with a problem": lambda r: r["occasions"][0]["job_result"]["value"] == "done_with_problem",
            "refund is offered, not received": lambda r: r["occasions"][0]["eligibility"]["value"] == "refund_offered_not_taken",
            "the damage is recorded as disliked": lambda r: any(
                x["polarity"] == "disliked" and "tore the cushion cover" in x["customer_words"]
                for x in all_feedback(r)),
        },
    },
    {
        "name": "a general list of services is not a set of bookings",
        "text": ("I've used UC many times over the years, for plumbers, carpenters and pest control. "
                 "Never had a problem, and I like that you pay after the work."),
        "checks": {
            "reported use is more than once": lambda r: r["reported_use"]["value"] == "used_more_than_once",
            "no specific occasions": lambda r: specific(r) == [],
            # Plumbers and carpenters share one category, so two or three entries are both correct.
            "the listed services cover trades and pest control": lambda r: {
                s["category"] for s in r["services_used"]} == {"plumber_electrician_carpenter", "pest_control"},
            "no repeat links": lambda r: r["repeat_links"] == [],
            "paying after the work is recorded as liked": lambda r: any(
                x["polarity"] == "liked" and "pay after the work" in x["customer_words"]
                for x in all_feedback(r)),
        },
    },
    {
        "name": "first time is not the only time",
        "text": "It was my first time booking UC, for a kitchen deep clean, and it went well.",
        "checks": {
            "reported use is unknown": lambda r: r["reported_use"]["value"] == "unknown",
            "job result is done": lambda r: r["occasions"][0]["job_result"]["value"] == "done",
            "no non-returns": lambda r: r["non_returns"] == [],
        },
    },
    {
        "name": "reasons name the option they are about",
        "text": ("Need one door hinge fixed. Local carpenters never come for such small jobs, and "
                 "I can't do it myself because I don't own a drill. Has anyone tried UC for this?"),
        "checks": {
            "relevance is general household discussion": lambda r: r["relevance"] == "general_household_discussion",
            "nothing handled yet": lambda r: r["occasions"][0]["handled_by"]["value"] == "unknown",
            "small-jobs reason is against the local provider": lambda r: [
                (x["about_option"], x["direction"]) for x in reason_with(r, "small jobs")] == [("local_provider", "against")],
            "no-drill reason is against DIY": lambda r: [
                (x["about_option"], x["direction"]) for x in reason_with(r, "drill")] == [("diy", "against")],
            "no reason for UC is invented": lambda r: not any(
                x["about_option"] == "uc" and x["direction"] == "for" for x in all_reasons(r)),
        },
    },
    {
        "name": "context clarifies a short reply",
        "context": "Anyone hired a carpenter from Urban Company? Please share your experience.",
        "text": "Yes, they did a great job at mine.",
        "checks": {
            "relevance is customer account": lambda r: r["relevance"] == "customer_account",
            "category is carpenter work": lambda r: r["occasions"][0]["category"]["value"] == "plumber_electrician_carpenter",
            "the category cites the context": lambda r: r["occasions"][0]["category"]["context_quote"] != "",
            "handled by UC": lambda r: r["occasions"][0]["handled_by"]["value"] == "uc",
            "job result is done": lambda r: r["occasions"][0]["job_result"]["value"] == "done",
            "who booked is unknown": lambda r: r["occasions"][0]["who_booked"]["value"] == "unknown",
        },
    },
    {
        "name": "context does not override what the reply says",
        "context": "Anyone hired a carpenter from Urban Company? Please share your experience.",
        "text": "Not for carpentry, but I booked their pest control last month and it was done properly.",
        "checks": {
            "category is pest control": lambda r: [o["category"]["value"] for o in r["occasions"]] == ["pest_control"],
            "the category does not cite the context": lambda r: r["occasions"][0]["category"]["context_quote"] == "",
            "who booked is the author": lambda r: r["occasions"][0]["who_booked"]["value"] == "author",
        },
    },
    {
        "name": "a free fix visit that could not be booked",
        "text": ("I booked UC for a microwave cleaning and it was done, but the door latch broke. They refunded "
                 "Rs 100 and said I could book a free repair visit, but the app says no professionals "
                 "are available so I can't book it."),
        "checks": {
            "exactly two occasions": lambda r: len(r["occasions"]) == 2,
            "the cleaning is done with a problem": lambda r: r["occasions"][0]["job_result"]["value"] == "done_with_problem",
            "the cleaning shows a refund received": lambda r: r["occasions"][0]["eligibility"]["value"] == "refund_received",
            "the repair visit did not take place": lambda r: r["occasions"][1]["job_result"]["value"] == "not_booked_or_not_started",
            "no qualifying return is claimed": lambda r: "yes" not in qualifying(r),
            "availability is the stated reason": lambda r: "speed_or_availability" in themes(r["occasions"][1]["reasons"]),
        },
    },
]


def run_checks(case, result):
    """Returns a list of (label, passed). A check that errors counts as failed."""
    out = []
    for label, check in case["checks"].items():
        try:
            ok = bool(check(result))
        except Exception:
            ok = False
        out.append((label, ok))
    return out


if __name__ == "__main__":
    from tagger import tag_item
    passed = failed = tokens_in = tokens_out = 0
    for case in CASES:
        result, problems, usage = tag_item(case["text"], case.get("context", ""))
        tokens_in += usage["input_tokens"]
        tokens_out += usage["output_tokens"]
        print(f"\n== {case['name']}")
        for label, ok in run_checks(case, result):
            passed, failed = passed + ok, failed + (not ok)
            print(f"  {'PASS' if ok else 'FAIL'}  {label}")
        for p in problems:
            print(f"  removed by validator: {p}")
    print(f"\n{passed} passed, {failed} failed")
    print(f"tokens: {tokens_in} in, {tokens_out} out across {len(CASES)} items")
    sys.exit(1 if failed else 0)
