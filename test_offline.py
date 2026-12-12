"""Offline tests: no API key needed.

They feed deliberately wrong model results to the validator and to the
development checks, and confirm the wrong results are caught.

Run:  python test_offline.py      (exits with status 1 if any test fails)
"""
import copy
import sys

from dev_cases import CASES, run_checks
from schema import TagResult
from tagger import duration_range, finalize, find_span, month_gap_range, window_from_range

U = {"value": "unknown", "quote": "", "context_quote": ""}


def c(value, quote, context_quote=""):
    return {"value": value, "quote": quote, "context_quote": context_quote}


def uc_done(quote, result="done"):
    """UC handled the need and the job was done, both supported by `quote`."""
    return {"handled_by": c("uc", quote), "job_result": c(result, quote)}


def reason(theme, words, option="unknown", direction="against"):
    return {"theme": theme, "about_option": option, "direction": direction,
            "customer_words": words}


def occ(summary="x", **fields):
    o = {"summary": summary,
         "specificity": fields.get("specificity", "specific_occasion")}
    for f in ("category", "stage", "trigger", "uc_considered", "uc_attempted",
              "handled_by", "job_result", "who_booked", "outcome", "eligibility"):
        o[f] = copy.deepcopy(fields.get(f, U))
    o["reasons"] = fields.get("reasons", [])
    o["feedback"] = fields.get("feedback", [])
    return o


def item(occasions=(), links=(), non_returns=(), intent=U, reported_use=U,
         relevance="customer_account", services_used=(), general_feedback=()):
    r = {"relevance": relevance, "occasions": list(occasions),
         "services_used": list(services_used), "general_feedback": list(general_feedback),
         "repeat_links": list(links), "non_returns": list(non_returns),
         "intent": copy.deepcopy(intent), "reported_use": copy.deepcopy(reported_use),
         "city": "unknown", "household": "unknown", "found_uc_via": "unknown"}
    TagResult.model_validate(r)  # the wrong result is still schema-valid
    return r


def link(a, b, gap, quote, anchor_date="", later_date=""):
    return {"anchor_index": a, "later_index": b, "gap": gap, "timing_quote": quote,
            "anchor_date_quote": anchor_date, "later_date_quote": later_date}


def case(name):
    return next(x for x in CASES if x["name"].startswith(name))


def any_failed(case_, result):
    return any(not ok for _, ok in run_checks(case_, result))


TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


@test
def one_booking_cannot_be_its_own_repeat():
    text = "I booked one AC service."
    r = item([occ(**uc_done("booked one AC service"))],
             [link(0, 0, "within_90_days", "AC")])
    problems = finalize(text, r)
    assert r["repeat_links"] == [], r["repeat_links"]
    assert any("same occasion" in p for p in problems)


@test
def timing_quote_must_state_time():
    text = "I booked an AC service. I booked a facial."
    r = item([occ(**uc_done("booked an AC service"), who_booked=c("author", "I booked")),
              occ(**uc_done("booked a facial"), who_booked=c("author", "I booked"))],
             [link(0, 1, "within_90_days", "AC")])
    finalize(text, r)
    assert r["repeat_links"][0]["gap"] == "unknown"
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "unknown"


@test
def displayed_quote_is_the_original_span():
    assert find_span("I booked one AC service.", "ONE   AC") == "one AC"
    assert find_span("I booked one AC service.", "two AC") is None
    r = item([occ(category=c("ac_appliance", "ONE   AC"))])
    finalize("I booked one AC service.", r)
    assert r["occasions"][0]["category"]["quote"] == "one AC"


@test
def real_quote_cannot_carry_an_unquoted_label():
    r = item([occ(outcome=c("satisfied", ""))])
    finalize("I called our plumber.", r)
    assert r["occasions"][0]["outcome"]["value"] == "unknown"


@test
def link_to_a_non_uc_occasion_is_dropped():
    text = "UC did my AC. A week later I called our plumber."
    r = item([occ(**uc_done("UC did my AC")),
              occ(handled_by=c("local_provider", "called our plumber"))],
             [link(0, 1, "within_90_days", "A week later")])
    finalize(text, r)
    assert r["repeat_links"] == []


@test
def spouse_booking_is_not_a_qualifying_return():
    text = "I booked UC and UC did my AC. Two weeks later my wife booked UC for cleaning and it was done."
    r = item([occ(**uc_done("UC did my AC"), who_booked=c("author", "I booked")),
              occ(**uc_done("it was done"),
                  who_booked=c("other_household_member", "my wife booked"))],
             [link(0, 1, "within_90_days", "Two weeks later")])
    finalize(text, r)
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "no"


@test
def redo_visit_is_not_a_qualifying_return():
    text = "UC cleaned my sofa. Ten days later I booked a UC plumber and it was done but I got a full refund."
    r = item([occ(**uc_done("UC cleaned my sofa")),
              occ(**uc_done("it was done"), who_booked=c("author", "I booked"),
                  eligibility=c("redo_or_warranty", "got a full refund"))],
             [link(0, 1, "within_90_days", "Ten days later")])
    finalize(text, r)
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "no"


@test
def correct_return_is_recognised():
    text = "I booked UC to clean my AC and it was done. Six weeks later I booked a UC facial and had it done."
    r = item([occ(**uc_done("it was done"), who_booked=c("author", "I booked UC")),
              occ(**uc_done("had it done"), who_booked=c("author", "I booked a UC facial"))],
             [link(0, 1, "within_90_days", "Six weeks later")])
    finalize(text, r)
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "yes"
    assert not any_failed(case("same customer returns"), r)


@test
def unstated_anchor_booker_keeps_return_unknown():
    text = "Six weeks after UC cleaned my AC, I booked a UC facial and had it done."
    r = item([occ(**uc_done("UC cleaned my AC")),
              occ(**uc_done("had it done"), who_booked=c("author", "I booked"))],
             [link(0, 1, "within_90_days", "Six weeks after")])
    finalize(text, r)
    d = r["repeat_links"][0]["derived"]
    assert d["same_customer_booked"] == "unknown" and d["qualifying_return"] == "unknown"
    assert not any_failed(case("timing stated"), r)


@test
def reversed_spouse_is_not_a_qualifying_return():
    text = "My wife booked UC for cleaning and it was done. Two weeks later I booked UC for the AC and it got done."
    r = item([occ(**uc_done("it was done"),
                  who_booked=c("other_household_member", "My wife booked")),
              occ(**uc_done("it got done"), who_booked=c("author", "I booked"))],
             [link(0, 1, "within_90_days", "Two weeks later")])
    finalize(text, r)
    d = r["repeat_links"][0]["derived"]
    assert d["same_customer_booked"] == "no" and d["qualifying_return"] == "no"


@test
def stated_duration_overrides_a_contradicting_label():
    text = "I booked UC for the AC and it was done. A year later I booked UC for a facial and it got done."
    r = item([occ(**uc_done("it was done"), who_booked=c("author", "I booked UC for the AC")),
              occ(**uc_done("it got done"), who_booked=c("author", "I booked UC for a facial"))],
             [link(0, 1, "within_90_days", "A year later")])
    problems = finalize(text, r)
    assert r["repeat_links"][0]["gap"] == "more_than_90_days"
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "no"
    assert any("corrected" in p for p in problems)


@test
def lapse_needs_words_that_assert_absence():
    text = "UC cleaned my AC. Four months later I booked UC again."
    nr = {"anchor_index": 0, "statement_quote": "I booked UC again",
          "period": "at_least_90_days", "period_quote": "Four months later", "reasons": []}
    r = item([occ(**uc_done("UC cleaned my AC"))], non_returns=[nr])
    problems = finalize(text, r)
    assert r["non_returns"][0]["derived"]["lapse_established"] != "yes"
    assert any("held for review" in p for p in problems)


@test
def april_to_june_is_within_90_days():
    assert month_gap_range("in April", "In June") == (32, 90)
    assert window_from_range(*month_gap_range("in April", "In June")) == "within_90_days"
    assert window_from_range(*month_gap_range("in March", "in May")) == "unknown"   # up to 91 days
    assert window_from_range(*month_gap_range("in April", "in May")) == "within_90_days"
    assert window_from_range(*month_gap_range("in Jan", "in June")) == "more_than_90_days"
    assert window_from_range(*month_gap_range("in November", "in January")) == "unknown"  # up to 91
    assert month_gap_range("in May", "in May") is None
    text = "UC did my AC in April. In June I used UC for a facial."
    r = item([occ(category=c("ac_appliance", "AC"), **uc_done("UC did my AC")),
              occ(category=c("salon_massage", "facial"), **uc_done("used UC for a facial"),
                  who_booked=c("author", "I used UC"))],
             [link(0, 1, "unknown", "", "in April", "In June")])
    finalize(text, r)
    assert r["repeat_links"][0]["gap"] == "within_90_days"
    assert r["repeat_links"][0]["derived"]["gap_basis"] == "computed_from_month_names"


@test
def explicit_durations_are_computed():
    w = lambda s: window_from_range(*duration_range(s))
    assert w("six weeks after") == "within_90_days"
    assert w("90 days later") == "within_90_days"
    assert w("91 days later") == "more_than_90_days"
    assert w("2 months later") == "within_90_days"
    assert w("three months later") == "unknown"       # 88 to 93 days
    assert w("a couple of weeks later") == "within_90_days"
    assert w("A year later") == "more_than_90_days"
    assert w("the next month") == "within_90_days"
    assert duration_range("some time later") is None


@test
def unparsed_timing_is_flagged_for_review():
    text = ("I booked UC for the AC and it was done. A few weeks after that "
            "I booked UC for a facial and it got done.")
    r = item([occ(**uc_done("it was done"), who_booked=c("author", "I booked UC for the AC")),
              occ(**uc_done("it got done"), who_booked=c("author", "I booked UC for a facial"))],
             [link(0, 1, "within_90_days", "A few weeks after that")])
    finalize(text, r)
    assert r["repeat_links"][0]["gap"] == "within_90_days"
    assert r["repeat_links"][0]["derived"]["gap_basis"] == "model_extracted_needs_review"
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "needs_review"


def _two_author_bookings(text, first_quote, second_quote, gap, timing="", d1="", d2=""):
    r = item([occ(**uc_done("it was done"), who_booked=c("author", first_quote)),
              occ(**uc_done("it got done"), who_booked=c("author", second_quote))],
             [link(0, 1, gap, timing, d1, d2)])
    return r, finalize(text, r)


@test
def more_than_90_days_is_outside_the_window():
    text = ("I booked UC for the AC and it was done. More than 90 days later "
            "I booked UC for a facial and it got done.")
    # the model's correct label must survive, even if it quotes only "90 days later"
    for quote in ("More than 90 days later", "90 days later"):
        r, _ = _two_author_bookings(text, "I booked UC for the AC", "I booked UC for a facial",
                                    "more_than_90_days", quote)
        assert r["repeat_links"][0]["gap"] == "more_than_90_days", quote
        assert r["repeat_links"][0]["derived"]["qualifying_return"] == "no"
    r, problems = _two_author_bookings(text, "I booked UC for the AC", "I booked UC for a facial",
                                       "within_90_days", "90 days later")
    assert r["repeat_links"][0]["gap"] == "more_than_90_days"
    assert any("corrected" in p for p in problems)


@test
def qualifiers_change_the_computed_window():
    w = lambda span, before="", after="": (
        None if duration_range(span, before, after) is None
        else window_from_range(*duration_range(span, before, after)))
    assert w("more than 90 days later") == "more_than_90_days"
    assert w("90 days later", before="It was more than ") == "more_than_90_days"
    assert w("over three months later") == "unknown"   # three months can be 89 days
    assert w("over four months later") == "more_than_90_days"
    assert w("at least two months") == "unknown"
    assert w("less than a month later") == "within_90_days"
    assert w("within two weeks") == "within_90_days"
    assert w("almost a year later") is None
    assert w("about three months later") is None
    assert w("2 months or so later") is None
    assert w("4 months or more") == "more_than_90_days"


@test
def explicit_years_are_respected():
    text = ("I booked UC for the AC in April 2025 and it was done. In June 2026 "
            "I booked UC for a facial and it got done.")
    for d1, d2 in (("in April 2025", "In June 2026"), ("in April", "In June")):
        r, _ = _two_author_bookings(text, "I booked UC for the AC", "I booked UC for a facial",
                                    "within_90_days", "", d1, d2)
        assert r["repeat_links"][0]["gap"] == "more_than_90_days", (d1, d2)
        assert r["repeat_links"][0]["derived"]["qualifying_return"] == "no"
    assert month_gap_range("April", "June", 2025, 2025) == (32, 90)
    assert month_gap_range("April", "June", 2025, None) is None
    assert month_gap_range("June", "April", 2025, 2025) is None
    assert window_from_range(*month_gap_range("December", "February", 2025, 2026)) == "within_90_days"


@test
def no_trouble_booking_is_not_a_lapse():
    text = "UC cleaned my AC. Four months later I had no trouble booking UC again."
    nr = {"anchor_index": 0, "statement_quote": "I had no trouble booking UC again",
          "period": "at_least_90_days", "period_quote": "Four months later", "reasons": []}
    r = item([occ(**uc_done("UC cleaned my AC"))], non_returns=[nr])
    finalize(text, r)
    d = r["non_returns"][0]["derived"]
    assert d["lapse_established"] == "needs_review"
    assert d["statement_basis"] == "model_extracted_needs_review"


@test
def no_row_is_both_needs_review_and_confirmed():
    text = ("I booked UC for the AC and it was done. A few weeks after that "
            "I booked UC for a facial and it got done.")
    r, _ = _two_author_bookings(text, "I booked UC for the AC", "I booked UC for a facial",
                                "within_90_days", "A few weeks after that")
    d = r["repeat_links"][0]["derived"]
    assert not (d["gap_basis"].endswith("needs_review") and d["qualifying_return"] in ("yes",))


@test
def non_return_needs_a_statement_and_a_period():
    text = "UC cleaned my AC in May. For the next four months I didn't book UC again because nothing else came up."
    nr = {"anchor_index": 0, "statement_quote": "didn't book UC again",
          "period": "at_least_90_days", "period_quote": "next four months",
          "reasons": [reason("no_need_arose", "nothing else came up", "uc")]}
    r = item([occ(**uc_done("UC cleaned my AC"))], non_returns=[nr])
    finalize(text, r)
    assert r["non_returns"][0]["derived"]["lapse_established"] == "yes"
    assert not any_failed(case("nothing else came up"), r)

    invented = dict(nr, statement_quote="never came back")
    r2 = item([occ(**uc_done("UC cleaned my AC"))], non_returns=[invented])
    finalize(text, r2)
    assert r2["non_returns"] == []


@test
def dev_check_rejects_a_definite_no_on_a_positive_review():
    text = case("positive review")["text"]
    r = item([occ(**uc_done("Great AC service")), occ()],
             [link(0, 1, "more_than_90_days", "")])
    r["repeat_links"][0]["derived"] = {"qualifying_return": "no", "gap_basis": "none"}
    assert any_failed(case("positive review"), r)


@test
def dev_check_rejects_a_definite_yes_on_negative_intent():
    r = item([occ(), occ()], [link(0, 1, "within_90_days", "")],
             intent=c("will_not_return", "I won't use UC again"))
    r["repeat_links"][0]["derived"] = {"qualifying_return": "yes", "gap_basis": "none"}
    assert any_failed(case("negative intent"), r)


@test
def dev_check_rejects_a_reason_attached_to_the_wrong_occasion():
    plumber_reason = [reason("familiar_provider", "he was already in the building", "local_provider", "for")]
    r = item([occ(**uc_done("UC did my AC")),
              occ(handled_by=c("local_provider", "I called our plumber")),
              occ(**uc_done("used UC for a facial"), reasons=plumber_reason)])
    assert any_failed(case("several occasions"), r)


@test
def a_correct_multi_occasion_result_passes_its_dev_checks():
    """Guards against dev checks that fail for the wrong reason (for example
    a renamed field), which would make the 'rejects' tests pass vacuously."""
    text = case("several occasions")["text"]
    r = item([occ(category=c("ac_appliance", "AC"), **uc_done("UC did my AC")),
              occ(category=c("plumber_electrician_carpenter", "our plumber"),
                  handled_by=c("local_provider", "I called our plumber"),
                  reasons=[reason("familiar_provider", "he was already in the building",
                                  "local_provider", "for")]),
              occ(category=c("salon_massage", "facial"), **uc_done("I used UC for a facial"),
                  who_booked=c("author", "I used UC"))],
             [link(0, 2, "unknown", "", "in April", "In June")])
    finalize(text, r)
    failed = [label for label, ok in run_checks(case("several occasions"), r) if not ok]
    assert failed == [], failed


# ---- version 5: lessons from the seven-item pilot ----

@test
def refund_received_is_held_for_review_not_confirmed():
    text = ("I booked UC for sofa cleaning and it was done. Ten days later I booked UC for the AC, "
            "it got done, and they gave me a refund of 100.")
    r = item([occ(**uc_done("it was done"), who_booked=c("author", "I booked UC for sofa cleaning")),
              occ(**uc_done("it got done"), who_booked=c("author", "I booked UC for the AC"),
                  eligibility=c("refund_received", "gave me a refund of 100"))],
             [link(0, 1, "within_90_days", "Ten days later")])
    finalize(text, r)
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "needs_review"


@test
def refund_offered_not_taken_does_not_block_a_return():
    text = ("I booked UC for sofa cleaning and it was done. Ten days later I booked UC for the AC, "
            "it got done. They offered a refund but I told them to keep it.")
    r = item([occ(**uc_done("it was done"), who_booked=c("author", "I booked UC for sofa cleaning")),
              occ(**uc_done("it got done"), who_booked=c("author", "I booked UC for the AC"),
                  eligibility=c("refund_offered_not_taken", "I told them to keep it"))],
             [link(0, 1, "within_90_days", "Ten days later")])
    finalize(text, r)
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "yes"


@test
def a_visit_that_fixed_nothing_is_not_a_completed_job():
    text = ("I booked UC for my washing machine and the technician did no repair work. "
            "Two weeks later I booked UC for a facial and it was done.")
    r = item([occ(handled_by=c("uc", "I booked UC for my washing machine"),
                  job_result=c("visited_not_resolved", "did no repair work"),
                  who_booked=c("author", "I booked UC for my washing machine")),
              occ(**uc_done("it was done"), who_booked=c("author", "I booked UC for a facial"))],
             [link(0, 1, "within_90_days", "Two weeks later")])
    finalize(text, r)
    d = r["repeat_links"][0]["derived"]
    assert d["anchor_completed"] == "unknown" and d["qualifying_return"] == "unknown"


@test
def done_with_a_problem_still_counts_as_done():
    text = ("I booked UC bathroom cleaning, he cleaned ok but broke a tile. "
            "A month later I booked UC for the AC and it was done.")
    r = item([occ(handled_by=c("uc", "I booked UC bathroom cleaning"),
                  job_result=c("done_with_problem", "he cleaned ok but broke a tile"),
                  who_booked=c("author", "I booked UC bathroom cleaning")),
              occ(**uc_done("it was done"), who_booked=c("author", "I booked UC for the AC"))],
             [link(0, 1, "within_90_days", "A month later")])
    finalize(text, r)
    assert r["repeat_links"][0]["derived"]["qualifying_return"] == "yes"


@test
def general_statements_cannot_form_a_repeat():
    text = "I have used UC plumbers and cleaners many times, a few weeks apart, never a bad experience."
    general = dict(specificity="general_statement", who_booked=c("author", "I have used"))
    r = item([occ(**uc_done("I have used UC plumbers"), **general),
              occ(**uc_done("cleaners many times"), **general)],
             [link(0, 1, "within_90_days", "a few weeks apart")],
             services_used=[{"category": "plumber_electrician_carpenter", "customer_words": "UC plumbers"},
                            {"category": "cleaning", "customer_words": "cleaners"},
                            {"category": "painting", "customer_words": "painters"}])
    problems = finalize(text, r)
    assert r["repeat_links"] == []
    assert any("general statement" in p for p in problems)
    assert [s["category"] for s in r["services_used"]] == ["plumber_electrician_carpenter", "cleaning"]


@test
def context_can_interpret_but_cannot_be_the_evidence():
    context = "Do not book urban company bathroom cleaning"
    text = "They did a great job at mine."
    # Supported: the reply's own words, with the context cited as what clarified them.
    r = item([occ(category=c("cleaning", "They did a great job at mine", "bathroom cleaning"),
                  job_result=c("done", "They did a great job"))])
    finalize(text, r, context)
    cat = r["occasions"][0]["category"]
    assert cat["value"] == "cleaning" and cat["context_quote"] == "bathroom cleaning"
    # Not supported: a label whose only quote comes from the context.
    r2 = item([occ(category=c("cleaning", "bathroom cleaning", "bathroom cleaning"))])
    problems = finalize(text, r2, context)
    assert r2["occasions"][0]["category"]["value"] == "unknown"
    assert any("not supported by a quote in the item" in p for p in problems)
    # A context quote that is not in the context is removed, the label stays.
    r3 = item([occ(category=c("cleaning", "They did a great job at mine", "kitchen deep clean"))])
    finalize(text, r3, context)
    assert r3["occasions"][0]["category"] == c("cleaning", "They did a great job at mine", "")


@test
def feedback_and_reasons_must_quote_the_item():
    text = "Local electricians don't have time for small works. The UC guys were very professional."
    r = item([occ(reasons=[reason("speed_or_availability", "don't have time for small works", "local_provider"),
                           reason("price", "too expensive", "uc")],
                  feedback=[{"polarity": "liked", "customer_words": "very professional"},
                            {"polarity": "liked", "customer_words": "always on time"}])],
             general_feedback=[{"polarity": "disliked", "customer_words": "no accountability"}])
    finalize(text, r)
    assert [x["customer_words"] for x in r["occasions"][0]["reasons"]] == ["don't have time for small works"]
    assert [x["customer_words"] for x in r["occasions"][0]["feedback"]] == ["very professional"]
    assert r["general_feedback"] == []


if __name__ == "__main__":
    failed = 0
    for fn in TESTS:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL  {fn.__name__}: {type(e).__name__} {e}")
    print(f"\n{len(TESTS) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
