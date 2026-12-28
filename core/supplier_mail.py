"""The email a manufacturer is sent: who it goes to, what it says, what is attached.

``core/supplier_digest.py`` builds the facts; this writes the message; the
command ``supplier_mailing`` decides when. Kept apart so the words can be read
and tested without a database, and so the command stays about cadence.

Three decisions.

**The key is never in the email.** It goes to several people and to OGA's own
copies, and it is forwarded. The email links to ``/data-access/key/``, which
sends the organisation's one shared key to whoever asks from its own domain.

**The competitor-view screenshot rides in the first few emails only**
(``SCREENSHOT_EMAILS``) as a reminder of what the portal is. By the fourth
email a reader either uses the portal or does not, and an image they have
already seen three times is just noise in their inbox.

**Every number in the body is the attachment's own**, read off the same
``Digest``, so the sentence and the spreadsheet cannot disagree.
"""
from __future__ import annotations

from email.mime.image import MIMEImage
from html import escape
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

from . import supplier_digest as SD

#: How many emails to one organisation carry the screenshot.
SCREENSHOT_EMAILS = 3

#: The screenshot of the portal's *Compare suppliers* tab.
SCREENSHOT = Path(__file__).resolve().parent / 'static' / 'core' / 'email' / 'portal_compare_suppliers.png'
SCREENSHOT_CID = 'oga-portal-compare'

PORTAL_URL = f'{SD.BASE_URL}/portal/'
KEY_URL = f'{SD.BASE_URL}/data-access/key/'


def recipients(consumer):
    """``(to, cc)`` — the contacts on file, then OGA's own copies on Cc."""
    contacts = list(consumer.contacts.filter(is_active=True))
    to = [c.email for c in contacts if c.role == c.TO]
    cc = [c.email for c in contacts if c.role == c.CC]
    for addr in getattr(settings, 'SUPPLIER_MAILING_CC', []):
        if addr.lower() not in {a.lower() for a in to + cc}:
            cc.append(addr)
    return to, cc, contacts


def subject(digest):
    name = digest.consumer.name
    if digest.since is None:
        return f'{name}: your antibody results from Only Good Antibodies'
    return f'{name}: new Only Good Antibodies results since {digest.since.sent_at:%d %B}'


def _greeting(contacts, any_role=False):
    first = [c.name.split()[0] for c in contacts
             if (any_role or c.role == c.TO) and c.name.strip()]
    if not first:
        return 'Hello,'
    if len(first) == 1:
        return f'Dear {first[0]},'
    return 'Dear ' + ', '.join(first[:-1]) + f' and {first[-1]},'


#: How many changed or removed results the body names before pointing at the sheet.
LISTED = 15


def _label(row):
    gene = f"{row['gene']} " if row['gene'] else ''
    return f"{gene}{row['catalogue_number']} ({row['application']})"


def _plural(n, word, plural=None):
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def _new_since(digest):
    """``" (6 of them new since our last email)"`` — so the pending total and
    the opening line's count of *new* figures do not read as disagreeing."""
    if digest.since is None:
        return ''
    new = len(set(digest.changes.get('new_pending', [])) & {p['id'] for p in digest.pending})
    if not new or new == len(digest.pending):
        return ''
    return f" ({new} of them new since our last email)"


def paragraphs(digest, review, with_screenshot):
    """The body as a list of ``(kind, text)`` — one writer for both HTML and plain text.

    ``kind`` is ``p`` (paragraph), ``li`` (bullet), ``button`` (text|url),
    ``img`` or ``small``.
    """
    name = digest.consumer.name
    out = []
    first_day, last_day, review_genes = review or (None, None, [])
    theirs = sorted(set(review_genes) & set(digest.genes))

    if digest.since is None:
        if review_genes:
            line = (f"All the genes from our latest review are now live on the "
                    f"site: {', '.join(review_genes)}.")
            if theirs:
                line += (f" {_plural(len(theirs), 'of them includes', 'of them include')} "
                         f"{name} antibodies: {', '.join(theirs)}.")
            out.append(('p', line))
        out.append(('p', (
            "Genes still in our pipeline appear in the portal's Pre-release tab "
            "as soon as their reports are completed, before the review. That "
            "gives you the chance to tell us about a wrong catalogue number, a "
            "withdrawn lot or an RRID before anything goes public.")))
        out.append(('p', (
            f"Attached is a summary of all our results for {name} so far: "
            f"{_plural(digest.antibody_count, 'antibody', 'antibodies')} with "
            f"published results across {_plural(len(digest.genes), 'gene')}.")))
    else:
        c = digest.changes
        since = f"{digest.since.sent_at:%d %B}"
        changed = digest.changed_rows()
        new_keys = set(c.get('new', []))
        new_genes = sorted({r['gene'] for r in digest.results
                            if f"{r['antibody_id']}:{r['application']}" in new_keys
                            and r['gene']})
        # One line per kind of news, each saying in plain words what it means
        # — "6 changed results" with nothing under it was the question
        # a manufacturer had to ask (2 Dec 2026).
        out.append(('p', f"Here is what is new for {name} since our last email on {since}:"))
        if new_keys:
            genes = f" (genes: {', '.join(new_genes)})" if new_genes else ''
            out.append(('li', (
                f"{_plural(len(new_keys), 'new result')}: published for the "
                f"first time{genes}.")))
        if changed:
            out.append(('li', (
                f"{_plural(len(changed), 'changed result')}: we looked at "
                f"{'this one' if len(changed) == 1 else 'these'} again and the "
                f"result is now different. Listed below.")))
        if c.get('redefined'):
            n = len(c['redefined'])
            out.append(('li', (
                f"{_plural(n, 'result')} re-rated because we changed what a "
                f"rating means, with no new data. The spreadsheet marks "
                f"{'it' if n == 1 else 'them'} \"Definition changed\".")))
        if digest.gone:
            out.append(('li', (
                f"{_plural(len(digest.gone), 'result')} removed: no longer on "
                f"our website. Listed below.")))
        if c.get('new_pending'):
            out.append(('li', (
                f"{_plural(len(c['new_pending']), 'new figure')} waiting for "
                f"our review: not published yet.")))
        if not (new_keys or changed or digest.gone or c.get('new_pending')):
            out.append(('li', 'Nothing new.'))

        if changed:
            out.append(('p', 'Changed results:'))
            for r in changed[:LISTED]:
                out.append(('li', (
                    f"{_label(r)}: was {r['was'].lower()}, now "
                    f"{SD.rating_words(r['oga_support']).lower()}")))
            if len(changed) > LISTED:
                out.append(('p', f"…and {len(changed) - LISTED} more on the "
                                 "\"What's new\" sheet."))
        if digest.gone:
            out.append(('p', 'Removed results (no longer on our website):'))
            for g in digest.gone[:LISTED]:
                out.append(('li', f"{_label(g)}: was {g['was'].lower()}"))
            if len(digest.gone) > LISTED:
                out.append(('p', f"…and {len(digest.gone) - LISTED} more on the "
                                 "\"What's new\" sheet."))
        out.append(('p', (
            "The attached spreadsheet has all your results. Its \"What's new\" "
            "sheet has this list too, with links to each gene page.")))

    counts = digest.counts()
    if digest.results:
        out.append(('p', 'All your results so far, by application:'))
    for app in SD.R.APPLICATIONS:
        row = counts[app]
        total = sum(row.values())
        if total:
            parts = [f"{row[SD.R.SUPPORTIVE]} supportive"]
            if row[SD.R.OTHER_BANDS] or SD.R.wb_three_results() and app == 'WB':
                parts.append(f"{row[SD.R.OTHER_BANDS]} "
                             f"{SD.R.OTHER_BANDS_WORDS.lower()}")
            if app != 'WB' or row[SD.R.LIMITED_SUPPORT] or not SD.R.wb_three_results():
                parts.append(f"{row[SD.R.LIMITED_SUPPORT]} limited support")
            parts.append(f"{row[SD.R.NOT_SUPPORTIVE]} not supportive")
            out.append(('li', f"{app}: " + ", ".join(parts)))

    if digest.review:
        out.append(('p', (
            f"{_plural(len(digest.review), 'antibody', 'antibodies')} had no "
            "application come back supportive. They are listed on the "
            f"\"{SD.NO_SUPPORTIVE_SHEET}\" sheet, each with a link to its "
            "figures. The portal's Not supportive tab shows the same list with "
            "the figures side by side.")))
    if digest.pending:
        one = len(digest.pending) == 1
        out.append(('p', (
            f"{_plural(len(digest.pending), 'figure')} of your antibodies "
            f"({', '.join(digest.pending_genes)}) "
            f"{'is' if one else 'are'} awaiting our review"
            f"{_new_since(digest)}. "
            f"{'It is' if one else 'They are'} not published yet, and you can "
            f"see {'it' if one else 'them'} in the portal's Pre-release tab.")))

    out.append(('p', (
        f"Everything is in the data portal: your results, the figures to "
        f"download, embed cards for your product pages, and the per-gene "
        f"comparison with other suppliers. {name} has one portal key, shared by "
        f"everyone there. Anyone at {name} can have it emailed to them "
        f"straight away from the button below, using their work address.")))
    out.append(('p', (
        "The portal's \"Report a problem\" button, under each of your "
        "antibodies, sends a note straight to us with the antibody's details "
        "attached: a wrong catalogue number or RRID, or a result you would "
        "like us to look at again.")))
    out.append(('button', f"Open the data portal|{PORTAL_URL}"))
    out.append(('button', f"Request your company's key|{KEY_URL}"))

    if with_screenshot:
        out.append(('p', (
            "As a reminder, this is the portal's Compare suppliers view: every "
            "supplier's antibodies against one gene, yours among them.")))
        out.append(('img', SCREENSHOT_CID))

    out.append(('p', (
        "We will send an update when new results are added, at most once a "
        "week. If someone else at your company should get these, or you "
        "would rather not, just reply to this email.")))
    if SD.R.wb_three_results():
        # Owner, 5 Dec 2026: manufacturers are told at go-live, with a link.
        out.append(('p', (
            "Western blot results are now one of three: Supportive; Other "
            "bands present, interpret data with care; or Not supportive. "
            "What each means, with example blots: "
            f"{SD.BASE_URL}{SD.R.WB_RESULTS_URL}")))
    out.append(('small', SD.R.SCOPE_NOTE))
    # Temporary notices (`recommendations.INTERIM_NOTES`) — a manufacturer's
    # results are where a western blot verdict reaches them.
    out.extend(('small', note) for note in SD.R.INTERIM_NOTES.values())
    return out


def wb_review_counts():
    """``(read, changed)`` — see ``wb_levels.review_counts``."""
    from pipeline.services import wb_levels
    return wb_levels.review_counts()


def wb_announcement_subject(digest):
    return (f'{digest.consumer.name}: how Only Good Antibodies reports '
            'western blot results has changed')


def wb_announcement_paragraphs(digest, counts):
    """The one-off email at the western blot go-live (owner, 5 Dec 2026):
    what changed and where to read about it, with every result attached in
    the new categories. Information only; no list of antibodies."""
    read, changed = counts
    return [
        ('p', "We have changed how western blot results are reported. A result "
              "is now one of three: Supportive; Other bands present, interpret "
              "data with care; or Not supportive."),
        ('p', "The previous levels were more subjective. Every published "
              f"western blot ({read:,}) has now been re-read in an anonymised "
              "review: AI readers, not told the product, read each blot against "
              "a written rule, and a scientist on the OGA team reviewed every "
              "blot and agreed every result. The scientist changed the readers' "
              f"result on {changed:,} of the {read:,} blots "
              f"({100 * changed / read:.0f}%)." if read else ''),
        ('button', f"The three western blot results|{SD.BASE_URL}{SD.R.WB_RESULTS_URL}"),
        ('p', "The attached spreadsheet has all of your results, in the new "
              "categories for western blot."),
        ('p', "We will send an update when new results are added, at most once "
              "a week. If someone else at your company should get these, or you "
              "would rather not, just reply to this email."),
        ('small', SD.R.SCOPE_NOTE),
    ]


def build_message(digest, review, attachment, attachment_name, to, cc, contacts,
                  with_screenshot, subject_prefix='', greet_everyone=False,
                  parts=None, subject_text=None):
    parts = parts if parts is not None else paragraphs(
        digest, review, with_screenshot and SCREENSHOT.exists())
    parts = [p for p in parts if p[1]]
    greeting = _greeting(contacts, any_role=greet_everyone)
    sign = ['Best wishes,', 'The Only Good Antibodies team', SD.BASE_URL]

    text = [greeting, '']
    for kind, value in parts:
        if kind == 'li':
            text.append(f'  - {value}')
            continue
        if text and text[-1].startswith('  - '):
            text.append('')
        if kind == 'button':
            label, url = value.split('|', 1)
            text += [f'{label}: {url}', '']
        elif kind == 'img':
            continue
        else:
            text += [value, '']
    text += sign

    html = [f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;'
            f'line-height:1.55;color:#1f2d3d;max-width:640px">',
            f'<p>{escape(greeting)}</p>']
    in_list = False
    for kind, value in parts:
        if kind == 'li' and not in_list:
            html.append('<ul>')
            in_list = True
        if kind != 'li' and in_list:
            html.append('</ul>')
            in_list = False
        if kind == 'p':
            html.append(f'<p>{escape(value)}</p>')
        elif kind == 'li':
            html.append(f'<li>{escape(value)}</li>')
        elif kind == 'small':
            html.append(f'<p style="font-size:12px;color:#5b6b80">{escape(value)}</p>')
        elif kind == 'button':
            label, url = value.split('|', 1)
            html.append(
                f'<p><a href="{escape(url)}" style="display:inline-block;'
                f'background:#10428a;color:#ffffff;text-decoration:none;'
                f'padding:10px 18px;border-radius:6px;font-weight:bold">'
                f'{escape(label)}</a></p>')
        elif kind == 'img':
            html.append(f'<p><img src="cid:{value}" alt="The data portal\'s Compare '
                        f'suppliers view" style="max-width:100%;border:1px solid '
                        f'#d6e1f2;border-radius:6px"></p>')
    if in_list:
        html.append('</ul>')
    html.append('<p>' + '<br>'.join(escape(s) for s in sign) + '</p></div>')

    msg = EmailMultiAlternatives(
        subject=subject_prefix + (subject_text or subject(digest)),
        body='\n'.join(text),
        from_email=f'Only Good Antibodies <{settings.EMAIL_HOST_USER}>',
        to=to, cc=cc,
        reply_to=[settings.EMAIL_HOST_USER],
    )
    msg.attach_alternative(''.join(html), 'text/html')
    if with_screenshot and SCREENSHOT.exists():
        image = MIMEImage(SCREENSHOT.read_bytes(), 'png')
        image.add_header('Content-ID', f'<{SCREENSHOT_CID}>')
        image.add_header('Content-Disposition', 'inline',
                         filename='portal_compare_suppliers.png')
        msg.attach(image)
    msg.attach(attachment_name, attachment,
               'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return msg
