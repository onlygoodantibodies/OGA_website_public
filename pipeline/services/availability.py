"""Can a reader buy this antibody, and if not, why not.

Two facts, and they are two (owner, 6 Dec 2026):

* ``Antibody.out_of_market`` — the supplier sold it and has **withdrawn** it.
  Every surface calls that *discontinued*.
* ``Antibody.never_released`` — it was characterised before release and the
  supplier **never put it on sale** (IPI's clones tested by YCharOS and not
  taken to market). Not a withdrawal: the paper counts these apart, and
  calling one "discontinued" would say the supplier took a product away.

Both keep a product off a gene page's default view; only the words differ.
``never_released`` wins if both are ever set, since a product nobody could buy
cannot have been withdrawn.
"""
from __future__ import annotations

from django.db.models import Q

ON_SALE = "on_sale"
DISCONTINUED = "discontinued"
NEVER_RELEASED = "never_released"

#: Rows a buyer cannot obtain under this catalogue number, for either reason.
NOT_ON_SALE_Q = Q(out_of_market=True) | Q(never_released=True)
DISCONTINUED_Q = Q(out_of_market=True, never_released=False)
NEVER_RELEASED_Q = Q(never_released=True)


def state(antibody) -> str:
    if getattr(antibody, "never_released", False):
        return NEVER_RELEASED
    if getattr(antibody, "out_of_market", False):
        return DISCONTINUED
    return ON_SALE


def is_discontinued(antibody) -> bool:
    return state(antibody) == DISCONTINUED


def is_never_released(antibody) -> bool:
    return state(antibody) == NEVER_RELEASED


def on_sale(antibody) -> bool:
    return state(antibody) == ON_SALE
