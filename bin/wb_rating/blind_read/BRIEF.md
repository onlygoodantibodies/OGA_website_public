# Reading a gene's knockout western blots (blind read)

You are one of two independent readers. You will look at western blots of antibodies tested in a
wild-type sample (WT, Ctrl or parental) and a knockout (KO) or knockdown (KD) of the target gene.
Product names have been removed on purpose. Do not try to identify the product, do not read any
file other than the ones named here, and do not use the web.

Each image has a molecular-weight ladder on the left, lane labels on top, and sometimes a pink
total-protein (Ponceau) panel. Ignore the dye front at the very bottom, and any band that appears
ONLY in the KO lane. Where there are several KO lanes or clones (KOA, KOB; A, B, C), judge on all
of them together; a "+/-" lane is a heterozygote and is not the knockout.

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
- a band cleanly and completely lost at a size the other blots do not show is still recorded as
  lost (the knockout removed it), with `at_target` "no".

## What to record for each blot

Then open each image you are to read on its own, at full size, and record what you SEE.

1. `control`: "KO" or "KD", from the lane labels.
2. `lost`: is there a band in WT that is lost or reduced in the KO/KD lane?
   - "lost": clearly gone, or nearly gone.
   - "shifted": the band is replaced in the KO by a band at a slightly SMALLER size (a truncated
     protein). Treat as lost.
   - "obvious_partial": obviously reduced, with a clear residual left at the same position. You
     see it at a glance, without looking for it, and nobody shown the blot would argue. In a
     knockdown, a clear reduction is enough.
   - "ambiguous_partial": perhaps reduced; you would hesitate, or you had to look for it.
   - "none": nothing is lost or reduced (a barely visible WT smudge counts as none).
   A whole WT lane that is a little darker than the KO lane is uneven loading, not a band
   reduced: check the bands that should not change, and the Ponceau panel if there is one.
   If more than one band is lost, the strongest of them is "the lost band" below.
3. `lost_kda`: approximate size of that band from the ladder (number, or null).
4. `at_target`: "yes" if that band is at one of the gene's sizes you recorded, "no" if it is not,
   "unknown" if the gene has no recorded size, null if `lost` is "none".
5. `distinct`: true if, in the WT lane, the lost band is a clear band of its own. false if it is
   DROWNED: it cannot be picked out as a distinct band among the other bands or smear. A lost band
   that is weaker than other bands but still a clear, separate band is distinct (true).
6. `neighbour`: a band that STAYS in the KO and sits directly beside the lost band (just above or
   just below it, including the other half of a doublet):
   "none" | "weaker_or_equal" | "clearly_stronger" (stronger than the lost band was in WT).
7. `remaining`: everything else that stays in the KO/KD lane, away from the lost band:
   - "none_or_faint": nothing, or only FAINT bands (each clearly much weaker than the lost band
     was in WT), however many there are.
   - "clear": one or more clear bands stay, of any strength.
   In a KD, a residual band at the target's own position is expected: do not count it here.
8. `strongest_staying`: find the STRONGEST band that stays in the KO/KD lane, anywhere in the lane
   (including a neighbour, but not a residual at the lost band's own position). Compare it with how
   strong the lost band was in the WT lane:
   "none" (nothing clear stays) | "weaker" | "similar" | "stronger".
   Also give `strongest_staying_kda`, its approximate size (number, or null).
9. `interpretable`: only where `lost` is "obvious_partial" in a KNOCKOUT, otherwise null. true if,
   taking the whole blot together, you would be confident the reduced band is the target: it is a
   distinct band, the other bands are the same in both lanes, and it sits at the gene's size where
   one is recorded. false if the blot is busy or uneven enough that the reduction could be
   something else.
10. `r`: your overall result under the rules below: "S", "SO", "L" or "N".
11. `conf`: "high" or "low".
12. `why`: 15 words or fewer, naming the band sizes that decided it.

## The four results (apply in this order)

N  (Not supportive): no band is clearly lost. Any of:
     - nothing is lost or reduced (`lost` "none");
     - the reduction is uncertain (`lost` "ambiguous_partial");
     - in a KNOCKOUT, a band is reduced but still there (`lost` "obvious_partial") and it is
       drowned (`distinct` false), or a band that stays is stronger than it (`strongest_staying`
       "stronger", or `neighbour` "clearly_stronger"), or you could not read it as the target
       (`interpretable` false).
L  (Limited support): a band IS lost (or, in a knockdown, clearly reduced), but any of:
     - a band that stays is STRONGER than the lost band was (`strongest_staying` "stronger", or
       `neighbour` "clearly_stronger");
     - the lost band is drowned (`distinct` false).
SO (Supportive, other bands present): a distinct band is lost, nothing that stays is stronger than
   it, but something clear does stay: clear weaker or similar-strength bands (`remaining` "clear",
   `neighbour` "weaker_or_equal", or `strongest_staying` "similar"), or, in a KNOCKOUT, an obvious
   reduction with a residual that you can read as the target.
S  (Supportive): a distinct band is lost and everything that stays is faint.
In a KNOCKDOWN, a residual at the target's own position is expected and ignored, and a clear
reduction counts as lost.

## Worked examples

Read all the images in `anchors/` first. The file name gives the result: `S_*.png`, `SO_*.png`,
`L_*.png`, `N_*.png`. Use them to set what "faint", "clear", "stronger" and "directly beside" mean
in practice. `N_2` and `N_3` are the two cases to learn from: in `N_2` a band near 25 kDa is weaker
in the knockout but still there, on a blot full of stronger bands; in `N_3` the wild-type lane is
a little darker through a smear and no band of its own is gone. Both are Not supportive.

## Your task

Your batch directory (given in your instructions) holds `manifest.json`, the overview sheets and
the images to read. Write ONE JSON file, `answers.json`, in the batch directory:

{"genes": {"A": {"target_kda": [42, 28], "note": "15 words or fewer on how you decided"}, ...},
 "blots": {"<ID>": {"control": ..., "lost": ..., "lost_kda": ..., "at_target": ...,
                    "distinct": ..., "neighbour": ..., "remaining": ...,
                    "strongest_staying": ..., "strongest_staying_kda": ..., "interpretable": ...,
                    "r": ..., "conf": ..., "why": ...}, ...}}

Every group must appear once under "genes" and every ID you were given to read exactly once under
"blots". Read only those IDs in full; the others on a sheet are there for context. If a figure is
hard to read, still give your best answer with "conf": "low". Create or edit no other file. When
done, reply with one line: how many S, SO, L, N.
