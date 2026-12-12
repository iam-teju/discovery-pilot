"""Tagging schema for the discovery engine pilot (version 5).

One source item (a review, post or comment) yields zero, one or several
occasions. Every claim carries its own supporting quote from the item. Every
field has an "unknown" value, and "unknown" is the correct answer when the
text is silent.

Changes in version 5, from the seven-item pilot:
  - a claim can also cite the thread context that was used to interpret it
  - "how it ended" is split into who handled the need and what happened to the job
  - a general statement of use is kept apart from a specific occasion
  - what the customer liked or disliked has its own place
  - each reason names the option it is about and whether it is for or against
  - a refund offered is kept apart from a refund received
"""
from typing import List, Literal

from pydantic import BaseModel, create_model


def claim(name: str, values: List[str]):
    """A labelled value, the item's words that support it, and optionally the
    words from the thread context that were needed to interpret it."""
    return create_model(
        name,
        value=(Literal[tuple(values)], ...),
        quote=(str, ...),          # literal words from the ITEM, or ""
        context_quote=(str, ...),  # literal words from the CONTEXT, or ""
    )


CATEGORIES = ["cleaning", "ac_appliance", "plumber_electrician_carpenter",
              "salon_massage", "pest_control", "painting", "other", "unknown"]
OPTIONS = ["uc", "local_provider", "same_pro_directly", "other_app", "diy",
           "deferred", "unknown"]

Category = claim("Category", CATEGORIES)
Stage = claim("Stage", [
    "noticing_need", "choosing_provider", "booking", "during_service",
    "after_service", "next_need", "unknown"])
Trigger = claim("Trigger", [
    "breakdown", "seasonal", "guests_or_event", "moving_home", "routine", "unknown"])
UcConsidered = claim("UcConsidered", ["yes", "no", "did_not_know_uc_offers_it", "unknown"])
UcAttempted = claim("UcAttempted", ["yes", "no", "unknown"])
# Who ended up handling the need. This says nothing about whether the job was done.
HandledBy = claim("HandledBy", OPTIONS)
# What the writer says happened to the job itself. The platform's own booking
# status is never known from a public post.
JobResult = claim("JobResult", [
    "done", "done_with_problem", "visited_not_resolved", "not_booked_or_not_started",
    "unknown"])
WhoBooked = claim("WhoBooked", ["author", "other_household_member", "unknown"])
Outcome = claim("Outcome", ["satisfied", "mixed", "unsatisfied", "unknown"])
# Only set when the text says so.
Eligibility = claim("Eligibility", [
    "redo_or_warranty", "refund_received", "refund_offered_not_taken", "unknown"])
Intent = claim("Intent", ["will_return", "will_not_return", "unknown"])
ReportedUse = claim("ReportedUse", ["used_once", "used_more_than_once", "unknown"])

REASON_THEMES = [
    "single_job_framing",       # sees UC as the app for one kind of job
    "need_not_noticed",         # need existed but was not recognised in time
    "familiar_provider",        # a known local person was easier or faster
    "went_direct_to_pro",       # rebooked the same professional outside the app
    "uc_for_big_jobs_only",     # UC felt too heavy or premium for a small job
    "someone_else_handles",     # another household member notices or arranges
    "lost_in_app",              # could not tell which service to pick, abandoned
    "price",
    "speed_or_availability",
    "trust_or_safety",
    "past_service_quality",
    "no_need_arose",
    "other",
]


class Reason(BaseModel):
    """Why an option was or was not used for this need."""
    theme: Literal[tuple(REASON_THEMES)]
    about_option: Literal[tuple(OPTIONS)]   # the option this reason is about
    direction: Literal["for", "against"]    # a reason to use it, or not to
    customer_words: str                     # literal quote from the item


class Feedback(BaseModel):
    """What the customer liked or disliked about a service. Not a reason for
    choosing a provider."""
    polarity: Literal["liked", "disliked"]
    customer_words: str  # literal quote from the item


class Occasion(BaseModel):
    summary: str  # one neutral line: what the need was
    # A specific occasion is one identifiable need at one time. "I have used
    # plumbers and cleaners over the years" is a general statement.
    specificity: Literal["specific_occasion", "general_statement"]
    category: Category
    stage: Stage
    trigger: Trigger
    uc_considered: UcConsidered
    uc_attempted: UcAttempted
    handled_by: HandledBy
    job_result: JobResult
    who_booked: WhoBooked
    outcome: Outcome
    eligibility: Eligibility
    reasons: List[Reason]
    feedback: List[Feedback]


class ServiceUsed(BaseModel):
    """A kind of service the author says they use, with no specific occasion."""
    category: Literal[tuple(CATEGORIES)]
    customer_words: str  # literal quote from the item


class RepeatLink(BaseModel):
    """The stated gap between two different, specific Urban Company bookings.

    Only the gap is taken from the model. Whether the later booking was done,
    made by the same customer, and eligible is derived in code from the
    verified fields of the two occasions (see tagger.finalize).
    """
    anchor_index: int   # index into occasions: the earlier UC booking
    later_index: int    # index into occasions: the later UC booking
    gap: Literal["within_90_days", "more_than_90_days", "unknown"]
    timing_quote: str        # relative timing words, e.g. "six weeks after", or ""
    anchor_date_quote: str   # words saying when the earlier booking was, or ""
    later_date_quote: str    # words saying when the later booking was, or ""


class NonReturn(BaseModel):
    """An explicit statement that no further UC booking followed an anchor.

    Ordinary silence is not a NonReturn. Only add one when the author says so.
    """
    anchor_index: int       # index into occasions: the UC booking it follows
    statement_quote: str    # literal words saying no further UC booking was made
    period: Literal["at_least_90_days", "less_than_90_days", "unknown"]
    period_quote: str       # literal words that establish the period, or ""
    reasons: List[Reason]   # why nothing further was booked, if stated


class TagResult(BaseModel):
    relevance: Literal[
        "customer_account", "general_household_discussion",
        "professional_post", "noise"]
    occasions: List[Occasion]
    services_used: List[ServiceUsed]
    general_feedback: List[Feedback]  # feedback not tied to one occasion
    repeat_links: List[RepeatLink]
    non_returns: List[NonReturn]
    intent: Intent
    reported_use: ReportedUse
    city: str            # as stated, else "unknown"
    household: str       # as stated, else "unknown"
    found_uc_via: str    # as stated, else "unknown"
