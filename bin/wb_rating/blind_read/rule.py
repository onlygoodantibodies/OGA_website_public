"""The four results a blind western blot read resolves to, derived by code.

A reader records what they SEE (BRIEF.md); the result is worked out here, so
two readers who saw the same thing cannot disagree about what to call it. The
rule is the owner's: version 4 of the written rules plus a band that stays and
is stronger than the lost band making the result Limited support (4 Dec 2026),
and then, after the owner checked CTSB on the page (5 Dec 2026):

- **an uncertain reduction is nothing lost** — Limited support prints as
  "detects the target", which a "perhaps" cannot carry;
- **in a knockout, a partial reduction counts only when it is obvious at a
  glance and the rest of the blot lets it be read as the target** — a band that is
  weaker but still there, on a blot crowded with bands or beside stronger
  ones, is Not supportive. A knockdown is given more room: a clear reduction
  is what a knockdown produces.

Evidence and the pilots are in the wb-rating skill.

No Django here: the scripts beside this run with a bare python3.
"""

#: Best-supported first. The codes are what the readings file carries and what
#: `pipeline/services/wb_levels.py` maps onto the stored judgement.
LEVELS = ("S", "SO", "L", "N")


def overshadowed(obs):
    """Is the band the reader named hard to read as the target: drowned among
    others, beside a clearly stronger band, or weaker than a band that stays?"""
    return (obs.get("distinct") is False
            or obs.get("neighbour") == "clearly_stronger"
            or obs.get("strongest_staying") == "stronger")


def level(obs):
    """One reader's observations → "S", "SO", "L" or "N"."""
    lost = obs.get("lost")
    knockout = obs.get("control") != "KD"
    if lost in ("none", "ambiguous_partial"):
        return "N"
    partial = knockout and lost == "obvious_partial"
    # A knockout that leaves the band there has to earn it: read as the
    # target by the reader, and not overshadowed.
    if partial and (overshadowed(obs) or obs.get("interpretable") is False):
        return "N"
    if overshadowed(obs):
        return "L"
    if (partial
            or obs.get("remaining") == "clear"
            or obs.get("neighbour") == "weaker_or_equal"
            or obs.get("strongest_staying") == "similar"):
        return "SO"
    return "S"


def _kda(value):
    try:
        return f"about {float(value):g} kDa"
    except (TypeError, ValueError):
        return ""


def seen(obs):
    """What the reader saw, as sentences a person can check against the blot.

    Composed from the observations, never from the reader's own free text, so
    the words under a figure are the facts the result was derived from.
    """
    control = "knockdown" if obs.get("control") == "KD" else "knockout"
    lost, at = obs.get("lost"), _kda(obs.get("lost_kda"))
    band = f"The band at {at}" if at else "A band"
    if lost == "none":
        return f"No band is lost or reduced in the {control}."
    first = {
        "lost": f"{band} is lost in the {control}.",
        "shifted": f"{band} is replaced by a smaller band in the {control}.",
        "obvious_partial": f"{band} is clearly reduced in the {control}, "
                           "with a residual left.",
        "ambiguous_partial": f"{band} is perhaps reduced in the {control}; "
                             "too uncertain to count as lost.",
    }.get(lost, f"{band} changes in the {control}.")
    parts = [first]
    if obs.get("at_target") == "yes":
        parts.append("That is where this gene's other blots lose a band.")
    elif obs.get("at_target") == "no":
        parts.append("That is not a size where this gene's other blots lose "
                     "a band.")
    if (lost == "obvious_partial" and control == "knockout"
            and obs.get("interpretable") is False):
        parts.append("On this blot the reduction cannot be read as the "
                     "target.")
    if obs.get("distinct") is False:
        parts.append("It cannot be picked out as a band of its own among the "
                     "others.")
    if obs.get("neighbour") == "clearly_stronger":
        parts.append("A clearly stronger band directly beside it stays.")
    elif obs.get("neighbour") == "weaker_or_equal":
        parts.append("A band directly beside it stays, no stronger than it.")
    staying, s_at = obs.get("strongest_staying"), _kda(
        obs.get("strongest_staying_kda"))
    where = f", at {s_at}," if s_at else ""
    if staying in ("weaker", "similar", "stronger"):
        parts.append(f"The strongest band that stays{where} is "
                     f"{'of similar strength' if staying == 'similar' else staying}.")
    elif obs.get("remaining") == "clear":
        parts.append("Clear bands stay.")
    else:
        parts.append("Nothing clear stays.")
    return " ".join(parts)
