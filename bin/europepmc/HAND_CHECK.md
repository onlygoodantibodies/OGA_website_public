# Brief for a reader (one per chunk file)

Hand this to a general-purpose subagent, one per `chunkN.json` from `triage.py`,
with the two paths filled in. It is the brief every 5 Dec 2026 reading used.

---

You are checking proposed text annotations before they are published on Europe
PMC (they become public, so precision matters). Each item is one place in a
scientific paper where a builder proposes to mark an antibody identifier (a
catalogue number or RRID, shown in [[double brackets]] inside `context`) as
being a specific commercial antibody, given in `antibody` (supplier, catalogue
number, RRID, target gene; `target_names` lists the gene's other names and
protein names from UniProt).

Bare 4–5 digit numbers (Cell Signaling's, e.g. 9532 or #9532S) are risky: the
same digits can be another supplier's code, a dilution, a lot, a figure or
reference number. `MAB####` is used by both R&D Systems (Bio-Techne) and
Millipore/Chemicon, so check which supplier the text names.

Read CHUNK_PATH (a JSON list). For EVERY item decide:
- "right": the bracketed text refers to that antibody (a use or a mention).
  Same code with a compatible target (gene, protein name, common name such as
  p53/Nrf2/LC3/p62/α-tubulin/TDP-43, or the antibody's clone), or the supplier
  matches, or nothing contradicts it in an antibody list or table. Resellers and
  parents count as the supplier: Wuhan Sanying = Proteintech, Bethyl =
  Proteintech, Novus/R&D = Bio-Techne, Merck/Sigma/Millipore/Chemicon =
  MilliporeSigma, Epitomics = Abcam, New England Biolabs resells Cell Signaling.
- "wrong": something else — another supplier's product with the same code, an
  antibody against a clearly different target, a cell line, strain, number,
  dilution, lot or reference. A different target counts only if the text ties
  THIS code to a different protein, not merely names one nearby.
- "unsure": the context does not let you tell.
Judge only from the context given; do not use the network.

Write VERDICTS_PATH as {"<key>": {"v": "right|wrong|unsure", "why": "<a few
words, required for wrong/unsure>"}} covering every key. Change no other file.
Reply with the counts and every wrong or unsure item: key, catalogue, why.
