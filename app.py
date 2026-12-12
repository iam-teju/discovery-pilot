"""Pilot screen: paste one item, see the occasion records and their evidence."""
import os

import streamlit as st

MAX_CHARS = 3000
RETURN_WORDING = {
    "yes": "reported return within 90 days, no exclusion mentioned",
    "no": "does not count as a return",
    "unknown": "unknown",
    "needs_review": "not confirmed: timing was read by the model, needs human review",
}
MAX_RUNS_PER_SESSION = 20

st.set_page_config(page_title="Home services discovery engine", layout="wide")
st.title("Home services discovery engine (pilot)")
st.write(
    "Paste a public review, post or comment about home services. The engine "
    "splits it into occasions, labels each one, and shows the exact words "
    "behind every label. When the text does not say, the label is 'unknown'."
)

# On Streamlit Cloud the key and model come from the app's secrets. On your own
# machine there is no secrets file, so the environment variables are used.
try:
    for key in ("OPENAI_API_KEY", "OPENAI_MODEL"):
        if key in st.secrets:
            os.environ[key] = st.secrets[key]
except Exception:
    pass

missing = [k for k in ("OPENAI_API_KEY", "OPENAI_MODEL") if not os.environ.get(k)]
if missing:
    st.error("Not set: " + ", ".join(missing) + ". Set them in the terminal before "
             "starting the app, or add them to the app's secrets.")
    st.stop()

from tagger import tag_item  # noqa: E402  (after secrets are loaded)

st.session_state.setdefault("runs", 0)
text = st.text_area("Item text", height=160, max_chars=MAX_CHARS,
                    placeholder="Example: Great AC service.")
context = st.text_area(
    "Thread context (optional)", height=80, max_chars=1000,
    placeholder="If the item is a reply, paste the thread title or the post it replies to.",
    help="Used only to interpret the item. Every label must still be supported "
         "by the item's own words.")

if st.button("Analyse", type="primary"):
    if not text.strip():
        st.warning("Paste some text first.")
    elif st.session_state["runs"] >= MAX_RUNS_PER_SESSION:
        st.error("Session limit reached. Reload the page to continue.")
    else:
        st.session_state["runs"] += 1
        try:
            with st.spinner("Tagging"):
                result, problems, usage = tag_item(text, context)
        except Exception as e:
            st.error(f"Could not analyse this item: {e}")
            st.stop()

        st.subheader("Item")
        c1, c2, c3 = st.columns(3)
        c1.metric("Relevance", result["relevance"])
        c2.metric("Stated intent", result["intent"]["value"])
        c3.metric("Reported use", result["reported_use"]["value"])
        for name in ("intent", "reported_use"):
            if result[name]["quote"]:
                st.caption(f"{name}: \"{result[name]['quote']}\"")

        st.subheader(f"Occasions found: {len(result['occasions'])}")
        fields = ["category", "stage", "trigger", "uc_considered", "uc_attempted",
                  "handled_by", "job_result", "who_booked", "outcome", "eligibility"]
        for i, occ in enumerate(result["occasions"]):
            kind = ("specific occasion" if occ["specificity"] == "specific_occasion"
                    else "general statement, not a specific booking")
            with st.expander(f"Occasion {i} ({kind}): {occ['summary']}", expanded=True):
                st.table([{"field": f, "label": occ[f]["value"],
                           "supporting words from the item": occ[f]["quote"],
                           "thread context used": occ[f]["context_quote"]} for f in fields])
                if occ["reasons"]:
                    st.write("Stated reasons")
                    st.table([{"about": r["about_option"], "for or against": r["direction"],
                               "theme": r["theme"], "customer's words": r["customer_words"]}
                              for r in occ["reasons"]])
                else:
                    st.caption("No reason stated for how this need was handled.")
                if occ["feedback"]:
                    st.write("What the customer liked or disliked")
                    st.table([{"": f["polarity"], "customer's words": f["customer_words"]}
                              for f in occ["feedback"]])

        if result["services_used"]:
            st.subheader("Services the author says they use")
            st.caption("Mentioned in general, with no specific booking described.")
            st.table([{"service": s["category"], "customer's words": s["customer_words"]}
                      for s in result["services_used"]])
        if result["general_feedback"]:
            st.subheader("General likes and dislikes")
            st.table([{"": f["polarity"], "customer's words": f["customer_words"]}
                      for f in result["general_feedback"]])

        st.subheader("What happened after a booking")
        st.caption(
            "A gap between two bookings is recorded separately from whether the "
            "later booking counts as a return. A return needs a completed later "
            "booking, made by the same customer, that is not a redo or refund.")
        if result["repeat_links"]:
            st.write("Two Urban Company bookings described")
            st.table([{
                "anchor occasion": l["anchor_index"],
                "later occasion": l["later_index"],
                "gap": l["gap"],
                "timing words": " / ".join(q for q in (
                    l["timing_quote"], l["anchor_date_quote"], l["later_date_quote"]) if q),
                "how the gap was decided": l["derived"]["gap_basis"],
                "later job done": l["derived"]["later_completed"],
                "same customer booked": l["derived"]["same_customer_booked"],
                "redo or refund": l["derived"]["later_is_redo_or_refund"],
                "conclusion": RETURN_WORDING[l["derived"]["qualifying_return"]],
            } for l in result["repeat_links"]])
        if result["non_returns"]:
            st.write("Author says no further booking followed")
            st.table([{
                "anchor occasion": n["anchor_index"],
                "author's words": n["statement_quote"],
                "stated period": n["period"],
                "period words": n["period_quote"],
                "how the period was decided": n["derived"]["period_basis"],
                "90-day lapse established": n["derived"]["lapse_established"],
                "stated reasons": "; ".join(
                    f"{x['theme']}: {x['customer_words']}" for x in n["reasons"]) or "none stated",
            } for n in result["non_returns"]])
        if not result["repeat_links"] and not result["non_returns"]:
            st.write("The text does not say what happened after a booking. 90-day status: unknown.")

        if problems:
            st.subheader("Labels removed by the validator")
            for p in problems:
                st.write(f"- {p}")

        st.caption(f"Tokens: {usage['input_tokens']} in, {usage['output_tokens']} out")
