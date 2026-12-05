"""The three results a blind western blot read resolves to, derived by code.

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

And after the owner checked ARID1A (5 Dec 2026, evening):

- **faint signal left in the knockout lane is not another band** — how much
  of it shows depends on how long the blot was exposed, so a person reading
  blots ignores it. "Other bands present" needs a band that is clear in its
  own right. Brief 4 gave a reader no way to say that the band beside the
  lost one was faint, and the rule counted any band there: three ARID1A
  blots with a dark band gone and thin grey traces left were read as
  Supportive, other bands present. A weaker band beside the lost one, with
  nothing else clear in the lane, no longer counts; brief 5 has the reader
  say faint or clear for every band that stays, wherever it is.

And the same evening, after the owner asked what separated *Supportive, other
bands present* from *Limited support* (ZRB1635 on CTSB, read as Limited
support and "potentially useful for western blot"):

- **the two are one result** — *Other bands present, interpret data with
  care*. The line between them was whether a band that stays looked weaker
  or stronger than the lost band, and it split blots that are the same
  picture (two RAB27A, two CAPN2, two ME1 blots). What makes a blot hard to
  use, a band right beside the target or a crowded lane, sat on both sides.
  "Neither recommended nor not: we don't recommend anyway."
- **a lost band that cannot be picked out among the others is Not
  supportive**, as a reduced one already was.

And after the owner read the 227 differences between the readers and the
public page (5 Dec 2026, night):

- **a band lost at a size where no other antibody for the gene loses one is
  not the target.** The knockout removed something, and nothing else says it
  is this protein. Until then the reader recorded it with `at_target` "no"
  and the rule counted it all the same: 25 reads reached a result that way.
- **a band replaced by a smaller one is a shortened protein only where other
  antibodies for the gene show the same** (`shift_shared`). Then it is the
  knockout's doing and is not held against the antibody (all of CNN3). On one
  blot alone, the smaller band is another band.
- **a weak lost band is the middle result at best** (`lost_strength`): "it is
  either additional bands or a noisy blot with weak specific signal". All
  four blots the readers moved from Not supportive to Supportive were that.

Brief 6 made "the lost band" the strongest of several, so its `at_target`
"no" could sit over a blot that also lost a band at the gene's size. Brief 7
asks for the band at the gene's size where one is lost, and the blots whose
result hung on any of the three were read again under it; an older read
that says "no" was Not supportive already.

And after the owner read that ("thin band directly beside target should make
it middle … thin is different to faint", 5 Dec 2026, late):

- **a thin band left directly beside the lost band is the middle result at
  best** (`thin_beside`). Thin is how narrow a band is; faint is how pale.
  A sharp narrow line just above or below the target can be taken for it by
  somebody who knows only the expected size, whatever the exposure, which a
  pale trace cannot. Briefs 5 to 7 used "thin grey" as the picture of faint,
  and brief 7's `faint_beside` therefore held both; it is no longer read.
  The same slip sat in `lost_strength` ("thin or pale"): a thin lost band
  that stands out of its lane is not weak.

And after the owner looked at the trial (HTT MA5-16703, read Supportive over
a 60 kDa line in both lanes; "a sharp line that stays in the knockout lane
counts as a band wherever it is": agreed, 5 Dec 2026, afternoon):

- **a thin band that stays anywhere in the knockout lane is another band**
  (`thin_elsewhere`), not only one beside the target. Brief 5's "judge what
  stays against the lost band; where that is very dark, the rest is faint;
  if you hesitate, it is faint" waved sharp lines through whenever the
  target was dark: of the 83 blots the page has in the middle and the
  readers called Supportive, the readers' own notes on 32 name a band or
  line that stays and was "judged faint". What is ignored is haze, smudge
  and smear, not a line you can put a size on.

- **on a blot read before brief 9, a reader's own note that names a band or
  line left in the knockout lane is taken at its word** (`band_in_note`;
  owner: "just use the readers' descriptions", 5 Dec 2026). Nobody looks
  again: the note is quoted on the card and the result is the middle one.
  On the 83 blots that were looked at again, every one of the 32 whose old
  note named a band or line came out the middle result; a note that says
  only "trace" did so 20 times in 34, so those notes decide nothing.

And after the owner decided every difference between the readers and the
page, 197 blots (5 Dec 2026, evening; DECISIONS.md), brief 10. None of it
re-reads an older blot: each part applies only to a read that carries the
new answer (`staying_shows`), so the results the owner checked stand.

- **a band that stays counts only if it would still show at an exposure
  where the lost band is just clearly visible** (`staying_shows`). Much
  dimmer is ignored, a sharp line included: "if we reduced the exposure that
  is how it would look". The owner put 34 of the 39 note-moved blots back to
  Supportive and kept Supportive on 47 of the 64 the readers took to the
  middle; "a sharp line counts however pale" is withdrawn, and no further
  note is read the way `band_in_note` was. A dim line is still named for a
  person to look at.
- **a clearly stronger band directly beside the lost band is Not
  supportive** (owner: 6 of 7).
- **a reduction in a knockout depends on how clear it is and how noisy the
  blot is around it** (`region_clean`): bands or background close by make it
  Not supportive (owner: 3 of 3), and every partial goes to a person.
- **a stronger band elsewhere in the lane is put to a person**: the owner
  decided those Not supportive 17 times and the middle result 9, on nothing
  the readers' answers separate.
- signal at the very top or bottom edge, and an irregular smear or blob, are
  not bands (the brief says so; nothing is derived from it).
- **one reader, and a second where the first is unsure**: two readers gave
  the same result on 1,733 of 1,777 blots, and the first was unsure on 34 of
  the 44 they split on.

`reasons` is why a person is asked to look, in sentences the check page
prints as they are.

Evidence and the pilots are in the wb-rating skill.

No Django here: the scripts beside this run with a bare python3.
"""

#: The brief the readers are given now (BRIEF.md). 10 = one exposure test for
#: everything that stays (`staying_shows`), a noisy region around a reduced
#: band (`region_clean`), edge signal and artefacts are not bands, and one
#: reader with a second where the first is unsure. 9 = a thin band that stays
#: anywhere in the knockout lane is asked for (`thin_elsewhere`), not only
#: one beside the lost band. 8 = thin is told apart
#: from faint: `thin_beside` (a sharp narrow line, a pale trace, or nothing
#: directly beside the lost band) replaces `faint_beside`, and a weak lost
#: band is a pale one. 7 = the lost band is the one at the gene's size, and
#: three more answers (is a smaller band seen on the gene's other blots, is
#: the lost band weak, is a faint band left beside it). 6 = three results, the same observations as 5. 5 = faint signal
#: beside the lost band is said to be faint. 4 = a gene read whole. 3 = each
#: blot alone.
BRIEF_VERSION = 10

#: The answers to `lost` that say a band is lost or reduced enough to count.
COUNTED = ("lost", "shifted", "obvious_partial")

#: Best-supported first. The codes are what the readings file carries and what
#: `pipeline/services/wb_levels.py` maps onto the stored judgement: Supportive;
#: Other bands present, interpret data with care; Not supportive.
LEVELS = ("S", "O", "N")

#: What the file held before the two middle results became one. A read that
#: said either says "O" now, and is not a new result to check.
EARLIER_CODES = {"SO": "O", "L": "O"}


def overshadowed(obs):
    """Is the band the reader named hard to read as the target: drowned among
    others, beside a clearly stronger band, or weaker than a band that stays?"""
    return (obs.get("distinct") is False
            or obs.get("neighbour") == "clearly_stronger"
            or obs.get("strongest_staying") == "stronger")


def other_bands(obs):
    """Does a band stay that is clear in its own right?

    Not the `neighbour` answer on its own: a weaker band beside the lost one
    may be a trace that only a long exposure shows.
    """
    return (obs.get("remaining") == "clear"
            or obs.get("strongest_staying") == "similar")


def off_size(obs):
    """Is the only band lost at a size where no other blot of the gene loses
    one? Such a band is not counted as the target."""
    return obs.get("lost") in COUNTED and obs.get("at_target") == "no"


def shift_alone(obs):
    """A band replaced by a smaller one that no other blot of the gene shows:
    another band, not a shortened protein. An answer left out is not a yes."""
    return obs.get("lost") == "shifted" and obs.get("shift_shared") is not True


def weak(obs):
    """Is the lost band itself weak? (Asked from brief 7.)"""
    return obs.get("lost") in COUNTED and obs.get("lost_strength") == "weak"


def exposure_asked(obs):
    """Was the reader asked the exposure test (brief 10)? Everything brief 10
    changed hangs on this, so an older read is derived as it always was."""
    return obs.get("staying_shows") is not None


def dim_only(obs):
    """Brief 10: the reader says nothing that stays would still show at an
    exposure where the lost band is just clearly visible."""
    return exposure_asked(obs) and obs.get("staying_shows") is not True


def thin_beside(obs):
    """Does a thin band of its own stay directly beside the lost band: a
    sharp narrow line, not a pale trace? (Asked from brief 8. From brief 10
    it counts only where it passes the exposure test.)"""
    return (obs.get("lost") in COUNTED and obs.get("thin_beside") == "thin"
            and not dim_only(obs))


def trace_beside(obs):
    """Only a pale trace beside the lost band: recorded, and not counted."""
    return obs.get("lost") in COUNTED and obs.get("thin_beside") == "trace"


def thin_elsewhere(obs):
    """Does a thin band of its own stay somewhere else in the knockout lane:
    a sharp narrow line, not haze? (Asked from brief 9. From brief 10 it
    counts only where it passes the exposure test.)"""
    return (obs.get("lost") in COUNTED and obs.get("thin_elsewhere") == "thin"
            and not dim_only(obs))


def dim_line(obs):
    """Brief 10: a sharp line stays, and the reader says it would not show at
    an exposure where the lost band is just clearly visible. Not counted, and
    named for a person to look at."""
    return (obs.get("lost") in COUNTED and dim_only(obs)
            and "thin" in (obs.get("thin_beside"), obs.get("thin_elsewhere")))


def staying(obs):
    """Does a band stay that counts against the blot?

    Brief 10: the reader's own answer to the exposure test, or a staying band
    recorded as strong as the lost one. Before it: a clear band, or a thin
    line wherever it is and however pale.
    """
    if exposure_asked(obs):
        return (obs.get("staying_shows") is True
                or obs.get("strongest_staying") in ("similar", "stronger"))
    return (other_bands(obs) or thin_beside(obs) or thin_elsewhere(obs)
            or band_in_note(obs))


def beside_stronger(obs):
    """Brief 10: a clearly stronger band stays directly beside the lost one.
    Not supportive (owner, 5 Dec 2026)."""
    return (exposure_asked(obs) and obs.get("lost") in COUNTED
            and obs.get("neighbour") == "clearly_stronger")


def stronger_elsewhere(obs):
    """Brief 10: the band is lost and a stronger band stays somewhere else
    in the lane. The middle result, and a person's to decide."""
    return (exposure_asked(obs) and obs.get("lost") in COUNTED
            and obs.get("strongest_staying") == "stronger"
            and obs.get("neighbour") != "clearly_stronger")


def noisy_region(obs):
    """Brief 10: a band reduced in a knockout, with other bands or
    background close around it."""
    return (obs.get("lost") == "obvious_partial" and obs.get("control") != "KD"
            and obs.get("region_clean") is False)


def band_in_note(obs):
    """Does a reader's own note, written before brief 9 asked the question,
    name a band or line that stays in the knockout lane? Set from the notes
    (the quoted words are the value), with no reader looking again."""
    return obs.get("lost") in COUNTED and bool(obs.get("band_in_note"))


def level(obs):
    """One reader's observations → "S", "O" or "N"."""
    lost = obs.get("lost")
    knockout = obs.get("control") != "KD"
    if lost in ("none", "ambiguous_partial"):
        return "N"
    if off_size(obs):
        return "N"
    partial = knockout and lost == "obvious_partial"
    # A knockout that leaves the band there has to earn it: read as the
    # target by the reader, and not overshadowed.
    if partial and (overshadowed(obs) or obs.get("interpretable") is False
                    or noisy_region(obs)):
        return "N"
    # A band that is gone but cannot be picked out among the others.
    if obs.get("distinct") is False:
        return "N"
    if beside_stronger(obs):
        return "N"
    if (staying(obs) or partial or overshadowed(obs) or shift_alone(obs)
            or weak(obs)):
        return "O"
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
    if lost == "shifted":
        parts.append("Other blots of this gene show the same smaller band, "
                     "so it is read as a shortened protein."
                     if obs.get("shift_shared") is True else
                     "No other blot of this gene shows that smaller band, "
                     "so it is counted as another band.")
    if obs.get("at_target") == "yes":
        parts.append("That is where this gene's other blots lose a band.")
    elif off_size(obs):
        parts.append("No other blot of this gene loses a band at that size, "
                     "so it is not counted as the target.")
    elif obs.get("at_target") == "no":
        parts.append("That is not a size where this gene's other blots lose "
                     "a band.")
    if weak(obs):
        parts.append("The lost band is itself weak.")
    if (lost == "obvious_partial" and control == "knockout"
            and obs.get("interpretable") is False):
        parts.append("On this blot the reduction cannot be read as the "
                     "target.")
    if noisy_region(obs):
        parts.append("Other bands or background sit close around it, so the "
                     "reduction is not counted.")
    if obs.get("distinct") is False:
        parts.append("It cannot be picked out as a band of its own among the "
                     "others.")
    if obs.get("neighbour") == "clearly_stronger":
        parts.append("A clearly stronger band directly beside it stays.")
    elif obs.get("neighbour") == "weaker_or_equal" and other_bands(obs):
        parts.append("A band directly beside it stays, no stronger than it.")
    staying, s_at = obs.get("strongest_staying"), _kda(
        obs.get("strongest_staying_kda"))
    where = f", at {s_at}," if s_at else ""
    if staying == "weaker" and not other_bands(obs):
        # Weaker signal with nothing clear in the lane: not another band.
        at_size = f" (the strongest at {s_at})" if s_at else ""
        parts.append(f"Only weaker signal stays{at_size}; it is not counted "
                     "as another band.")
    elif staying in ("weaker", "similar", "stronger"):
        parts.append(f"The strongest band that stays{where} is "
                     f"{'of similar strength' if staying == 'similar' else staying}.")
    elif obs.get("remaining") == "clear":
        parts.append("Clear bands stay.")
    else:
        parts.append("Nothing clear stays.")
    if thin_beside(obs):
        parts.append("A thin band stays directly beside it.")
    elif trace_beside(obs):
        parts.append("Only a pale trace stays directly beside it; a trace "
                     "is not counted as a band.")
    if thin_elsewhere(obs):
        t_at = _kda(obs.get("thin_elsewhere_kda"))
        parts.append("A thin band stays elsewhere in the lane"
                     f"{', at ' + t_at if t_at else ''}.")
    if band_in_note(obs):
        parts.append("A reader's note names a band or line that stays in "
                     f"the lane ({obs['band_in_note']}).")
    if dim_line(obs):
        t_at = _kda(obs.get("thin_elsewhere_kda"))
        parts.append("A sharp line stays in the lane"
                     f"{', at ' + t_at if t_at else ''}, much dimmer than the "
                     "lost band: at an exposure where the lost band is just "
                     "clearly visible it would not show, so it is not "
                     "counted.")
    elif exposure_asked(obs) and obs.get("staying_shows") is True:
        parts.append("At an exposure where the lost band is just clearly "
                     "visible, a band that stays would still show.")
    return " ".join(parts)


#: Why a person is asked to look at a blot, from what the readers recorded.
#: In the order the page prints them. The page adds what only it knows: how
#: the readers' result compares with the published one. That a third reader
#: decided, or that three gave three answers, the page already says beside
#: the result (``levels``).
REASONS = (
    ("unsure", "A reader was unsure of the result."),
    ("off_size", "A reader saw a band lost only at a size where no other "
                 "antibody for this gene loses one. That is not counted as "
                 "the target."),
    ("shift_shared", "The band is replaced by a smaller one in the knockout, "
                     "as on other antibodies for this gene. Read as a "
                     "shortened protein, and not held against the antibody."),
    ("shift_alone", "A reader saw the band replaced by a smaller one that no "
                    "other antibody for this gene shows. The smaller band is "
                    "counted as another band."),
    ("weak", "A reader found the lost band itself weak. A weak lost band is "
             "the middle result at best."),
    ("partial", "A reader saw the band reduced in a knockout, not gone."),
    ("knockdown", "A knockdown, not a knockout: a clear reduction counts as "
                  "lost, and a residual at the target's position is "
                  "expected."),
    ("drowned", "A reader could not pick the lost band out among the "
                "others."),
    ("thin_beside", "A reader saw a thin band left directly beside the lost "
                    "band: a sharp narrow line, not a pale trace. That is "
                    "the middle result at best."),
    ("trace_beside", "A reader saw only a pale trace directly beside the "
                     "lost band. A trace is not counted as a band; check "
                     "that it is not a thin band."),
    ("thin_elsewhere", "A reader saw a thin band left elsewhere in the "
                       "knockout lane: a sharp narrow line, not haze. It is "
                       "counted as another band, however pale."),
    ("dim_line", "A reader saw a sharp line left in the knockout lane that "
                 "is much dimmer than the lost band, and judged that it "
                 "would not show at a lower exposure. It is not counted; "
                 "check that you agree."),
    ("beside_stronger", "A reader saw a clearly stronger band left directly "
                        "beside the lost band. That is Not supportive."),
    ("stronger_elsewhere", "The band is lost and a stronger band stays "
                           "elsewhere in the lane. Blots like this have been "
                           "decided both ways, so this one is a person's to "
                           "decide."),
    ("noisy_region", "A reader saw the band reduced in a knockout with "
                     "other bands or background close around it. That is "
                     "Not supportive."),
    ("band_in_note", "A reader's note, written before the readers were "
                     "asked about thin bands, names a band or line that "
                     "stays in the knockout lane. The result was changed to "
                     "the middle one from that note; nobody has looked at "
                     "the blot again."),
)


def reason_codes(readings, result):
    """Which of ``REASONS`` apply to one blot.

    ``readings`` is every reader's observations in reader order (``result``,
    the settled one, is not used yet). A flag is raised when ANY reader recorded
    the thing: the reader the majority overruled may be the one who was
    right, which is what the person looking is there to decide.
    """
    found = set()
    for o in readings:
        lost = o.get("lost")
        if o.get("conf") == "low":
            found.add("unsure")
        if off_size(o):
            found.add("off_size")
        if lost == "shifted":
            found.add("shift_alone" if shift_alone(o) else "shift_shared")
        if weak(o):
            found.add("weak")
        if lost == "obvious_partial" and o.get("control") != "KD":
            found.add("partial")
        if o.get("control") == "KD":
            found.add("knockdown")
        if lost in COUNTED and o.get("distinct") is False:
            found.add("drowned")
        if thin_beside(o):
            found.add("thin_beside")
        elif trace_beside(o):
            found.add("trace_beside")
        if thin_elsewhere(o):
            found.add("thin_elsewhere")
        if band_in_note(o):
            found.add("band_in_note")
        for name, test in (("dim_line", dim_line),
                           ("beside_stronger", beside_stronger),
                           ("stronger_elsewhere", stronger_elsewhere),
                           ("noisy_region", noisy_region)):
            if test(o):
                found.add(name)
    return [code for code, _ in REASONS if code in found]


def reasons(readings, result):
    """The sentences for ``reason_codes``, in the same order."""
    said = dict(REASONS)
    return [said[c] for c in reason_codes(readings, result)]
