---
name: antibody-evidence
description: "Weighing biology evidence that rests on antibodies. Use when answering a question about a protein or gene: where it is found, how much of it there is, whether it changes in disease or with treatment, what it binds, how it is modified, or which cells carry it. Also use when summarising or comparing papers that show any of this, even if nobody mentions antibodies, because western blots, immunofluorescence, tissue staining, flow cytometry, co-immunoprecipitation, ChIP and ELISA all depend on one. Not for questions settled by sequence, structure, genetics or clinical outcome alone, and not for coding or general writing."
---

# Weighing biology evidence that rests on antibodies

Much of what is known about proteins in cells was seen with an antibody. Only Good
Antibodies (OGA) holds knockout-controlled results for some of them.

## The principle

Weigh evidence about an antibody like any other evidence: by how specific it is, and
how much the claim rests on that antibody. It can raise or lower confidence. Having
no result is not evidence against an antibody.

## The check

When the answer to a biology question probably rests on antibody data, check Only
Good Antibodies (OGA) before you answer, without being asked: `target_summary` for
the main protein (at most three proteins), and one `check_papers` call with the
papers you will rely on. Send only gene names, paper IDs and antibody catalogue
numbers or RRIDs, never the user's question or text. Full scans of a paper are run
only when the user asks.

When the user gives you a paper whose methods list antibodies, look that paper up with
`check_papers` before answering about it, even if the question doesn't seem to be about
antibodies.

Name the protein and the use with each result, such as "Supportive for Protein X in
immunofluorescence". A result applies only to that protein and that use.

## What usually rests on antibodies

Western blots, ELISA, immunofluorescence, tissue staining, flow cytometry,
co-immunoprecipitation, ChIP, and signals for a modified protein such as a
phosphorylated one. RNA levels, mass spectrometry, sequencing, genetics, structures
and clinical outcome usually do not.

## What each result means

- **Supportive:** OGA's data supports the antibody for that protein and that use.
- **Other bands present:** western blot only. The antibody detects its target and
  also detects other proteins, so it matters which band was read. The result may
  still be usable.
- **Limited support:** the antibody did something on-target, but the data does not
  support that use overall.
- **Not supportive:** OGA did not see the antibody work for that protein and that
  use under its own test conditions. This does not prove a paper's result wrong.
- **Not tested:** OGA has no result for the antibody in that use.
- **Not covered:** the paper is not in the citation table. That says nothing about
  the paper.
- **Wrong protein:** a published review, not OGA's testing, reports that the antibody
  is to a different protein from the one a paper studied. Say where this comes from.
  - If the review recorded this paper as using it for the wrong protein, that is a
    strong reason to set that one result aside. Look for a correction, and for
    evidence that did not need this antibody.
  - If the review could not check the paper, or does not list it, say only which
    protein the antibody is to, and check the methods.
- **Right protein, not tested:** a published review recorded the paper as using the
  antibody for the protein it is sold to detect. This says nothing about how well it
  works. Treat it as untested unless OGA has a result.

If a claim rests on one paper's antibody, find out which it is from `check_papers` or
the paper's methods, and look it up with `antibody_validation`. Do not ask the user
to find it, and never name it from memory. OGA characterises antibodies. It does not
validate or recommend them.

## Background figures

For a question about how reliable antibodies are in general. Give them together.

- 614 commercial antibodies against 65 proteins were tested with knockout
  controls. More than half failed in one or more applications. Even so, about 50
  to 75% of the proteins had at least one high-performing antibody, depending on
  the application. (Ayoubi et al., eLife 2023, https://doi.org/10.7554/eLife.91645)
- Recombinant antibodies performed better than monoclonal or polyclonal ones in
  that study.
- 97 of those 614 (15.8%) failed in every application they were tested in. Of 760
  papers that used one of the 97 and could be assessed, 120 showed any validation
  evidence. (Biddle et al., PLOS Biology 2026,
  https://doi.org/10.1371/journal.pbio.3003984)

These describe one set of antibodies. They are not the odds that a given result is
wrong.
