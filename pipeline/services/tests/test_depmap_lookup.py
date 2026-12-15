"""The DepMap lookup matches a gene exactly, whatever case it was typed in.

It asked ``iexact`` — a sequential scan of 461,160 rows on live, run on every
pause in typing on the public selection tool, which parked all four threads and
502'd the site (30 Sep 2026) — and, finding nothing, fell back to
``icontains``, so a half-typed "CD" was answered with every CD gene's
expression as if it were one gene's. Exact spellings now (``gene_symbol.
spellings``), so the silent half to pin is that a partial symbol finds nothing
and a mis-cased one still finds its gene.
"""
from __future__ import annotations

import pytest

DB = "pipeline_db"


@pytest.fixture()
def seeded(_pipeline_db):
    from pipeline.models import DepMapExpression
    DepMapExpression.objects.using(DB).all().delete()
    for gene, line, val in [("CD4", "HAP1", 3.0), ("CD8A", "HeLa", 5.0),
                            ("C9orf72", "HAP1", 4.0)]:
        DepMapExpression.objects.using(DB).create(
            gene_name=gene, cell_line=line, tpm_log2=val)


def test_a_partial_symbol_is_not_another_gene(seeded):
    from pipeline.services import depmap
    assert depmap.get_expression("CD")["found"] is False


def test_case_does_not_matter(seeded):
    from pipeline.services import depmap
    assert depmap.get_expression("cd4")["hap1_tpm"] == 3.0
    assert depmap.get_expression("C9ORF72")["hap1_tpm"] == 4.0


def _csv(tmp_path, rows):
    p = tmp_path / "lines.csv"
    p.write_text("gene_name,entrez_id,cell_line,depmap_id,tpm_log2\n"
                 + "".join(f"{g},,{l},ACH-000739,{v}\n" for g, l, v in rows))
    return str(p)


def test_adding_a_line_keeps_every_cached_row(seeded, tmp_path):
    """--add-lines adds HepG2 beside the cache; the full import wipes first."""
    from django.core.management import call_command
    from pipeline.models import DepMapExpression
    from pipeline.services import depmap
    call_command("import_depmap_expression",
                 _csv(tmp_path, [("CD4", "Hep G2", 6.0)]), add_lines=True)
    assert DepMapExpression.objects.using(DB).count() == 4
    names = [cl["name"] for cl in depmap.get_expression("CD4")["cell_lines"]]
    assert names == ["HepG2", "HAP1"]


def test_adding_a_line_already_cached_is_refused(seeded, tmp_path):
    from django.core.management import call_command
    from django.core.management.base import CommandError
    from pipeline.models import DepMapExpression
    with pytest.raises(CommandError, match="HAP1"):
        call_command("import_depmap_expression",
                     _csv(tmp_path, [("CD4", "HAP1", 9.0)]), add_lines=True)
    assert DepMapExpression.objects.using(DB).get(
        gene_name="CD4", cell_line="HAP1").tpm_log2 == 3.0
