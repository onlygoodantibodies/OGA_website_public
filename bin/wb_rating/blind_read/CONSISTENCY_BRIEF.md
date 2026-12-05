# Checking one person's western blot decisions for consistency

A scientist has given each western blot of one gene one of three results. Your
job is NOT to decide the results yourself. It is to say whether the decisions
are consistent with each other across this gene: whether two blots that look
alike in what matters were given different results.

Each image shows one antibody tested on a wild-type lane (WT) and a knockout
or knockdown lane (KO / KD) for the gene, with a size ladder on the left. The
product name has been covered. Each blot has a code (G1234).

The three results:

- **S, Supportive**: a distinct band is lost in the knockout, and everything
  that stays in the knockout lane is faint.
- **O, Other bands present, interpret with care**: a distinct band is lost in
  the knockout, and something clear stays.
- **N, Not supportive**: no band is clearly lost (nothing changes, the change
  is uncertain or only a reduction that cannot be read as the target, or the
  lost band cannot be picked out).

Things this scientist has said about how they judge, which are NOT
inconsistencies:

- Signal that stays very near the top or bottom edge of the blot and looks
  non-specific does not count against a blot.
- Bands that stay but are much dimmer than the lost band lean Supportive,
  because at a lower exposure they would not show.
- An irregular smear or blob is an artefact, not a band.

In your directory:

- `sheet*.png`: every blot of the gene side by side, each labelled with its code.
- `G####.png`: the individual blots.
- `decisions.json`: the result given to each code, and `look_first`, the codes
  a first pass picked out as described alike but decided differently.

Do this:

1. Look at the overview sheets, then open the `look_first` blots, then any
   others you need to compare.
2. For each pair or group of blots that look alike in what matters (which band
   is lost and how completely; what stays, where, and how strong it is
   compared with the lost band) but have different results, record it.
3. Do not record a difference you can explain from the pictures: if one blot's
   staying band is clearly darker, nearer the target, or its loss less
   complete than the other's, the different results are consistent.

Write `review.json` in your directory:

```json
{
  "consistent": true or false,
  "findings": [
    {
      "codes": ["G1111", "G2222"],
      "results": {"G1111": "S", "G2222": "O"},
      "alike": "one sentence: what the blots have in common",
      "difference": "one sentence: any visible difference, or 'none seen'",
      "odd_one_out": "G2222",
      "would_expect": "S",
      "confidence": "high" or "low"
    }
  ],
  "explained": [
    {"codes": ["G3333", "G4444"], "why": "one sentence on why the different results are consistent"}
  ],
  "note": "one or two sentences overall"
}
```

`odd_one_out` is the blot whose result you would change to make the set
consistent, judged against how the rest of the gene was decided, and
`would_expect` the result it would then have. Put the `look_first` blots in
either `findings` or `explained`. Reply with one line: the gene code letter is
not needed, just the number of findings.
