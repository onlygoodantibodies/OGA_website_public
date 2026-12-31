"""What each public OGA tool is called, what kind of thing it is, and who it is for.

The one reader for a tool's **name**, its **one-line description** and its
**audience**. The Tools page, the home page, the Academy home, the roadmap and
the four adoption guides print these through ``{{ oga_tools.<key>.name }}``
(``context_processors.oga_tools``), so a rename is one line here.

Before this (5 Dec 2026) each page typed its own: the Selection Tool was also
"Antibody & Controls Selection Support" and, four months after the planner it
replaced was retired, still "the Validation Planner" on four pages; the
Framework had five names; and a document to read, a community programme and
seven interactive tools sat on the Tools page as ten identical cards.

Three rules the wording holds to:

* **OGA characterises antibodies; it does not validate or recommend them.** A
  description says what the data is, never that it proves an antibody.
  "Validation" stays in the Validation Record and the Validation Planning
  Framework, where it is the reader's own work.
* **The kind is part of the name's meaning.** A ``TOOL`` is something you open
  and use; ``DATA`` is OGA's results reaching you somewhere else, with nothing
  to open; ``GUIDANCE`` is a document to read; a ``PROGRAMME`` is people.
* **The public API and the Data Portal are two entries.** Two read feeds answer
  anyone with no key (``core/api_usage.py::SERVED_WITHOUT_KEY``); the portal
  and the rest of the API are by key. One card for both said "Access is by
  key" over the half that needs none.

``name`` is what our own pages print. ``full_name`` carries "OGA" for text read
out of context: the paste-ready policy blocks in the guides, and the paper.
``url`` is a URL *name*; no address changes when a tool is renamed here.
``RETIRED_NAMES`` is what ``tests_tool_names`` refuses on a public page.
"""
from __future__ import annotations

from dataclasses import dataclass

TOOL, DATA, GUIDANCE, PROGRAMME = 'tool', 'data', 'guidance', 'programme'

KIND_HEADINGS = {
    TOOL: ('Tools', 'Things you open and use.'),
    DATA: ('OGA data where you already work',
           'OGA results delivered into other systems. Nothing to install or open.'),
    GUIDANCE: ('Guidance to read',
               'Written guidance. These are documents, not interactive tools.'),
    PROGRAMME: ('Programmes and community', 'People, training and peer support.'),
}


@dataclass(frozen=True)
class Tool:
    key: str
    kind: str
    name: str
    description: str
    audience: str
    url: str = ''
    full_name: str = ''
    action: str = 'Open'
    icon: str = ''
    status: str = ''          # e.g. "Early release"; blank for none

    def __post_init__(self):
        if not self.full_name:
            object.__setattr__(self, 'full_name', self.name)


TOOLS = (
    Tool('database', TOOL, 'OGA Antibody Database',
         'Search independent, knockout-controlled characterisation data for an '
         'antibody or gene, by application.',
         'Any researcher choosing an antibody',
         url='home', action='Search the database', icon='🔬'),
    Tool('selection', TOOL, 'Antibody Selection Tool',
         'Answer a few questions about your target and application to get a '
         'downloadable plan: the antibodies with supportive characterisation '
         'data, and the controls to run.',
         'Researchers and grant applicants',
         url='selector:tool', full_name='OGA Antibody Selection Tool',
         action='Open the Selection Tool', icon='🧭', status='Early release'),
    Tool('record', TOOL, 'Validation Record',
         'A short form recording which antibody you used, what for, and the '
         'controls you ran, ready for a grant application or supplementary '
         'material.',
         'Authors, grant applicants and grantees',
         url='validation_record', full_name='OGA Validation Record',
         action='Open the Validation Record', icon='📝'),
    Tool('extension', TOOL, 'OGA Browser Extension',
         'Marks the antibodies cited on a journal or preprint page with OGA\'s '
         'result for the application they were used in.',
         'Readers, reviewers and editors',
         url='extension', action='Get the browser extension', icon='🔎',
         status='Early release'),
    Tool('connector', TOOL, 'OGA AI Connector',
         'Connects the OGA database to your own AI assistant, so it can check '
         'how antibodies performed when it answers a biology question or reads '
         'a paper, and report which specificity controls a paper shows.',
         'Readers, reviewers, editors and funding panels',
         url='connect_your_ai', action='Connect your AI', icon='🤖',
         status='Early release'),
    Tool('academy', TOOL, 'OGA Academy',
         'Free, self-paced e-learning on antibody selection and validation, '
         'with certificates anyone can verify.',
         'Researchers and students, and institutions that require training',
         url='academy:academy_home', action='Go to the Academy', icon='🎓'),
    Tool('public_api', TOOL, 'OGA Public API',
         'Open JSON feeds of every gene and antibody with characterisation '
         'data, with OGA\'s result for each application. No key and no '
         'sign-up.',
         'Developers, registries and anyone building on the data',
         url='data_access', action='Read the API guide', icon='🌐'),
    Tool('portal', TOOL, 'OGA Data Portal',
         'For organisations with a key: browse and bulk-download the published '
         'figures and results, see your own products together, and keep a '
         'catalogue in step through the keyed API.',
         'Antibody manufacturers and data partners',
         url='data_access', action='About the Data Portal', icon='🔌'),

    Tool('europepmc', DATA, 'OGA annotations in Europe PMC',
         'Links from the antibody identifiers printed in an article to OGA\'s '
         'characterisation data for that antibody. Available through the '
         'Europe PMC Annotations API; not yet shown on the Europe PMC website.',
         'Publishers, text miners and anyone building on Europe PMC',
         icon='🔗'),

    Tool('framework', GUIDANCE, 'Validation Planning Framework',
         'A written guide to how much validation a scientific question needs, '
         'and which controls match it.',
         'Researchers, supervisors and reviewers',
         url='validation_framework', full_name='OGA Validation Planning Framework',
         action='Read the Framework', icon='📐'),
    Tool('guides', GUIDANCE, 'Adoption Guides',
         'Four web pages, one each for institutions, funders, publishers and '
         'manufacturers, setting out what each can do to act on the Delphi '
         'consensus, with paste-ready policy text.',
         'Policy leads in each group',
         url='roadmap', full_name='OGA Adoption Guides',
         action='See all four', icon='🏛️'),

    Tool('champions', PROGRAMME, 'Antibody Champions',
         'An NC3Rs and OGA programme training early-career researchers to run '
         'antibody workshops in their own institutions.',
         'Institutions and early-career researchers',
         url='champions', action='Meet the Champions', icon='🤝'),
)

BY_KEY = {t.key: t for t in TOOLS}

#: The four Adoption Guides, in the order every page lists them.
GUIDES = (
    ('Institutions', 'roadmap_institutions'),
    ('Funders', 'roadmap_funders'),
    ('Publishers', 'roadmap_publishers'),
    ('Manufacturers', 'roadmap_manufacturers'),
)

#: Names a public page must not print any more, each with what replaced it.
#: Matched case-insensitively against rendered text (`tests_tool_names`).
RETIRED_NAMES = {
    'Validation Planner': 'Antibody Selection Tool',
    'Selection Support': 'Antibody Selection Tool',
    'Antibody & Controls Selection Tool': 'Antibody Selection Tool',
    'OGA Planning Framework': 'Validation Planning Framework',
    'Framework for Planning Antibody Validation': 'Validation Planning Framework',
    'Validation Recorder': 'Validation Record',
    'Adoption Guidance': 'Adoption Guides',
    'Data Portal & API': 'OGA Public API / OGA Data Portal',
}


def grouped():
    """``[(kind, heading, blurb, [Tool, …]), …]`` in the order the Tools page draws."""
    return [(kind, *KIND_HEADINGS[kind], [t for t in TOOLS if t.kind == kind])
            for kind in (TOOL, DATA, GUIDANCE, PROGRAMME)]
