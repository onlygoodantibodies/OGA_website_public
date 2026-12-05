# Reading a gene's knockout western blots (blind read)

You are an independent reader. You will look at western blots of antibodies tested in a
wild-type sample (WT, Ctrl or parental) and a knockout (KO) or knockdown (KD) of the target gene.
Product names have been removed on purpose. Do not try to identify the product, do not read any
file other than the ones named here, and do not use the web.

Each image has a molecular-weight ladder on the left, lane labels on top, and sometimes a pink
total-protein (Ponceau) panel. Where there are several KO lanes or clones (KOA, KOB; A, B, C), judge on all
of them together; a "+/-" lane is a heterozygote and is not the knockout. Where `manifest.json`
gives a group a `lanes` note, the figure shows knockouts of several related genes side by side:
the note says which lane is THIS gene's knockout. Judge on that lane only; the other knockout
lanes still hold this gene's protein and are read as further wild-type lanes.

**What is not a band.** Leave all of these out of every answer below:

- the dye front at the very bottom, and any band that appears ONLY in the KO lane;
- signal at the very top or the very bottom edge of the blot (in the well, at the top of the gel,
  at or just above the dye front) that is the same in both lanes. It is not specific to anything
  and a person reading the blot does not hold it against the antibody;
- an artefact: a blob, speckle, streak or irregular smear, something with no level top and bottom
  that does not run straight across its lane. A band is level and has the width of the lane;
- where a figure shows two pairs of lanes (the same test in two cell lines) and one pair is
  spoiled by an artefact, read the clean pair.

## First, look at the whole gene

The blots come in groups: every blot in a group is a different antibody against the SAME gene,
run on the same wild-type and knockout samples. `manifest.json` in your batch directory lists the
groups ("A", "B", …). For each group it names one or more **overview sheets** showing every blot
of that gene side by side, each under its ID, and the IDs you are to read.

Before reading any blot of a group, look at all its overview sheets and decide **where this
gene's protein runs**: the size or sizes at which a band present in WT is clearly gone in the KO
on at least two of the gene's blots. Often that is one size. Sometimes it is two (a precursor and
a mature form, two isoforms). Record them as `target_kda`. If the gene has fewer than three blots,
or no size recurs, record an empty list: you then read each blot on what it shows alone.

This is how a person reads a gene: the antibodies that work show where the target is, and each
blot is then asked whether it loses a band THERE. Use it the same way:

- a band cleanly lost at one of the gene's sizes is the target;
- a faint or uncertain difference at some other size, on a blot crowded with bands, is not a
  band lost. Do not go looking for one;
- a band cleanly and completely lost at a size where NO other blot of the gene loses one is
  still recorded as lost (the knockout removed it), with `at_target` "no". It is not counted as
  the target: nothing else says this gene's protein runs there.

## What to record for each blot

Then open each image you are to read on its own, at full size, and record what you SEE.

1. `control`: "KO" or "KD", from the lane labels.
2. `lost`: is there a band in WT that is lost or reduced in the KO/KD lane?
   - "lost": clearly gone, or nearly gone.
   - "shifted": the band is replaced in the KO by a band at a slightly SMALLER size (a shortened
     protein left by the knockout). Treat as lost, and answer `shift_shared` below.
   - "obvious_partial": obviously reduced, with a clear residual left at the same position. You
     see it at a glance, without looking for it, and nobody shown the blot would argue. In a
     knockdown, a clear reduction is enough.
   - "ambiguous_partial": perhaps reduced; you would hesitate, or you had to look for it.
   - "none": nothing is lost or reduced (a barely visible WT smudge counts as none).
   A whole WT lane that is a little darker than the KO lane is uneven loading, not a band
   reduced: check the bands that should not change, and the Ponceau panel if there is one.
   If more than one band is lost: where one of them is at one of the gene's sizes, THAT band is
   "the lost band" below (the strongest of them, if several are). Only where none of them is at
   one of the gene's sizes is the strongest of them "the lost band".
3. `lost_kda`: approximate size of that band from the ladder (number, or null).
4. `at_target`: "yes" if that band is at one of the gene's sizes you recorded; "no" if NOTHING
   lost on this blot is at one of the gene's sizes; "unknown" if the gene has no recorded size;
   null if `lost` is "none".
5. `shift_shared`: only where `lost` is "shifted", otherwise null. Look at the overview sheets:
   true if at least one OTHER blot of the gene shows the same thing, its band replaced in the KO
   by a smaller band at about the same size; false if this blot is the only one.
6. `lost_strength`: how strong the lost band itself is in the WT lane, judged against its own
   lane's background (null if `lost` is "none"):
   - "strong": a definite band that stands out of its lane at a glance.
   - "weak": pale, close to the level of the background, smear or speckle around it; a band
     that a slightly shorter exposure would not have shown. A band is not weak for being THIN:
     a sharp narrow line that stands out of its lane is "strong".
7. `distinct`: true if, in the WT lane, the lost band is a clear band of its own. false if it is
   DROWNED: it cannot be picked out as a distinct band among the other bands or smear. A lost band
   that is weaker than other bands but still a clear, separate band is distinct (true).
   **Faint or clear: the exposure test.** The next answers are about what STAYS in the KO/KD
   lane. How much of it a blot shows depends on how long it was exposed, so every band that
   stays is judged by one test. Imagine the exposure turned down until the lost band, in the WT
   lane, is only just clearly visible. Then:
   - FAINT: it would no longer show. Anything much dimmer than the lost band was is faint, and
     that includes a sharp narrow line. Faint signal is ignored, as a person reading blots
     ignores it.
   - CLEAR: it would still show: a band you would point to at that exposure, even if it is
     weaker than the lost band.
   Where the lost band is very dark or saturated, the picture is over-exposed for everything
   else, and grey traces and pale lines in the KO lane are faint. If you hesitate between faint
   and clear, it is faint. Faint signal counts as nothing in `neighbour`, `remaining`,
   `strongest_staying` and `staying_shows`. **A sharp narrow line is still recorded** (answers 9
   and 10) whether it is faint or clear, so that a person can look at it. Where `shift_shared`
   is true, the smaller band the knockout leaves is the shortened protein: do not count it as a
   band that stays.
8. `neighbour`: a CLEAR band that STAYS in the KO and sits directly beside the lost band (just
   above or just below it, including the other half of a doublet):
   "none" (nothing there, or only a faint trace) | "weaker_or_equal" (clear, and no stronger than
   the lost band was in WT) | "clearly_stronger" (stronger than the lost band was in WT).
9. `thin_beside`: **thin is not the same as faint.** Thin is how NARROW a band is, top to
   bottom; faint is how PALE it is. This answer is about a THIN BAND that stays in the KO/KD lane
   directly beside the lost band: just above or just below where it ran, within about a fifth of
   its size (between 50 and 75 kDa for a band lost at 63). Someone who knows only the expected
   size could take such a band for the target, so it is recorded separately from faint and
   clear, and your answer here does not depend on whether it passes the exposure test.
   - "thin": a sharp, narrow line of its own stays there. It has crisp edges, runs across the
     lane, is plainly darker than the background around it, and you could point to it and put a
     size on it. Record it however pale it is; whether it counts is answer 13.
   - "trace": only a pale shadow, smudge or haze stays there, with no sharp line of its own;
     something you can only just make out against the background.
   - "none": nothing stays there. Also "none" where what stays there is a clear band you have
     recorded in `neighbour`, a residual at the lost band's own position, or the smaller band of
     a shared shift (`shift_shared` true).
   null if `lost` is "none".
10. `thin_elsewhere`: the same question for the REST of the KO/KD lane, away from the lost band
   (outside the range you used for `thin_beside`). Most often such a line sits at the same size
   in both lanes.
   - "thin": at least one sharp, narrow line of its own stays somewhere else in the KO/KD lane.
     It has crisp edges, runs across the lane, is plainly darker than the background around it,
     and you could point to it and put a size on it. Record it however pale it is; whether it
     counts is answer 13.
   - "trace": only pale shadows, smudges, haze or smear stay elsewhere, with no sharp line of
     their own.
   - "none": nothing stays elsewhere. Also "none" where everything that stays elsewhere is a
     clear band you count in `remaining`, or the smaller band of a shared shift.
   Not a line: anything listed under "What is not a band", the frame of the picture, a ladder
   mark at the lane's edge.
   Also give `thin_elsewhere_kda`: the size of the darkest such line (number), or null.
   null for both if `lost` is "none".
11. `remaining`: everything that stays in the KO/KD lane, anywhere in it, a neighbour included:
   - "none_or_faint": nothing, or only faint signal, however much of it there is.
   - "clear": one or more clear bands stay.
   In a KD, a residual band at the target's own position is expected: do not count it here.
12. `strongest_staying`: find the STRONGEST clear band that stays in the KO/KD lane, anywhere in
   the lane (including a neighbour, but not a residual at the lost band's own position). Compare
   it with how strong the lost band was in the WT lane:
   "none" (nothing clear stays) | "weaker" | "similar" | "stronger".
   Also give `strongest_staying_kda`, its approximate size (number, or null).
13. `staying_shows`: the exposure test, asked once for the whole KO/KD lane. With the exposure
   turned down until the lost band is only just clearly visible in WT, would ANY band that stays
   in the KO/KD lane still show: a clear band, a thin line, anything you recorded above?
   true | false. false where everything that stays is much dimmer than the lost band was, or
   nothing stays. null if `lost` is "none". (In a KD, the residual at the target's own position
   is not a band that stays.)
14. `interpretable`: only where `lost` is "obvious_partial" in a KNOCKOUT, otherwise null. true if,
   taking the whole blot together, you would be confident the reduced band is the target: it is a
   distinct band, the other bands are the same in both lanes, and it sits at the gene's size where
   one is recorded. false if the blot is busy or uneven enough that the reduction could be
   something else.
15. `region_clean`: only where `lost` is "obvious_partial" in a KNOCKOUT, otherwise null. Look at
   the part of the lane around the reduced band, about a fifth of its size either way. true if
   it is clean there: no other band close by, and little background or smear. false if other
   bands or background sit close around the reduced band.
16. `r`: your overall result under the rules below: "S", "O" or "N".
17. `conf`: "high" or "low". Say "low" whenever you hesitated over any answer that decides the
   result: a second reader then looks at the blot, and a person after that.
18. `why`: 15 words or fewer, naming the band sizes that decided it.

## The three results (apply in this order)

N  (Not supportive): no band is clearly lost. Any of:
     - nothing is lost or reduced (`lost` "none");
     - the only band lost is at a size where no other blot of the gene loses one (`at_target`
       "no");
     - the reduction is uncertain (`lost` "ambiguous_partial");
     - in a KNOCKOUT, a band is reduced but still there (`lost` "obvious_partial") and a band
       that stays is stronger than it (`strongest_staying` "stronger"), or you could not read
       it as the target (`interpretable` false), or other bands or background sit close around
       it (`region_clean` false);
     - the lost or reduced band is drowned: it cannot be picked out as a band of its own among
       the others (`distinct` false);
     - a clearly stronger band stays directly beside the lost band (`neighbour`
       "clearly_stronger"): the target cannot be told from its neighbour.
O  (Other bands present, interpret data with care): a distinct band is lost, and something that
   stays passes the exposure test (`staying_shows` true), wherever it is: a clear band, a thin
   line, a band as strong as or stronger than the lost band away from it (`strongest_staying`
   "similar" or "stronger"). Also "O": in a KNOCKOUT, an obvious reduction with a residual that
   you can read as the target in a clean region; a lost band that is itself weak
   (`lost_strength` "weak"); and a band replaced by a smaller one that no other blot of the gene
   shows (`shift_shared` false), where the smaller band is another band. Record which band
   stays, and where, because that is what a person using the antibody has to be careful about.
S  (Supportive): a distinct, strong band is lost, and nothing that stays passes the exposure
   test (`staying_shows` false). A band replaced by a smaller one counts as lost where other
   blots of the gene show the same. Signal left in the KO lane that is much dimmer than the lost
   band, however much of it there is and whether it is haze or a sharp line, does not make a
   blot "other bands present".
In a KNOCKDOWN, a residual at the target's own position is expected and ignored, and a clear
reduction counts as lost.

## Worked examples

Read all the images in `anchors/` first. The file name gives the result: `S_*.png`, `O_*.png`,
`N_*.png`. Use them to set what "faint", "clear", "stronger" and "directly beside" mean
in practice. `N_2` and `N_3` are the two cases to learn from: in `N_2` a band near 25 kDa is weaker
in the knockout but still there, on a blot full of stronger bands; in `N_3` the wild-type lane is
a little darker through a smear and no band of its own is gone. Both are Not supportive.
`S_7` is the case for the exposure test: the dark band near 300 kDa is lost, and the line at about
60 kDa in both lanes is a thin band that stays (`thin_elsewhere` "thin"). It is far dimmer than
the lost band: with the exposure turned down until the 300 kDa band is only just visible, it
would not show (`staying_shows` false). Supportive. `S_2` and `S_4` are the same: a pale line
left in the knockout lane under a dark lost band.

## Your task

Your batch directory (given in your instructions) holds `manifest.json`, the overview sheets and
the images to read. Write ONE JSON file, `answers.json`, in the batch directory:

{"genes": {"A": {"target_kda": [42, 28], "note": "15 words or fewer on how you decided"}, ...},
 "blots": {"<ID>": {"control": ..., "lost": ..., "lost_kda": ..., "at_target": ...,
                    "shift_shared": ..., "lost_strength": ..., "distinct": ...,
                    "neighbour": ..., "thin_beside": ..., "thin_elsewhere": ...,
                    "thin_elsewhere_kda": ..., "remaining": ...,
                    "strongest_staying": ..., "strongest_staying_kda": ...,
                    "staying_shows": ..., "interpretable": ..., "region_clean": ...,
                    "r": ..., "conf": ..., "why": ...}, ...}}

Every group must appear once under "genes" and every ID you were given to read exactly once under
"blots". Read only those IDs in full; the others on a sheet are there for context. If a figure is
hard to read, still give your best answer with "conf": "low". Create or edit no other file. When
done, reply with one line: how many S, O, N.
