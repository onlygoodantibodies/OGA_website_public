"""Template context every surface that draws a recommendation needs.

``core/templates/core/_recommendation_caveat.html`` is the one wording, and it
reads ``scope_note_html`` and ``consensus_protocol_url`` from here.

Supplying them from a context processor rather than from each view *is* the
point. The caveat is owed by six surfaces across two apps — the gene pages, the
portal, the embeddable card, ``/data-access/``, ``/extension/`` and the
selection tool — and four of them had grown their own hand-typed copy of the
sentence, which is how one of them (the gene page) came to be saying something
different from the other three. A view that forgot to pass the value would
render the include **blank**: a caveat silently absent on a page that looks like
it has one, which is worse than never having added it.

Two constants and no query, so it costs a dict on every request.
"""
from __future__ import annotations

from django.utils.html import escape, format_html

from . import recommendations as R


def _emphasised(note, fragment):
    """``note`` with ``fragment`` in bold, escaped, for a template to print.

    The markup is applied here rather than in ``recommendations``, which is
    Django-free and whose strings travel into JSON on the API, the archive and
    the extension index — a ``<strong>`` in a data field is a tag a consumer has
    to strip.

    A fragment that is not in the note leaves the note **whole and unemphasised**
    rather than raising. A caveat is owed on every one of these pages, and the
    reader of a sentence that lost its bold has still read the sentence; a page
    that 500s has read nothing. `tests_recommendation_caveat` is what makes that
    a visible failure instead of a silent one, since nothing on screen could say
    the emphasis had stopped being drawn.
    """
    before, found, after = note.partition(fragment)
    if not found:
        return escape(note)
    return format_html('{}<strong>{}</strong>{}', before, found, after)


_WB_RESULTS_ADDRESS = 'onlygoodantibodies.co.uk' + R.WB_RESULTS_URL
#: Every address a fact may print, and the page it links to.
_LINKED_ADDRESSES = {
    _WB_RESULTS_ADDRESS: R.WB_RESULTS_URL,
    'onlygoodantibodies.co.uk' + R.USING_THE_DATA_URL: R.USING_THE_DATA_URL,
}


def emphasised_for(app, text):
    """``text`` (a sentence about ``app``) with that application's interim
    notice phrase in bold, escaped — or just escaped when it has none. The
    western blot results page's address, where a sentence prints it, is a
    link (``R.WB_THREE_RESULTS_FACT``)."""
    for address, url in _LINKED_ADDRESSES.items():
        if address in text:
            before, _, after = text.partition(address)
            return format_html('{}<a href="{}">{}</a>{}', before, url,
                               address, after)
    fragment = R.INTERIM_EMPHASIS.get(app, '')
    return _emphasised(text, fragment) if fragment else escape(text)


def recommendation_scope(request):
    """What an OGA recommendation does and does not cover, plus the protocols."""
    return {
        'scope_note': R.SCOPE_NOTE,
        # The western blot's three results — the go-live switch, for the
        # hand-written pages that describe the scale (owner, 5 Dec 2026).
        'wb_three_results': R.wb_three_results(),
        'wb_results_url': R.WB_RESULTS_URL,
        'other_bands_words': R.OTHER_BANDS_WORDS,
        # The same sentence with the clause about the reader's own experiment
        # in bold — `SCOPE_EMPHASIS` says why that clause and not another. Drawn
        # by `_recommendation_caveat.html`; `scope_note` stays beside it as the
        # plain text, for anything that is not HTML.
        'scope_note_html': _emphasised(R.SCOPE_NOTE, R.SCOPE_EMPHASIS),
        'consensus_protocol_url': R.CONSENSUS_PROTOCOL_URL,
        # "under the consensus protocols" — for the portal, whose label prints
        # the rung alone and so cannot take it from `sentence` (owner, 27 Nov
        # 2026: the manufacturers read their results there).
        'conditions_qualifier': R.CONDITIONS_QUALIFIER,
        # The per-application caveats, as a plain list of sentences.
        #
        # Not the dict: `APPLICATION_SCOPE` is keyed on 'ICC-IF', and a Django
        # template cannot index a dict on a key with a hyphen in it — the page
        # would render blank, which is the same silent-absence failure this
        # whole module exists to prevent. Each sentence names its own
        # application ("Immunofluorescence results are ..."), so nothing is lost
        # by dropping the key, and a second application gaining one needs no
        # template change anywhere.
        'application_scope_notes': [emphasised_for(app, note) for app, note
                                    in R.APPLICATION_SCOPE.items()],
        # The half of those sentences that is a fact about the application
        # rather than a pointer at the gene page — for the gene page itself,
        # which is what the other half points at. `APPLICATION_FACT`'s own
        # comment says why the two are separable; an application with nothing
        # specific to say is absent from it, so this list is usually one
        # sentence long and is sometimes empty.
        'application_facts': [emphasised_for(app, R.APPLICATION_FACT[app])
                              for app in R.APPLICATIONS
                              if app in R.APPLICATION_FACT],
        # Temporary notices (`R.INTERIM_NOTES`), for the surfaces that draw them
        # as a banner rather than under a column: the portal and the embed card.
        'interim_notes': [emphasised_for(app, note)
                          for app, note in R.INTERIM_NOTES.items()],
    }


def search_index_version(request):
    """``?v=`` for the search box's gene list — see
    `OGA_website/edge_cache.py::INDEX_VERSION_KEY`. Two templates draw a search
    box, and a value each view had to remember is the one somebody forgets."""
    from OGA_website import edge_cache

    return {'search_index_version': edge_cache.index_version()}


def oga_tools(request):
    """Each public tool's name, one-liner and audience, as ``oga_tools.<key>``.

    From `core/tools.py`, the one reader. A context processor for the reason
    above: a dozen pages across three apps name these tools, and a view that
    forgot to pass them would print a blank where a name belongs.
    """
    from . import tools
    return {'oga_tools': tools.BY_KEY}


def resource_citation(request):
    """OGA's and YCharOS's RRIDs, as ``oga_cite.<name>``, for the footer, the
    citation section of `/data-access/` and the portal's zip. From
    `core/citing.py`, the one reader; a context processor because the footer
    is on every public page and a view that forgot it would print a blank."""
    from . import citing
    return {'oga_cite': {
        'oga_name': citing.OGA_NAME,
        'oga_rrid': citing.OGA_RRID,
        'oga_url': citing.resolver_url(citing.OGA_RRID),
        'oga_citation': citing.OGA_CITATION,
        'ycharos_name': citing.YCHAROS_NAME,
        'ycharos_rrid': citing.YCHAROS_RRID,
        'ycharos_url': citing.resolver_url(citing.YCHAROS_RRID),
        'ycharos_citation': citing.YCHAROS_CITATION,
        'line': citing.CITATION_LINE,
        # For a gene whose report has no DOI yet (`citing.early_release`).
        'toolbox_url': citing.TOOLBOX_URL,
        'toolbox_title': citing.TOOLBOX_TITLE,
        'fairsharing_url': citing.FAIRSHARING_URL,
    }}
