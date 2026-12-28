"""What changed in this API, as data a program can read.

**A consumer should be able to ask the API what changed, not only read about it
in API.md** (owner, 29 Sep 2026). 269 of the API's 357 all-time requests were
keyless and are deliberately never identified, so there is nobody to email; the
only channel that reaches every caller is the API itself. So this list is the
one source:

* ``API_VERSION`` (`core/api_schema.py`) is ``CURRENT``, so ``openapi.json``'s
  ``info.version`` cannot drift from the newest entry here;
* ``/api/v1/`` names the version and links ``/api/v1/changelog/``;
* ``/api/v1/changelog/`` serves these entries, newest first, and
  ``?since=2.2.0`` answers only what is newer than the version a client last
  saw;
* every ``/api/`` reply carries ``OGA-API-Version``, so a client notices a new
  version on a request it was making anyway (`OGA_website/api_version.py`).

API.md §12 is the prose; each entry here is the same release, one line per
change, and a test holds the two to the same version numbers.

``kind`` is one of ``added``, ``changed``, ``removed``, ``fixed`` — ``changed``
and ``removed`` are the two a client may have to act on, and ``action`` says
what to do when there is something to do.
"""
from __future__ import annotations

#: The western blot's three results (owner, 5 Dec 2026) — **held back until
#: go-live**: it joins ``CHANGELOG`` only while
#: ``recommendations.wb_three_results()`` is on. It went live on 5 Dec 2026,
#: before 3.0.0, so it is listed below 3.0.0 (``_published`` sorts by
#: version). Its API.md section sits between ``<!-- wb3:on -->`` markers for
#: the same reason (`core/views.py::unreleased_sections`).
WB_THREE_RESULTS_RELEASE = {
    "version": "2.9.0",
    "date": "2026-12-05",
    "summary": "A western blot result is one of three: Supportive, Other "
               "bands present (interpret data with care), or Not supportive. "
               "The middle one is a new value.",
    "changes": [
        {"kind": "added", "where": "oga_support[WB]",
         "what": "A new value, other_bands_present: a distinct band is lost "
                 "in the knockout and something clear stays. It is neither "
                 "supportive nor not supportive; the data needs to be "
                 "interpreted with care. Western blot only - IP, ICC-IF, FC "
                 "and IHC keep limited_support. It replaces both "
                 "\"supportive\" with a not-selective qualifier and "
                 "limited_support on a western blot.",
         "action": "If you switch on oga_support, add a case for "
                   "other_bands_present. A strictly generated client may "
                   "reject a value it has not seen; regenerate it from "
                   "openapi.json."},
        {"kind": "changed", "where": "oga_recommendations[WB]",
         "what": "An antibody in the middle western blot result now reads "
                 "not_recommended. Some read recommended before. "
                 "/changelog/ is the only notice keyless callers get.",
         "action": "Read oga_support rather than oga_recommendations."},
        {"kind": "changed", "where": "oga_display[WB].words",
         "what": "\"Other bands present, interpret data with care\" for the "
                 "middle result.",
         "action": "None."},
    ],
}

_RELEASED = [
    {
        "version": "3.3.0",
        "date": "2026-12-28",
        "summary": "What decides an immunoprecipitation and a flow cytometry "
                   "result changed, and published results were re-read "
                   "against it. No field or value was added or removed.",
        "changes": [
            {"kind": "changed", "where": "oga_support[IP] (meaning of "
                                         "supportive and limited_support)",
             "what": "Decided by the target band in the immunoprecipitate "
                     "lane against the starting-material lane, by eye, on "
                     "the blot as loaded: supportive is at least as strong, "
                     "limited_support is there but weaker, not_supportive is "
                     "no band of the target or only a trace. The unbound "
                     "fraction no longer decides it.",
             "action": "None, unless you cache oga_support: re-read it. "
                       "oga_result_changed_at dates each result that moved."},
            {"kind": "changed", "where": "oga_support[FC]",
             "what": "A flow cytometry result can now be limited_support: "
                     "the wild-type and knockout histograms are clearly "
                     "different peaks with a large overlap. It was only ever "
                     "supportive or not_supportive before.",
             "action": "If you treat a flow cytometry result as two-valued, "
                       "add a case for limited_support."},
        ],
    },
    {
        "version": "3.2.1",
        "date": "2026-12-18",
        "summary": "The methods text ends with a line citing YCharOS and "
                   "Only Good Antibodies by RRID. No field, key or value "
                   "changed.",
        "changes": [
            {"kind": "changed", "where": "oga_methods[].text, "
                                         "oga_methods_text (manifest and "
                                         "/pipeline-data/)",
             "what": "After \"Method as published in ...\" the text has one "
                     "more line: \"Antibody characterisation by YCharOS "
                     "(RRID:SCR_021331); data from the Only Good Antibodies "
                     "Project (RRID:SCR_029103).\" The manifest's ETag "
                     "changes with it.",
             "action": "None, unless you read the text's last line as the "
                       "report DOI: read oga_methods[].source instead."},
        ],
    },
    {
        "version": "3.2.0",
        "date": "2026-12-16",
        "summary": "When each result last changed: oga_result_changed_at on "
                   "/antibodies/ and /gene-detail/, result_changed_at on the "
                   "manifest. experiments[].control is never null.",
        "changes": [
            {"kind": "added", "where": "oga_result_changed_at",
             "what": "On every antibody in /antibodies/ and /gene-detail/: "
                     "when each result last changed after its figure was "
                     "published, keyed by application. An application is "
                     "present only where a change is recorded. Recording "
                     "began on 30 September 2026, so an absent application "
                     "means no recorded change, not that the result never "
                     "changed.",
             "action": "None. A client that keeps snapshots can compare "
                       "these dates instead of diffing every result."},
            {"kind": "added", "where": "result_changed_at (manifest)",
             "what": "The same date on every /manifest/ row with results, "
                     "null where no change is recorded; the last CSV column, "
                     "so no other column moves. manifest_version is 9. The "
                     "ETag changes when a date does.",
             "action": "None."},
            {"kind": "changed", "where": "experiments[].control",
             "what": "A figure released before September 2026 reads "
                     "\"knockout\" where it read null. Every knockdown among "
                     "those figures was marked from the lab records when the "
                     "field arrived, so a null was a knockout; the gene page "
                     "has always shown it as one.",
             "action": "None, unless you treated null as unknown."},
        ],
    },
    {
        "version": "3.1.4",
        "date": "2026-12-13",
        "summary": "Immunoprecipitation: Limited support says the antibody "
                   "captures the target but does not enrich it. No field, "
                   "value or level changed.",
        "changes": [
            {"kind": "changed", "where": "oga_qualifier, oga_display[IP]"
                                         ".qualifier and .sentence, the "
                                         "manifest's qualifier column",
             "what": "An immunoprecipitation's Limited support reads "
                     "\"captures the target but does not enrich it\" where "
                     "it read \"captures the target\"; the sentence is "
                     "\"Limited support - captures the target but does not "
                     "enrich it, under the consensus protocols\".",
             "action": "None, unless you matched on the old words."},
        ],
    },
    {
        "version": "3.1.3",
        "date": "2026-12-13",
        "summary": "Immunoprecipitation: a capture is any distinct band of "
                   "the target in the immunoprecipitate. No field, value or "
                   "wording changed.",
        "changes": [
            {"kind": "changed", "where": "oga_support[IP] (meaning of "
                                         "limited_support and "
                                         "not_supportive)",
             "what": "limited_support (\"captures the target\") is a "
                     "distinct band of the target in the immunoprecipitate, "
                     "even if weaker than the starting material, with the "
                     "unbound fraction not visibly depleted; it no longer "
                     "needs to be at least as strong as the starting "
                     "material. not_supportive (\"does not capture the "
                     "target\") is no band of the target, or only a trace. "
                     "supportive (\"enriches the target\") is unchanged: the "
                     "unbound fraction is depleted. Some results recorded as "
                     "not capturing will move to limited_support as they are "
                     "re-read.",
             "action": "None, unless you cache oga_support: re-read it."},
        ],
    },
    {
        "version": "3.1.2",
        "date": "2026-12-13",
        "summary": "Immunoprecipitation: every result is worded by what it "
                   "means. No field, value or level changed.",
        "changes": [
            {"kind": "changed", "where": "oga_display[IP].sentence; "
                                         "oga_qualifier, oga_display[IP]"
                                         ".qualifier and the manifest's "
                                         "qualifier column for limited "
                                         "support",
             "what": "The sentence names what each result means, followed "
                     "by \"under the consensus protocols\": supportive "
                     "\"enriches the target\" (the target is in the "
                     "immunoprecipitate and the unbound fraction is depleted "
                     "against the starting material), limited_support "
                     "\"captures the target\" (at least as strong as the "
                     "starting material, unbound fraction not visibly "
                     "depleted), not_supportive \"does not capture the "
                     "target\" (fainter than the starting material, or "
                     "absent; only where that was recorded - a not "
                     "supportive result reviewed unclear, or never judged, "
                     "reads \"Not supportive under the consensus "
                     "protocols\" alone). The limited-support qualifier "
                     "reads "
                     "\"captures the target\" where it read \"captures the "
                     "target, but not efficiently\".",
             "action": "None, unless you matched on the old sentence."},
        ],
    },
    {
        "version": "3.1.1",
        "date": "2026-12-07",
        "summary": "Immunoprecipitation: the words after Limited support "
                   "changed, and what each of the three results means is "
                   "written down. No field or value changed.",
        "changes": [
            {"kind": "changed", "where": "oga_qualifier, oga_display[IP]"
                                         ".qualifier and .sentence, the "
                                         "manifest's qualifier column",
             "what": "An immunoprecipitation's Limited support reads "
                     "\"captures the target, but not efficiently\" where "
                     "it read \"enriches the target, but not "
                     "significantly\". Supportive is an IP band much "
                     "stronger than the starting material with the unbound "
                     "lane lighter; limited_support an IP band at least as "
                     "strong as the starting material with the unbound "
                     "lane not lighter; not_supportive an IP band fainter "
                     "than the starting material, or absent. Twelve "
                     "published results were re-read against that on "
                     "7 Dec 2026 (four to supportive, eight to "
                     "not_supportive).",
             "action": "None, unless you matched on the old sentence."},
        ],
    },
    {
        "version": "3.1.0",
        "date": "2026-12-06",
        "summary": "never_released: a product tested before release that "
                   "the supplier never put on sale, told apart from a "
                   "discontinued one.",
        "changes": [
            {"kind": "added", "where": "/antibodies/, /gene-detail/ "
                                       "metadata.never_released; /manifest/ "
                                       "(JSON and CSV), /not-supportive/ "
                                       "never_released",
             "what": "A boolean. True where the product was characterised "
                     "before release and the supplier never sold it. Not a "
                     "withdrawal, so discontinued stays false on those rows. "
                     "In the manifest CSV it is the last column; "
                     "manifest_version is 8.",
             "action": "If you use discontinued to mean \"cannot be "
                       "bought\", read never_released as well."},
        ],
    },
    {
        "version": "3.0.0",
        "date": "2026-12-05",
        "summary": "No field, parameter, value or column says \"recommend\" "
                   "any more. OGA characterises antibodies; it does not "
                   "recommend them. Two legacy fields are removed and the "
                   "rest renamed, with no aliases.",
        "changes": [
            {"kind": "removed", "where": "/antibodies/, /gene-detail/ "
                                         "recommendations",
             "what": "The per-application booleans. oga_support carries the "
                     "same result and also tells not tested from not "
                     "supportive.",
             "action": "Read oga_support: supportive where this was true."},
            {"kind": "removed", "where": "/antibodies/, /gene-detail/ "
                                         "oga_recommendations",
             "what": "The three-valued result (recommended, not_recommended, "
                     "not_tested).",
             "action": "Read oga_support: recommended is supportive; "
                       "not_recommended is limited_support, not_supportive "
                       "or (western blot) other_bands_present; not_tested "
                       "is unchanged."},
            {"kind": "removed", "where": "/manifest/ (JSON and CSV), bulk "
                                         "archive manifest.csv, "
                                         "/not-supportive/ (JSON and CSV) "
                                         "oga_recommendation",
             "what": "The same three-valued result, one per row. In the "
                     "manifest CSV it was the column after "
                     "application_display, so every later column moves one "
                     "place left. manifest_version is 7.",
             "action": "Read oga_support. Read CSV columns by name."},
            {"kind": "changed", "where": "/antibodies/, /gene-detail/ "
                                         "gene_has_recommendations",
             "what": "Renamed gene_is_characterised: whether OGA has set "
                     "results for the gene. Same value. A characterised "
                     "gene need not have a supportive result (a western "
                     "blot at the middle result counts).",
             "action": "Read the new name."},
            {"kind": "changed", "where": "/antibodies/?recommended_only=",
             "what": "Renamed ?supportive_only=. The old name is refused "
                     "with 400 naming the new one, never ignored.",
             "action": "Send ?supportive_only=true."},
            {"kind": "changed", "where": "/genes/?has_recommendations=",
             "what": "Renamed ?is_characterised=. The old name is "
                     "refused with 400 naming the new one.",
             "action": "Send ?is_characterised=true (or false)."},
            {"kind": "changed", "where": "/genes/, /gene-detail/ "
                                         "has_recommendations",
             "what": "Renamed is_characterised. Same value.",
             "action": "Read the new name."},
            {"kind": "changed", "where": "/genes/ "
                                         "recommendations_by_application",
             "what": "Renamed supportive_by_application: per application, "
                     "how many of the gene's antibodies have a supportive "
                     "result.",
             "action": "Read the new name."},
            {"kind": "changed", "where": "/gene-detail/ "
                                         "supplier_summary[supplier]"
                                         ".recommended",
             "what": "Renamed supportive: antibodies with a supportive "
                     "result in at least one application.",
             "action": "Read the new name."},
            {"kind": "changed", "where": "/antibodies/, /genes/, "
                                         "/gene-detail/ "
                                         "recommendation_scope, /manifest/ "
                                         "scope.recommendation_scope",
             "what": "Renamed result_scope. Same sentence.",
             "action": "Read the new name."},
            {"kind": "changed", "where": "/manifest/ "
                                         "scope.includes_recommendations",
             "what": "Renamed includes_results.",
             "action": "Read the new name."},
            {"kind": "changed", "where": "/pipeline-data/ "
                                         "provisional_recommendation",
             "what": "Renamed provisionally_supportive: the queued figure's "
                     "held result is supportive. Still unpublished and not "
                     "applied to the antibody.",
             "action": "Read the new name."},
            {"kind": "changed", "where": "/report-issue/ issue_type",
             "what": "The value recommendation is now result. The old value "
                     "is refused with 400.",
             "action": "Send issue_type: result."},
            {"kind": "changed", "where": "GET /",
             "what": "The oga_recommendations vocabulary block is now "
                     "oga_support, listing the result values and what each "
                     "means.",
             "action": "Read the new name."},
        ],
    },
    {
        "version": "2.8.1",
        "date": "2026-11-27",
        "summary": "Every tested result's sentence names the protocols it "
                   "was obtained under.",
        "changes": [
            {"kind": "changed", "where": "oga_display[application].sentence",
             "what": "The rung is followed by \"under the consensus "
                     "protocols\", e.g. \"Supportive under the consensus "
                     "protocols - detects the target, but is not selective\". "
                     "Never on Not tested. words, qualifier and every "
                     "controlled value are unchanged.",
             "action": "None, unless you parse sentence: read words and "
                       "qualifier instead."},
        ],
    },
    {
        "version": "2.8.0",
        "date": "2026-11-12",
        "summary": "A tab-separated file mapping every gene with data to its "
                   "UniProt accession, for UniProt's cross-references.",
        "changes": [
            {"kind": "added", "where": "/uniprot/",
             "what": "Needs no key. One row per gene /genes/ lists: "
                     "uniprot_accession, gene, antibodies (the same number "
                     "as antibody_count), suppliers (distinct suppliers of "
                     "those antibodies) and url (the gene page). The "
                     "accession is blank where none is on file. Columns are "
                     "only ever added at the end."},
        ],
    },
    {
        "version": "2.7.0",
        "date": "2026-10-03",
        "summary": "A notice that the western blot criteria are being "
                   "re-evaluated travels with every response that carries "
                   "results.",
        "changes": [
            {"kind": "added",
             "where": "/antibodies/, /genes/, /gene-detail/, /manifest/ "
                      "(scope), /not-supportive/",
             "what": "application_notes: temporary notices keyed by "
                     "application, on the envelope beside "
                     "recommendation_scope. WB carries one now: the criteria "
                     "for support in western blot are being re-evaluated. "
                     "Empty when no notice is in force.",
             "action": "Show the sentence beside that application's "
                       "results. No verdict values changed."},
        ],
    },
    {
        "version": "2.6.0",
        "date": "2026-10-02",
        "summary": "Pre-release figures carry the methods paragraph they "
                   "will be published with.",
        "changes": [
            {"kind": "added", "where": "/pipeline-data/",
             "what": "oga_methods_text on each figure: the Copy methods "
                     "paragraph it will carry once released. Filled where "
                     "provisional_recommendation is true and the methods are "
                     "entered; empty otherwise. Unpublished, like the figure."},
        ],
    },
    {
        "version": "2.5.0",
        "date": "2026-10-01",
        "summary": "The manifest carries the methods paragraph for each "
                   "supportive figure, and the paragraph names only the "
                   "secondary antibody matching the primary's host.",
        "changes": [
            {"kind": "added", "where": "/manifest/ (JSON and CSV), bulk archive manifest.csv",
             "what": "oga_methods_text: the Copy methods paragraph for that "
                     "figure, the same text as oga_methods[application].text. "
                     "Empty where the result is not supportive; the last CSV "
                     "column, so positional readers keep their indices. "
                     "manifest_version is 6, so a held ETag is told once."},
            {"kind": "changed", "where": "oga_methods.text, oga_methods_text",
             "what": "Where a report lists several secondary antibodies, the "
                     "paragraph names the one raised against the primary's "
                     "host species (and its concentration, where the report "
                     "gives one per species); figure references and the "
                     "extraction's notes are no longer printed.",
             "action": "None: the field is the same text, written better."},
        ],
    },
    {
        "version": "2.4.0",
        "date": "2026-09-30",
        "summary": "oga_methods: how each supportive published figure was "
                   "made, per application, with the paragraph the website's "
                   "Copy methods button copies.",
        "changes": [
            {"kind": "added", "where": "/antibodies/, /gene-detail/",
             "what": "oga_methods, keyed by application like oga_support: "
                     "text (the methods paragraph, citing the report DOI), "
                     "amount (this antibody's dilution or amount), "
                     "amount_basis (report_named, report_protocol, "
                     "report_general or lab_record), source (the DOI) and "
                     "conditions (the run's conditions as the report states "
                     "them). Present only where the result is supportive and "
                     "there is a methods record, so a key appears when a "
                     "result is regraded to supportive. An absent key says "
                     "nothing about the antibody."},
        ],
    },
    {
        "version": "2.3.0",
        "date": "2026-09-29",
        "summary": "?application= refuses a value it does not know, and accepts "
                   "the everyday names for the five applications.",
        "changes": [
            {"kind": "changed", "where": "/antibodies/?application=",
             "what": "An unrecognised value is refused with 400 and the list of "
                     "accepted values. It was silently ignored, so "
                     "?application=IF returned every antibody unfiltered, "
                     "indistinguishable from a real answer.",
             "action": "If you send ?application=, check for a 400. Use WB, IP, "
                       "ICC-IF, FC or IHC, or one of the aliases below."},
            {"kind": "added", "where": "/antibodies/?application=",
             "what": "Everyday names are accepted and mapped to the five codes: "
                     "IF, ICC, immunofluorescence and immunocytochemistry → "
                     "ICC-IF; western blot → WB; immunoprecipitation → IP; flow, "
                     "flow cytometry and FACS → FC; immunohistochemistry → IHC. Case, "
                     "spaces and punctuation are ignored."},
            {"kind": "added", "where": "/antibodies/",
             "what": "application_filter: the code the reply was filtered on, "
                     "or null — so a client can see what its parameter was read "
                     "as."},
            {"kind": "added", "where": "/changelog/",
             "what": "This changelog, as JSON. ?since=<version> answers only "
                     "what is newer. No key needed."},
            {"kind": "added", "where": "every /api/ reply",
             "what": "An OGA-API-Version header, so a client notices a new "
                     "version on a request it was making anyway."},
            {"kind": "fixed", "where": "every endpoint taking X-API-Key",
             "what": "A key that is not a UUID is refused with 403, like any "
                     "other wrong key. It was a 500."},
            {"kind": "fixed", "where": "/changelog/?since=",
             "what": "A version newer than the current one is refused with 400. "
                     "It answered up_to_date: true."},
            {"kind": "changed", "where": "supplier-scoped keys",
             "what": "A manufacturer's key matches its supplier by name "
                     "ignoring case and punctuation, and every record filed "
                     "under that supplier's display name, so a vial filed "
                     "under a second spelling of the supplier is no longer "
                     "missing from its feed."},
        ],
    },
    {
        "version": "2.2.0",
        "date": "2026-09-26",
        "summary": "IHC (on cell pellets, not tissue) joins as a fifth "
                   "application.",
        "changes": [
            {"kind": "added", "where": "/antibodies/",
             "what": "An IHC key in oga_support, oga_display, "
                     "oga_recommendations, oga_qualifiers and recommendations."},
            {"kind": "changed", "where": "experiment_type, manifest application, "
                                         "?application=, /not-supportive/, "
                                         "/gene-progress/",
             "what": "IHC is a new enum value.",
             "action": "Regenerate a client built strictly from openapi.json, "
                       "and decide what to do with IHC where you switch on the "
                       "application."},
            {"kind": "changed", "where": "/manifest/",
             "what": "Body version 5: rows include IHC figures. No column "
                     "changed."},
        ],
    },
    {
        "version": "2.1.0",
        "date": "2026-09-14",
        "summary": "oga_support: the four-rung result as a controlled value.",
        "changes": [
            {"kind": "added", "where": "/antibodies/, /manifest/, /not-supportive/",
             "what": "oga_support: supportive, limited_support, not_supportive, "
                     "not_tested. The CSV carries it as the last column."},
            {"kind": "added", "where": "/antibodies/",
             "what": "oga_display and oga_qualifiers documented (shipped "
                     "since 12 Sep)."},
            {"kind": "removed", "where": "/antibodies/ oga_display.verdict",
             "what": "The legacy value, duplicated from oga_recommendations.",
             "action": "Read oga_support (or oga_recommendations)."},
        ],
    },
    {
        "version": "2.0.0",
        "date": "2026-08-07",
        "summary": "verdicts removed; ?gene= on /manifest/; conditional "
                   "requests fixed.",
        "changes": [
            {"kind": "removed", "where": "/antibodies/ verdicts",
             "what": "A deprecated alias of oga_recommendations.",
             "action": "Read oga_recommendations or oga_support."},
            {"kind": "added", "where": "/manifest/?gene=",
             "what": "Mirror part of the dataset incrementally."},
            {"kind": "fixed", "where": "If-None-Match",
             "what": "Weak comparison, so a reconnect is answered 304."},
        ],
    },
]

def _published():
    """Newest first, by version — the switched release (2.9.0) sits below
    3.0.0, which shipped after it went live."""
    from core.recommendations import wb_three_results
    entries = ([WB_THREE_RESULTS_RELEASE] if wb_three_results() else []) + _RELEASED
    return sorted(entries, reverse=True,
                  key=lambda e: tuple(int(p) for p in e["version"].split(".")))


CHANGELOG = _published()
CURRENT = CHANGELOG[0]["version"]


def _as_tuple(version: str):
    try:
        return tuple(int(p) for p in version.strip().split("."))
    except ValueError:
        return None


def since(version: str):
    """The entries newer than ``version``, or None if it is not a version."""
    wanted = _as_tuple(version)
    if wanted is None:
        return None
    return [e for e in CHANGELOG if _as_tuple(e["version"]) > wanted]
