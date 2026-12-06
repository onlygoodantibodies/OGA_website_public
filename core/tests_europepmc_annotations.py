"""Europe PMC annotations: what would be *silently* wrong.

The platform answers by email an hour after upload, so nothing here can be
found by running it. Four silent failures are pinned:

* a printed identifier the extension would mark that this does not (the
  identifier rules drifting from ``matcher.js``), or a tag carrying more than
  the antibody's name (Europe PMC's schema has nowhere for it);
* a span attributed to a reagent the snapshot did not say the paper used —
  except an RRID or a catalogue number only one product carries, which the
  text ties to its supplier, gene or clone (4 Dec 2026); a bare number and a
  clone never widen what CiteAb asserted;
* a row the platform would refuse, written anyway;
* a paper left out with nothing saying so.
"""
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from core import europepmc_annotations as E


JATS = """<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta>
<title-group><article-title>TDP-43 in <italic>C9orf72</italic> models</article-title></title-group>
<abstract><p>We studied TDP-43. Loss of nuclear TDP-43 was seen.</p></abstract></article-meta></front>
<body>
<sec sec-type="intro"><title>Introduction</title><p>Background here.</p></sec>
<sec><title>Materials and methods</title><sec><title>Antibodies</title>
<p>Primary antibodies were: anti-TDP-43 (Bio-Techne, cat. no. MAB7778, RRID:AB_10679421) at 1:1000;
anti-C9orf72 (Proteintech, 66 140-1-Ig) at 1:500; anti-GAPDH (Abcam, ab9485) at 1:5000. Blots were imaged.</p>
</sec></sec>
<sec sec-type="results"><title>Results and discussion</title><p>Fig. 1 shows MAB7778 staining.</p>
<fig id="f1"><label>Figure 1</label><caption><p>TDP-43 (MAB7778) in HAP1 cells.</p></caption></fig>
<table-wrap><table><tr><td>MAB7778</td><td>Bio-Techne</td></tr><tr><td>66140-1-Ig</td></tr></table></table-wrap>
</sec></body>
<back><ref-list><ref><mixed-citation>Someone used MAB7778 in 2019.</mixed-citation></ref></ref-list></back>
</article>"""

INDEX = {
    "source": "https://onlygoodantibodies.co.uk",
    "antibodies": {
        "AB_10679421": {"n": "MAB7778", "g": "TARDBP", "s": "Bio-Techne", "cl": "671834",
                        "a": {"WB": 1, "IP": 2, "IF": 2, "FC": 0}},
        "AB_2881555": {"n": "66140-1-Ig", "g": "C9orf72", "s": "Proteintech",
                       "a": {"WB": 2, "IP": 1, "IF": 0, "FC": 0}, "q": {"IP": "sd"}},
        # In the index, printed in the text, and NOT attributed to the paper by
        # the snapshot: must draw nothing.
        "AB_307275": {"n": "ab9485", "g": "GAPDH", "s": "Abcam",
                      "a": {"WB": 2, "IP": 0, "IF": 0, "FC": 0}},
    },
}

PAPER = {
    "AB_10679421": {"applications": ["WB", "IF"], "ambiguous": False, "untested_terms": []},
    "AB_2881555": {"applications": ["WB"], "ambiguous": True, "untested_terms": []},
}


def _reagents():
    return E.reagents_for(PAPER, INDEX)


class IdentifierRulesMirrorTheExtensionTests(SimpleTestCase):
    """The same printed strings the extension resolves must resolve here."""

    def test_typesetting_variants_key_the_same(self):
        for printed in ("14 060–1-AP", "14,060-1-AP", "14​060-1-AP"):
            self.assertEqual(E.identifier_key(printed), "14060-1-ap", printed)
        self.assertEqual(E.collapse_identifier("14060-1AP"), "140601ap")
        self.assertEqual(E.collapse_identifier("ab12"), "", "short keys are never compared")
        self.assertEqual(E.rrid_key("RRID: AB–10679421"), "AB_10679421")

    def test_a_bare_short_clone_is_not_a_key(self):
        self.assertFalse(E.is_distinctive_clone("200"))
        self.assertFalse(E.is_distinctive_clone("5"))
        self.assertTrue(E.is_distinctive_clone("671834"))
        self.assertTrue(E.is_distinctive_clone("D11A10"))

    def test_runs_without_django(self):
        """The runner and the owner's laptop have python3 and nothing else."""
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys, core.europepmc_annotations; "
             "sys.exit(1 if {'django', 'minio'} & set(sys.modules) else 0)"],
            cwd=Path(E.__file__).resolve().parent.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class TheArticleIsReadInOrderTests(SimpleTestCase):

    def test_sections_and_order(self):
        blocks = E.sections_from_jats(JATS)
        self.assertEqual(blocks[0], ("Title", "TDP-43 in C9orf72 models"))
        self.assertEqual(blocks[1][0], "Abstract")
        sections = {s for s, _ in blocks}
        self.assertIn("Methods", sections)
        self.assertIn("Results", sections)
        self.assertIn("Figure", sections)
        self.assertIn("Table", sections)
        # A nested <sec> with no cue of its own is still in its parent's section.
        antibodies_para = next(s for s, t in blocks if t.startswith("Primary antibodies"))
        self.assertEqual(antibodies_para, "Methods")
        # References are not read: a catalogue number there is another paper's.
        self.assertFalse(any("2019" in t for _, t in blocks))
        # A table row is one block with a space between cells.
        self.assertIn(("Table", "MAB7778 Bio-Techne"), blocks)

    def test_a_pubmed_record_is_its_title_and_abstract_without_markup(self):
        record = {"title": "TDP-43  in models.", "abstract": "<h4>Methods</h4>We used MAB7778 at 1:1000."}
        self.assertEqual(E.abstract_blocks(record),
                         [("Title", "TDP-43 in models."), ("Abstract", "Methods We used MAB7778 at 1:1000.")])
        self.assertEqual(E.abstract_blocks({"title": "", "abstract": ""}), [])

    def test_sentences_do_not_split_on_a_catalogue_label(self):
        parts = E.sentences("anti-TDP-43 (Bio-Techne, cat. no. MAB7778) at 1:1000. "
                            "Blots were imaged. Fig. 2 shows it.")
        self.assertEqual(parts, ["anti-TDP-43 (Bio-Techne, cat. no. MAB7778) at 1:1000.",
                                 "Blots were imaged.", "Fig. 2 shows it."])


class AnnotationsQuoteThePageAndNeverWidenTheSnapshotTests(SimpleTestCase):

    def setUp(self):
        self.anns, self.dropped = E.annotate(
            E.sections_from_jats(JATS), _reagents(), "https://onlygoodantibodies.co.uk")

    def test_exact_is_what_the_article_printed(self):
        exacts = [a["exact"] for a in self.anns]
        self.assertIn("66 140-1-Ig", exacts, "the typeset spelling, not the stored one")
        self.assertIn("RRID:AB_10679421", exacts)
        self.assertIn("MAB7778", exacts)

    def test_a_reagent_the_snapshot_did_not_attribute_draws_nothing(self):
        self.assertFalse(any(a["exact"] == "ab9485" for a in self.anns))
        self.assertFalse(any("ab9485" in t["name"] for a in self.anns for t in a["tags"]))

    def test_position_prefix_postfix_and_section(self):
        first = next(a for a in self.anns if a["exact"] == "MAB7778")
        self.assertRegex(first["position"], r"^\d+\.1$")
        self.assertTrue(first["prefix"].endswith("cat. no. "))
        self.assertTrue(first["postfix"].startswith(", RRID:AB_10679421"))
        self.assertEqual(first["section"], "Methods")
        sentence = first["position"].split(".")[0]
        chunks = [a["position"] for a in self.anns if a["position"].startswith(sentence + ".")]
        self.assertEqual(chunks, [f"{sentence}.{i}" for i in range(1, len(chunks) + 1)])
        self.assertEqual(next(a["section"] for a in self.anns if a["prefix"] == "TDP-43 ("), "Figure")

    def test_an_identifier_alone_in_its_sentence_is_dropped_and_counted(self):
        # The one-cell table row `66140-1-Ig` has no text either side.
        self.assertEqual(self.dropped, 1)
        for ann in self.anns:
            self.assertTrue(ann["prefix"] or ann["postfix"])

    def test_every_annotation_is_a_named_entity(self):
        """Europe PMC's review: named-entity annotations only, never a sentence."""
        for ann in self.anns:
            self.assertIn("position", ann)
            self.assertTrue(ann["exact"])
            self.assertLess(len(ann["exact"]), 40, "a span is an identifier, not a sentence")

    def test_the_tag_is_the_canonical_name_and_nothing_else(self):
        """Their review: the name field holds the antibody's canonical name; every
        other fact goes on the linked page. The RRID citation form is that name."""
        tag = next(a for a in self.anns if a["exact"] == "MAB7778")["tags"][0]
        self.assertEqual(tag["name"], "Bio-Techne Cat# MAB7778, RRID:AB_10679421")
        self.assertEqual(tag["uri"], "https://onlygoodantibodies.co.uk/antibodies/TARDBP/?ab=MAB7778")
        for word in ("supportive", "tested", "used in this paper", "WB", "·"):
            self.assertNotIn(word, tag["name"])
        clone = next(a for a in self.anns if a["exact"] == "RRID:AB_10679421")["tags"][0]
        self.assertEqual(clone["name"], tag["name"], "every way of printing one antibody gets one name")

    def test_canonical_name_without_a_supplier_or_catalogue(self):
        base = {"rrid": "AB_1", "catalogue": "", "supplier": "", "gene": "X", "clone": "",
                "codes": {}, "qualifiers": {}, "discontinued": False, "used_for": [],
                "untested_terms": [], "ambiguous": False}
        self.assertEqual(E.canonical_name(base), "RRID:AB_1")
        self.assertEqual(E.canonical_name({**base, "catalogue": "ab1"}), "Cat# ab1, RRID:AB_1")
        self.assertEqual(E.canonical_name({**base, "supplier": "Abcam"}), "Abcam, RRID:AB_1")

    def test_every_row_is_submittable(self):
        row = E.row_for("PMC", "PMC1234567", "oga", self.anns)
        self.assertEqual(E.validate_row(row), [])

    def test_every_annotation_carries_the_registered_type(self):
        """Required by the platform's schema, and the word we register with
        them: the first sample had no ``type`` at all and would have failed
        every row."""
        self.assertTrue(self.anns)
        self.assertEqual({a["type"] for a in self.anns}, {E.ANNOTATION_TYPE})


class AShortCatalogueNumberNeedsItsSentenceToSaySoTests(SimpleTestCase):
    """Cell Signaling numbers are four digits: below the collapsed minimum, and a
    number that appears in dilutions, years and figure counts. The first live
    run registered an EMPTY collapsed key for one and matched every short word
    in the paper -- 2,519 annotations on one article, 'and' 1,823 times."""

    CST = {"source": "https://x", "antibodies": {
        "AB_2299553": {"n": "3872", "g": "PLCG2", "s": "Cell Signaling Technology",
                       "a": {"WB": 2, "IP": 0, "IF": 0, "FC": 0}}}}
    USE = {"AB_2299553": {"applications": [], "ambiguous": True, "untested_terms": []}}

    def _spans(self, sentence):
        reagents = E.reagents_for(self.USE, self.CST)
        return [sentence[s:e] for s, e, _, _ in E.spans_in(sentence, E.lookup_keys(reagents))]

    def test_no_empty_key_is_ever_registered(self):
        keys = E.lookup_keys(E.reagents_for(self.USE, self.CST))
        self.assertNotIn(("collapsed", ""), keys)
        self.assertFalse(any(not k[-1] for k in keys))

    def test_ordinary_words_do_not_match(self):
        self.assertEqual(self._spans("Cells were washed and the membrane was blocked with milk."), [])

    def test_the_number_matches_only_beside_antibody_context(self):
        self.assertEqual(self._spans("Blots were probed with anti-PLCγ2 (Cell Signaling, #3872) overnight."), ["3872"])
        self.assertEqual(self._spans("PLCγ2 Cell Signaling 3872 rabbit"), ["3872"])
        self.assertEqual(self._spans("A total of 3872 cells were counted per field."), [])

    def test_a_dilution_or_a_unit_is_not_a_catalogue_number(self):
        self.assertEqual(self._spans("The antibody was diluted 1:3872 in blocking buffer."), [])
        self.assertEqual(self._spans("Antibody incubations ran for 3872 min in cat. buffer."), [])

    def test_a_sentence_ending_full_stop_is_not_part_of_the_span(self):
        spans = E.spans_in("Cells were stained with 66 140-1-Ig.", E.lookup_keys(_reagents()))
        self.assertEqual([("Cells were stained with 66 140-1-Ig."[s:e]) for s, e, _, _ in spans],
                         ["66 140-1-Ig"])

    def test_a_long_identifier_needs_no_context(self):
        spans = E.spans_in("Lysates were run and 66 140-1-Ig was applied.", E.lookup_keys(_reagents()))
        self.assertEqual([(s, e, kind) for s, e, kind, _ in spans], [(21, 32, "catalogue")])


class ValidationRefusesWhatThePlatformWouldTests(SimpleTestCase):

    def test_problems_are_named(self):
        bad = {"src": "XYZ", "id": "", "provider": "oga",
               "anns": [{"position": "x", "exact": "", "prefix": "", "postfix": "",
                         "section": "Bibliography", "tags": [{"name": "", "uri": "/relative"}]}]}
        problems = E.validate_row(bad)
        for fragment in ("src", "id is empty", "exact is empty", "type is empty",
                         "neither prefix nor postfix", "position", "section",
                         "name is empty", "uri is not absolute"):
            self.assertTrue(any(fragment in p for p in problems), (fragment, problems))
        self.assertEqual(E.validate_row({"src": "MED", "id": "1", "provider": "x", "anns": []}),
                         ["anns is empty"])


GOOD_ANN = {"position": "3.1", "prefix": "anti-TDP-43 (", "exact": "12892-1-AP",
            "postfix": ", Proteintech)", "section": "Methods", "type": E.ANNOTATION_TYPE,
            "tags": [{"name": "Proteintech Cat# 12892-1-AP, RRID:AB_2200505",
                      "uri": "https://onlygoodantibodies.co.uk/antibodies/TARDBP/?ab=12892-1-AP"}]}


class TheOfficialSchemaIsMirroredTests(SimpleTestCase):
    """Europe PMC's validator is a program, and it validates against the schema
    it downloads from europepmc.org -- which differs from the copy in its own
    repository (the live one requires ``position`` and names no ``type``; the
    repository's requires ``type``). Both are vendored, and every rule below is
    read from *both* files, never retyped: a row must satisfy each, and a change
    to either file fails a test here rather than a submission there."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        data = Path(E.__file__).parent / "data"
        cls.schemas = {name: json.loads((data / name).read_text()) for name in (
            "europepmc_ne_annotation_schema.json",          # live: what the validator reads
            "europepmc_ne_annotation_schema_github.json")}  # its repository's copy
        cls.schema = cls.schemas["europepmc_ne_annotation_schema.json"]

    def test_the_two_copies_are_the_ones_described(self):
        # If Europe PMC bring the two into line, this is the test that says so,
        # and the docstrings claiming they differ need correcting.
        live = self.schemas["europepmc_ne_annotation_schema.json"]
        github = self.schemas["europepmc_ne_annotation_schema_github.json"]
        self.assertEqual(live["properties"]["anns"]["items"]["required"], ["position", "exact", "tags"])
        self.assertNotIn("type", live["properties"]["anns"]["items"]["properties"])
        self.assertEqual(github["properties"]["anns"]["items"]["required"], ["exact", "type", "tags"])

    def good_row(self):
        return E.row_for("PMC", "PMC1234567", "oga", [dict(GOOD_ANN)])

    def test_a_good_row_passes(self):
        self.assertEqual(E.validate_row(self.good_row()), [])

    def test_a_row_is_exactly_the_four_keys_the_schema_names(self):
        for name, schema in self.schemas.items():
            self.assertEqual(set(schema["required"]), set(E.SUBMISSION_KEYS), name)
            self.assertEqual(schema["maxProperties"], len(E.SUBMISSION_KEYS), name)
        row = self.good_row()
        row["note"] = "helpful"
        self.assertTrue(any("unexpected key" in p and "note" in p for p in E.validate_row(row)))

    def test_every_required_key_is_refused_when_missing(self):
        for name, schema in self.schemas.items():
            ann_schema = schema["properties"]["anns"]["items"]
            tag_schema = ann_schema["properties"]["tags"]["items"]
            for key in schema["required"]:
                row = self.good_row()
                del row[key]
                self.assertTrue(E.validate_row(row), (name, key))
            for key in ann_schema["required"]:
                row = self.good_row()
                del row["anns"][0][key]
                self.assertTrue(any(key in p for p in E.validate_row(row)), (name, key))
            for key in tag_schema["required"]:
                row = self.good_row()
                row["anns"][0]["tags"] = [dict(GOOD_ANN["tags"][0])]
                del row["anns"][0]["tags"][0][key]
                self.assertTrue(any(key in p for p in E.validate_row(row)), (name, key))

    def test_our_sources_are_the_schema_s_plus_ppr_by_europe_pmc_s_instruction(self):
        # The one place this mirror is wider than the schema: the pattern was
        # written before preprints, and Europe PMC told us to send them as
        # src "PPR" (6 Oct 2026). If a schema file starts listing PPR, the
        # exception can go; this test is what will say so.
        for name, schema in self.schemas.items():
            pattern = re.compile(schema["properties"]["src"]["pattern"])
            for src in E.SCHEMA_SOURCES:
                self.assertTrue(pattern.fullmatch(src), (name, src))
            self.assertIsNone(pattern.fullmatch("PPR"), name)
        self.assertEqual(E.SOURCES, E.SCHEMA_SOURCES | {"PPR"})
        row = E.row_for("PPR", "PPR383438", "oga", [dict(GOOD_ANN, section="Abstract")])
        self.assertEqual(E.validate_row(row), [])

    def test_a_row_that_is_not_full_text_takes_only_title_and_abstract(self):
        # The submission page: full text (src=PMC) has sixteen sections; "for any
        # other article source the possible values are: Title, Abstract".
        row = E.row_for("MED", "123", "oga", [dict(GOOD_ANN, section="Abstract")])
        self.assertEqual(E.validate_row(row), [])
        row["anns"][0]["section"] = "Methods"
        self.assertTrue(any("section" in p and "'MED'" in p for p in E.validate_row(row)))
        self.assertEqual(E.validate_row(self.good_row()), [])  # Methods on PMC is fine

    def test_the_validator_s_own_rule_a_prefix_or_a_postfix(self):
        row = self.good_row()
        row["anns"][0]["prefix"] = row["anns"][0]["postfix"] = ""
        self.assertTrue(any("neither prefix nor postfix" in p for p in E.validate_row(row)))

    def test_the_validator_s_other_rule_the_provider_is_the_one_supplied(self):
        row = self.good_row()
        self.assertEqual(E.validate_row(row, provider="oga"), [])
        self.assertTrue(any("not the supplied" in p for p in E.validate_row(row, provider="OGA")))
        # A dry run has no id yet, so it is not compared.
        self.assertEqual(E.validate_row(row), [])

    def test_a_missing_prefix_key_is_refused_even_beside_a_postfix(self):
        # The validator reads annotation['prefix'], so an absent key is a
        # KeyError there even when the postfix carries the context.
        row = self.good_row()
        del row["anns"][0]["prefix"]
        self.assertTrue(any("lacks ['prefix']" in p for p in E.validate_row(row)))

    def test_what_the_builder_emits_is_what_the_schema_declares(self):
        """Every key the builder writes is a property the schema names, of the
        type the schema gives it -- read from the file, so a schema that
        retypes or renames a field fails here."""
        py_type = {"string": str, "array": list, "object": dict}
        anns, _ = E.annotate(E.sections_from_jats(JATS), _reagents(), INDEX["source"])
        self.assertTrue(anns)
        row = E.row_for("PMC", "PMC1", "oga", anns)
        # A key one copy names must have the type that copy gives it; a key
        # neither names would be a guess at a field the platform may not read.
        props = [s["properties"] for s in self.schemas.values()]
        ann_props = [p["anns"]["items"]["properties"] for p in props]
        tag_props = [a["tags"]["items"]["properties"] for a in ann_props]

        def check(key, value, where):
            named = [w[key] for w in where if key in w]
            self.assertTrue(named, key)
            for spec in named:
                self.assertIsInstance(value, py_type[spec["type"]], key)

        for key, value in row.items():
            check(key, value, props)
        for ann in anns:
            for key, value in ann.items():
                check(key, value, ann_props)
            for tag in ann["tags"]:
                for key, value in tag.items():
                    check(key, value, tag_props)


def _no_network(*args, **kwargs):
    raise AssertionError("answered from the cache, so nothing may be asked")


class TheBuildNamesWhatItLeavesOutTests(SimpleTestCase):

    def _artefact(self):
        rrids = ["AB_10679421", "AB_2881555", "AB_000000"]
        # `citations.unpack`'s encoding: <rrid index hex>:<flags hex>
        return {
            "rrids": rrids, "tokens": [],
            "papers": ["0:5,1:11", "0:1", "0:1", "0:1", "2:1", "0:1"],
            "by_pmid": {"111": 0, "PPR999": 1, "222": 2, "333": 3, "444": 4, "555": 5},
        }

    def test_rows_and_report(self):
        calls = {"search": 0, "fetch": []}

        def search(pmids, email):
            calls["search"] += 1
            return {
                # Open access, identifiers in the full text, none in the abstract.
                "111": {"pmcid": "PMC111", "open_access": True, "title": "Paper one", "abstract": ""},
                # Abstract only, and the abstract prints the catalogue number.
                "222": {"pmcid": "", "open_access": False, "title": "Paper two",
                        "abstract": "<h4>Methods</h4>Blots used MAB7778 from Bio-Techne."},
                # Open access, and nothing prints an identifier anywhere.
                "333": {"pmcid": "PMC333", "open_access": True, "title": "Paper three", "abstract": "Nothing."},
            }
            # 555 is not returned at all.

        def fetch(pmcid, email):
            calls["fetch"].append(pmcid)
            if pmcid == "PMC111":
                return JATS
            return "<article><body><p>No reagent named here.</p></body></article>"

        with tempfile.TemporaryDirectory() as tmp:
            cache = E.Cache(tmp)
            rows, report = E.build(self._artefact(), INDEX, "oga", cache, search=search,
                                   fetch=fetch, sleep=lambda s: None,
                                   preprint_search=lambda ids, e: {
                                       "PPR999": {"journal": "", "title": "T", "abstract": ""}})
            self.assertEqual([(r["src"], r["id"]) for r in rows], [("PMC", "PMC111"), ("MED", "222")])
            self.assertEqual(rows[1]["anns"][0]["exact"], "MAB7778")
            self.assertEqual(rows[1]["anns"][0]["section"], "Abstract")
            self.assertEqual(rows[1]["anns"][0]["position"], "2.1", "the title is sentence 1")
            self.assertEqual(rows[1]["provider"], "oga")
            self.assertEqual(report["papers_annotated"], 2)
            self.assertEqual(report["rows"], 2)
            self.assertEqual(report["where"]["abstract"], ["222"])
            self.assertEqual(report["where"]["full_text"], ["111"])
            self.assertEqual(report["where"]["open_access_not_printed"], ["333"])
            self.assertEqual(report["where"]["no_open_access_full_text"], ["222"])
            self.assertEqual(report["left_out"]["identifier_not_printed"], ["333"])
            self.assertEqual(report["left_out"]["preprint_not_printed"], ["PPR999"])
            self.assertEqual(report["left_out"]["no_public_record"], ["444"])
            self.assertEqual(report["left_out"]["not_in_europe_pmc"], ["555"])
            self.assertEqual(report["contextless_spans"], 1)
            self.assertEqual(report["candidates"], 4)
            self.assertEqual([E.validate_row(r) for r in rows], [[], []])

            # A second run asks nothing again: records and text are cached.
            rows2, _ = E.build(self._artefact(), INDEX, "oga", E.Cache(tmp), search=search,
                               fetch=fetch, sleep=lambda s: None, preprint_search=_no_network)
            # One batch, and 555 -- which the batch left out -- once on its own.
            self.assertEqual(calls["search"], 2)
            self.assertEqual(sorted(calls["fetch"]), ["PMC111", "PMC333"])
            self.assertEqual(rows2, rows)

            lines = []
            E.print_report(report, say=lambda *a, **k: lines.append(" ".join(map(str, a))))
            text = "\n".join(lines)
            self.assertIn("PPR999", text)
            self.assertIn("333", text)
            self.assertIn("no identifier is printed", text)

    def test_a_record_cached_without_an_abstract_is_asked_again(self):
        asked = []

        def search(pmids, email):
            asked.extend(pmids)
            return {p: {"pmcid": "", "open_access": False, "title": "T", "abstract": ""} for p in pmids}

        with tempfile.TemporaryDirectory() as tmp:
            cache = E.Cache(tmp)
            cache.records["111"] = {"pmcid": "", "open_access": False, "title": "old shape"}
            cache.save_records()
            E.build(self._artefact(), INDEX, "oga", E.Cache(tmp), search=search,
                    fetch=lambda p, e: "", sleep=lambda s: None,
                    preprint_search=lambda ids, e: {})
            self.assertIn("111", asked)

    def test_files_split_under_the_platforms_limit(self):
        row = E.row_for("PMC", "PMC1", "oga", [{"position": "1.1", "prefix": "x", "exact": "y",
                                                 "postfix": "", "section": "Methods",
                                                 "tags": [{"name": "n", "uri": "http://u"}]}])
        with tempfile.TemporaryDirectory() as tmp:
            # Even one small file goes in a bundle: .json inside .tar.gz.
            one = E.write_files([row] * 3, tmp, "one")
            self.assertEqual([p.name for p in one], ["one.part001.json", "one.bundle01.tar.gz"])
            self.assertEqual(len(one[0].read_text().splitlines()), 3)
            self.assertEqual(json.loads(one[0].read_text().splitlines()[0])["id"], "PMC1")
            with tarfile.open(one[-1]) as tar:
                self.assertEqual(tar.getnames(), ["one.part001.json"])

            many = E.write_files([row] * (E.MAX_ROWS_PER_FILE + 1), tmp, "many")
            names = [p.name for p in many]
            self.assertEqual(names, ["many.part001.json", "many.part002.json",
                                     "many.bundle01.tar.gz"])
            self.assertEqual(len(many[0].read_text().splitlines()), E.MAX_ROWS_PER_FILE)
            with tarfile.open(many[-1]) as tar:
                self.assertEqual(sorted(tar.getnames()), names[:2])

    def test_a_bundle_holds_nothing_but_the_json_files(self):
        # getnames() hides PAX header members, so read the raw blocks: the
        # platform's loader opens every member, a hidden one included.
        import gzip
        row = E.row_for("MED", "1", "oga", [dict(GOOD_ANN, section="Abstract")])
        with tempfile.TemporaryDirectory() as tmp:
            bundle = E.submission_files(E.write_files([row], tmp, "plain"))[0]
            raw = gzip.decompress(bundle.read_bytes())
            self.assertNotIn(b"PaxHeader", raw)
            with tarfile.open(bundle) as tar:
                self.assertEqual([m.type for m in tar.getmembers()], [tarfile.REGTYPE])

    def test_a_bundle_holds_at_most_ten_files(self):
        row = E.row_for("MED", "1", "oga", [dict(GOOD_ANN, section="Abstract")])
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(E, "MAX_ROWS_PER_FILE", 1):
            written = E.write_files([row] * 23, tmp, "big")
            bundles = E.submission_files(written)
            self.assertEqual([b.name for b in bundles],
                             ["big.bundle01.tar.gz", "big.bundle02.tar.gz", "big.bundle03.tar.gz"])
            sizes = []
            for b in bundles:
                with tarfile.open(b) as tar:
                    sizes.append(len(tar.getnames()))
            self.assertEqual(sizes, [10, 10, 3])


def mock_urlopen_forbidden():
    """No network: a test that reaches for it fails loudly rather than waiting."""
    from unittest import mock

    def refuse(*args, **kwargs):
        raise AssertionError("this path must not make a request")
    return mock.patch.object(E, "urlopen", refuse)


class _FakeStorage:
    """The four calls the submission half makes, over a dict."""

    def __init__(self, objects=None):
        self.objects = objects or {}
        self.puts = []

    def fput_object(self, bucket, name, path, content_type=None):
        self.puts.append((bucket, name, path, content_type))
        self.objects[(bucket, name)] = Path(path).read_bytes()

    def stat_object(self, bucket, name):
        return type("Stat", (), {"size": len(self.objects[(bucket, name)])})()

    def list_objects(self, bucket):
        return [type("Obj", (), {"object_name": n})() for (b, n) in self.objects if b == bucket]

    def get_object(self, bucket, name):
        data = self.objects[(bucket, name)]  # KeyError when absent, as S3Error would be
        return type("Resp", (), {"read": lambda self: data, "close": lambda self: None})()


class SubmissionIsExplicitAndReadBackTests(SimpleTestCase):

    def test_what_is_sent_is_the_bundles(self):
        written = [Path("a.part001.json"), Path("a.part002.json"),
                   Path("a.bundle01.tar.gz"), Path("a.bundle02.tar.gz")]
        self.assertEqual(E.submission_files(written),
                         [Path("a.bundle01.tar.gz"), Path("a.bundle02.tar.gz")])
        self.assertEqual(E.submission_files([]), [])

    def test_no_credentials_is_a_refusal_naming_both_variables(self):
        with self.assertRaises(E.SubmissionRefused) as caught:
            E.storage_client(environ={})
        for var in E.CREDENTIAL_VARS:
            self.assertIn(var, str(caught.exception))
        self.assertIn("Nothing was sent", str(caught.exception))

    def test_no_driver_is_a_refusal_naming_the_install(self):
        environ = {E.CREDENTIAL_VARS[0]: "u", E.CREDENTIAL_VARS[1]: "p"}
        import builtins
        real_import = builtins.__import__

        def no_minio(name, *args, **kwargs):
            if name == "minio":
                raise ImportError(name)
            return real_import(name, *args, **kwargs)

        builtins.__import__ = no_minio
        try:
            with self.assertRaises(E.SubmissionRefused) as caught:
                E.storage_client(environ=environ)
        finally:
            builtins.__import__ = real_import
        self.assertIn("pip install minio", str(caught.exception))

    def test_client_is_built_from_the_environment_and_never_the_command_line(self):
        seen = {}

        def driver(endpoint, access_key, secret_key, secure, region):
            seen.update(endpoint=endpoint, user=access_key, password=secret_key, secure=secure,
                        region=region)
            return "client"

        environ = {E.CREDENTIAL_VARS[0]: "user", E.CREDENTIAL_VARS[1]: "secret"}
        self.assertEqual(E.storage_client(environ=environ, driver=driver), "client")
        # The region is named, so the driver never asks the bucket for it --
        # a GET the edge challenged on 5 Dec 2026, where the upload goes through.
        self.assertEqual(seen, {"endpoint": E.STORAGE_ENDPOINT, "user": "user",
                                "password": "secret", "secure": True,
                                "region": E.STORAGE_REGION})

    def test_the_endpoint_may_be_written_as_a_web_address(self):
        # The client refuses "https://host" outright ("path in endpoint is not
        # allowed"), and an email is where the endpoint will come from.
        self.assertEqual(E.storage_endpoint("annotations.europepmc.org"),
                         ("annotations.europepmc.org", True))
        self.assertEqual(E.storage_endpoint(" https://annotations.europepmc.org/ "),
                         ("annotations.europepmc.org", True))
        self.assertEqual(E.storage_endpoint("http://minio.example:9000"),
                         ("minio.example:9000", False))
        for bad in ("https://annotations.europepmc.org/submissions", "", "ftp://x"):
            with self.assertRaises(E.SubmissionRefused) as caught:
                E.storage_endpoint(bad)
            self.assertIn(E.ENDPOINT_VAR, str(caught.exception))

    def test_submit_without_apply_is_refused_before_anything_is_fetched(self):
        with mock_urlopen_forbidden():
            code = E.main(["--submit", "--provider", "oga"])
        self.assertEqual(code, 2)

    def test_submit_puts_into_submissions_and_reads_the_size_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "oga_annotations.2026_09_18_1200.jsonl"
            path.write_text('{"src": "MED"}\n')
            storage = _FakeStorage()
            lines = []
            name = E.submit(path, storage, say=lambda *a, **k: lines.append(" ".join(map(str, a))))
            self.assertEqual(name, path.name)
            self.assertEqual(storage.puts, [(E.SUBMISSIONS_BUCKET, path.name, str(path),
                                             "application/octet-stream")])
            self.assertTrue(any("read back" in l for l in lines))
            self.assertTrue(any(f"--results {path.name}" in l for l in lines))

    def test_a_short_read_back_is_refused_not_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.jsonl"
            path.write_text("abc")
            storage = _FakeStorage()
            storage.stat_object = lambda bucket, name: type("Stat", (), {"size": 1})()
            with self.assertRaises(E.SubmissionRefused) as caught:
                E.submit(path, storage, say=lambda *a, **k: None)
            self.assertIn("send it again", str(caught.exception))

    def test_a_missing_file_sends_nothing(self):
        storage = _FakeStorage()
        with self.assertRaises(E.SubmissionRefused):
            E.submit("/no/such/file.jsonl", storage, say=lambda *a, **k: None)
        self.assertEqual(storage.puts, [])

    def test_results_fetches_both_files_or_says_they_are_not_there_yet(self):
        storage = _FakeStorage({
            (E.RESULTS_BUCKET, "Result_x.jsonl.txt"): b"Annotations Loading performed successfully",
            (E.SUBMISSIONS_BUCKET, "Log_x.jsonl.txt"): b"Loading starting",
            (E.RESULTS_BUCKET, "Result_older.txt"): b"failed",
        })
        lines = []
        say = lambda *a, **k: lines.append(" ".join(map(str, a)))
        self.assertTrue(E.results(storage, "x.jsonl", say=say))
        text = "\n".join(lines)
        self.assertIn("performed successfully", text)
        self.assertIn("Loading starting", text)
        lines.clear()
        self.assertFalse(E.results(storage, "never-sent.jsonl", say=say))
        self.assertIn("not there yet", "\n".join(lines))
        lines.clear()
        self.assertTrue(E.results(storage, say=say))
        self.assertIn("Result_older.txt", "\n".join(lines))
        self.assertIn("Result_x.jsonl.txt", "\n".join(lines))


def _preprint(journal="", title="T", abstract=""):
    return {"journal": journal, "title": title, "abstract": abstract}


class PreprintsAreAnnotatedOnTheirOwnRecordAndThroughTheirJournalArticleTests(SimpleTestCase):
    """Europe PMC takes a preprint as src "PPR" with its PPR id (6 Oct 2026),
    so a preprint is annotated on its own title and abstract; and through the
    journal article it became, whose reagents it joins. Either way only where
    the identifier is printed."""

    def test_the_preprint_record_is_read_for_its_journal_version_and_its_text(self):
        payload = {"resultList": {"result": [
            {"id": "PPR1", "title": "A title", "abstractText": "An abstract.",
             "commentCorrectionList": {"commentCorrection": [
                 {"source": "MED", "id": "35491809", "type": "Preprint of"}]}},
            {"id": "PPR2", "commentCorrectionList": {"commentCorrection": [
                {"source": "MED", "id": "999", "type": "Comment in"}]}},
            {"id": "PPR3"}]}}
        self.assertEqual(E.preprints_from(payload), {
            "PPR1": _preprint("35491809", "A title", "An abstract."),
            "PPR2": _preprint("", "", ""),
            "PPR3": _preprint("", "", "")})

    def _artefact(self):
        return {"rrids": ["AB_10679421", "AB_2881555"], "tokens": [],
                # 111 used MAB7778; PPR1 used the Proteintech antibody and became 111;
                # PPR2 became 777, not in the snapshot; PPR3 became nothing.
                "papers": ["0:1", "1:1", "0:1", "0:1"],
                "by_pmid": {"111": 0, "PPR1": 1, "PPR2": 2, "PPR3": 3}}

    def _build(self, preprints):
        text = ("<article><body><p>Blots used MAB7778 (Bio-Techne) and "
                "66140-1-Ig (Proteintech) at 1:1000.</p></body></article>")

        def search(pmids, email):
            return {p: {"pmcid": f"PMC{p}", "open_access": True, "title": "T", "abstract": ""}
                    for p in pmids}

        with tempfile.TemporaryDirectory() as tmp:
            return E.build(self._artefact(), INDEX, "oga", E.Cache(tmp), search=search,
                           fetch=lambda p, e: text, sleep=lambda s: None,
                           preprint_search=lambda ids, e: preprints,
                           # The text prints both antibodies with their
                           # suppliers, so the unattributed rule would find the
                           # second in 777 too; this class is about which
                           # reagents a preprint passes to its journal article.
                           unattributed_ids=False)

    def test_reagents_join_the_journal_article_and_a_new_one_is_added(self):
        rows, report = self._build({"PPR1": _preprint("111"), "PPR2": _preprint("777"),
                                    "PPR3": _preprint("")})
        exact = {r["id"]: sorted(a["exact"] for a in r["anns"]) for r in rows}
        # 111 gains the preprint's antibody; 777 is the preprint's alone.
        self.assertEqual(exact, {"PMC111": ["66140-1-Ig", "MAB7778"], "PMC777": ["MAB7778"]})
        self.assertEqual(report["preprints"]["journal_version_added"], ["777"])
        self.assertEqual(report["preprints"]["journal_version_already_in_snapshot"], ["111"])
        self.assertEqual(report["left_out"]["preprint_not_printed"], ["PPR3"])

    def test_a_preprint_that_prints_the_identifier_gets_its_own_row(self):
        rows, report = self._build({
            "PPR1": _preprint("111"),
            "PPR2": _preprint("", abstract="Western blots with MAB7778 from Bio-Techne."),
            "PPR3": _preprint("", title="A study", abstract="No reagent named.")})
        own = [r for r in rows if r["src"] == "PPR"]
        self.assertEqual([(r["id"], [a["exact"] for a in r["anns"]]) for r in own],
                         [("PPR2", ["MAB7778"])])
        self.assertEqual(own[0]["anns"][0]["section"], "Abstract")
        self.assertEqual(E.validate_row(own[0], provider="oga"), [])
        self.assertEqual(report["preprints"]["own_record"], ["PPR2"])
        self.assertEqual(report["left_out"]["preprint_not_printed"], ["PPR3"])

    def test_a_preprint_cached_in_the_old_shape_is_asked_again(self):
        asked = []

        def preprint_search(ids, email):
            asked.extend(ids)
            return {i: _preprint("") for i in ids}

        artefact = {"rrids": ["AB_10679421"], "tokens": [], "papers": ["0:1"],
                    "by_pmid": {"PPR5": 0}}
        with tempfile.TemporaryDirectory() as tmp:
            cache = E.Cache(tmp)
            cache.preprints["PPR5"] = ""   # the 29 Sep cache held a bare journal id
            cache.save_preprints()
            E.build(artefact, INDEX, "oga", E.Cache(tmp), search=lambda p, e: {},
                    fetch=_no_network, sleep=lambda s: None, preprint_search=preprint_search)
        self.assertEqual(asked, ["PPR5"])

    def test_a_connection_dropped_mid_reply_is_a_failure_counted_not_the_end_of_the_run(self):
        # ConnectionResetError is an OSError and not a URLError, so it went
        # past every handler and stopped the first full run (4 Dec 2026).
        artefact = {"rrids": ["AB_10679421"], "tokens": [], "papers": ["0:1"],
                    "by_pmid": {"PPR5": 0}}

        import http.client
        for error in (ConnectionResetError(104, "Connection reset by peer"),
                      http.client.IncompleteRead(b"half a reply")):
            def dropped(ids, email):
                raise error

            with self.subTest(error=type(error).__name__), tempfile.TemporaryDirectory() as tmp:
                _, report = E.build(artefact, INDEX, "oga", E.Cache(tmp), search=lambda p, e: {},
                                    fetch=_no_network, sleep=lambda s: None,
                                    preprint_search=dropped)
                self.assertGreaterEqual(report["failures"], 1)

    def test_a_refusal_that_passes_is_waited_out_not_counted(self):
        from urllib.error import HTTPError
        artefact = {"rrids": ["AB_10679421"], "tokens": [], "papers": ["0:1"],
                    "by_pmid": {"PPR5": 0}}
        tries, waits = [], []

        def busy_once(ids, email):
            tries.append(ids)
            if len(tries) == 1:
                raise HTTPError("u", 503, "Service Temporarily Unavailable", None, None)
            return {"PPR5": _preprint("")}

        with tempfile.TemporaryDirectory() as tmp:
            _, report = E.build(artefact, INDEX, "oga", E.Cache(tmp), search=lambda p, e: {},
                                fetch=_no_network, sleep=waits.append, preprint_search=busy_once)
        self.assertEqual(len(tries), 2)
        self.assertIn(E.RETRY_WAITS[1], waits)
        self.assertEqual(report["failures"], 0)
        self.assertEqual(report["left_out"]["preprint_not_printed"], ["PPR5"])

    def test_a_preprint_europe_pmc_does_not_hold_is_listed_apart(self):
        artefact = {"rrids": ["AB_10679421"], "tokens": [], "papers": ["0:1", "0:1"],
                    "by_pmid": {"PPR5": 0, "PPR6": 1}}
        with tempfile.TemporaryDirectory() as tmp:
            _, report = E.build(artefact, INDEX, "oga", E.Cache(tmp), search=lambda p, e: {},
                                fetch=_no_network, sleep=lambda s: None,
                                preprint_search=lambda ids, e: {"PPR5": _preprint("")})
        self.assertEqual(report["left_out"]["preprint_not_printed"], ["PPR5"])
        self.assertEqual(report["left_out"]["preprint_not_in_europe_pmc"], ["PPR6"])


class TheTextAroundASpanIsTheRecordsTextTests(SimpleTestCase):
    """Europe PMC: exact, with its prefix and postfix, must match the text of
    the record (6 Oct 2026). Inline markup is formatting, not a word break."""

    def test_inline_markup_leaves_no_space_and_block_markup_does(self):
        record = {"title": "Ca<sup>2+</sup> and <i>TARDBP</i> in <b>HAP1</b> cells",
                  "abstract": "<h4>Methods</h4>Blots used MAB7778.<p>Next.</p>"}
        self.assertEqual(E.abstract_blocks(record), [
            ("Title", "Ca2+ and TARDBP in HAP1 cells"),
            ("Abstract", "Methods Blots used MAB7778. Next.")])


SHARED_INDEX = {
    "source": "https://onlygoodantibodies.co.uk",
    "aliases": {"synaptotagmin-1": "SYT1"},
    "antibodies": {
        # Synaptic Systems' SYT1 antibody and BioLegend's anti-mouse CD86 are
        # both 105011: the snapshot attributed the CD86 papers to SYT1.
        "AB_887832": {"n": "105011", "g": "SYT1", "s": "Synaptic Systems", "cl": "41.1",
                      "a": {"WB": 2, "IP": 2, "IF": 1, "FC": 2}},
        "AB_2631286": {"n": "12041", "g": "NR3C1", "s": "Cell Signaling Technology",
                       "cl": "D6H2L", "a": {"WB": 2, "IP": 0, "IF": 0, "FC": 2}},
        "AB_2144452": {"n": "10374-2-AP", "g": "MMP7", "s": "Proteintech",
                       "a": {"WB": 2, "IP": 2, "IF": 0, "FC": 0}},
    },
}


def _article(*methods):
    paras = "".join(f"<p>{m}</p>" for m in methods)
    return ("<article><front><article-meta><title-group><article-title>Macrophages in "
            "tumours</article-title></title-group></article-meta></front><body>"
            f"<sec><title>Materials and methods</title>{paras}</sec></body></article>")


def _marks(xml, *rrids):
    reagents = E.reagents_for({r: {"applications": ["WB"]} for r in rrids}, SHARED_INDEX)
    refused = []
    anns, _ = E.annotate(E.sections_from_jats(xml), reagents, SHARED_INDEX["source"],
                         refused=refused)
    return [a["exact"] for a in anns], refused


class AnotherSuppliersProductWithTheSameNumberIsNotMarkedTests(SimpleTestCase):
    """The test bundle of 5 Nov 2026 linked 92 CD86 papers to SYT1's results.
    A refused span is listed, never dropped in silence."""

    def test_a_number_whose_clause_names_another_supplier_is_refused(self):
        marks, refused = _marks(_article(
            "Cells were stained with APC anti-mouse CD86 (BioLegend, Cat# 105011) and "
            "anti-synaptotagmin-1 from Synaptic Systems for comparison."), "AB_887832")
        self.assertEqual(marks, [])
        self.assertEqual([r["reason"] for r in refused], ["another_supplier"])
        self.assertIn("[105011]", refused[0]["context"])

    def test_a_number_in_an_article_that_never_names_the_reagent_is_refused(self):
        """No supplier in the clause at all — BioLegend is in another sentence."""
        marks, refused = _marks(_article(
            "CD86 (Clone: GL-1, Catalog: 105011) was used at 1:100.",
            "All flow antibodies were from BioLegend."), "AB_887832")
        self.assertEqual(marks, [])
        self.assertEqual([r["reason"] for r in refused], ["article_never_names_it"])

    def test_the_real_reagent_is_still_marked(self):
        """A neighbour's supplier, outside the number's own brackets, is not the
        number's: the Abcam is the LAMP1 antibody's."""
        marks, refused = _marks(_article(
            "Antibodies against LAMP1 (ab24170, Abcam), GR (#12041) and Rab7 (#9367) "
            "came from Cell Signaling Technology."), "AB_2631286")
        self.assertEqual(marks, ["12041"])
        self.assertEqual(refused, [])

    def test_naming_the_gene_or_an_alias_is_enough_where_no_supplier_is_named(self):
        marks, _ = _marks(_article("Synaptotagmin-1 was detected with antibody 105011 at 1:1000."),
                          "AB_887832")
        self.assertEqual(marks, ["105011"])

    def test_a_prefixed_code_belongs_to_one_supplier_and_is_not_asked(self):
        """A paper that misnames the supplier still used the product its code names."""
        marks, refused = _marks(_article("p62 (Invitrogen, 10374-2-AP) at 1:1000."), "AB_2144452")
        self.assertEqual(marks, ["10374-2-AP"])
        self.assertEqual(refused, [])

    def test_an_rrid_is_never_refused(self):
        marks, _ = _marks(_article("CD86 (BioLegend, RRID:AB_887832) at 1:100."), "AB_887832")
        self.assertEqual(marks, ["RRID:AB_887832"])

    def test_ordinary_words_are_not_suppliers(self):
        self.assertEqual(E.suppliers_named("the sigma receptor in Pierce IP Lysis Buffer, bd"), set())
        self.assertEqual(E.suppliers_named("Sigma-Aldrich, Invitrogen and BD Pharmingen"),
                         {"MilliporeSigma", "Thermo Fisher Scientific", "BD Biosciences"})

    def test_the_build_report_lists_each_refusal_under_its_article(self):
        artefact = {"rrids": ["AB_887832"], "tokens": [], "papers": ["0:1"], "by_pmid": {"111": 0}}
        xml = _article("Macrophages were stained with anti-CD86 (BioLegend, 105011) for 30 min.")

        def search(pmids, email):
            return {"111": {"pmcid": "PMC111", "open_access": True, "title": "T", "abstract": "A"}}

        with tempfile.TemporaryDirectory() as tmp:
            rows, report = E.build(artefact, SHARED_INDEX, "oga", E.Cache(tmp), search=search,
                                   fetch=lambda pmcid, email: xml, sleep=lambda s: None,
                                   preprint_search=lambda ids, e: {})
        self.assertEqual(rows, [])
        self.assertEqual([(r["id"], r["reason"]) for r in report["refused_spans"]],
                         [("PMC111", "another_supplier")])
        lines = []
        E.print_report(report, say=lambda *a, **k: lines.append(" ".join(map(str, a))))
        self.assertTrue(any("spans refused" in line and "1" in line for line in lines), lines)

    def test_what_real_methods_sections_print_is_still_read_as_the_supplier(self):
        """From the 5 Nov bundle's refusals, re-checked by hand: each of these is
        Cell Signaling's antibody, and each was refused before the spelling and
        the clause were widened."""
        for text in (
                "Rab7Cell Signaling TechnologyCat# 12041, RRID: AB_1904103GM130BD BiosciencesCat",
                "anti-GR (No. 12041) from CellSignaling Technology.",
                "GR (#12041, 1:1000, Cell Signal Technology, MA, USA) was used.",
                "PARP (1:1000, cat. 12041) from Cell Signaling Technology, and caspase from Abcam.",
                "GR (#12041, New England Biolabs, Frankfurt, Germany) was used."):
            with self.subTest(text=text):
                marks, refused = _marks(_article(text), "AB_2631286")
                self.assertEqual(marks, ["12041"], refused)

    def test_a_previous_sentence_or_a_later_reagent_is_not_the_clause(self):
        s = "Antibodies were from R&D Systems, MN, United States. GR (cat#12041) and actin."
        i = s.index("12041")
        self.assertEqual(E.suppliers_named(E.reagent_clause(s, i, i + 5)), set())


class TheExtensionAndTheAnnotationsRefuseTheSameNumbersTests(SimpleTestCase):
    """`core/data/shared_number_vectors.json` is read by this suite and by
    `browser-extension/test/matcher.test.mjs`, so the all-digit rule cannot
    drift between the two tools. Its spellings are what `index.json` ships."""

    VECTORS = json.loads((Path(E.__file__).resolve().parent / "data" /
                          "shared_number_vectors.json").read_text())

    def test_the_spellings_in_the_file_are_the_ones_shipped(self):
        self.assertEqual(self.VECTORS["supplier_spellings"], E.supplier_payload())

    def test_every_vector(self):
        aliases = {}
        for alias, gene in self.VECTORS["aliases"].items():
            aliases.setdefault(gene, []).append(alias)
        for case in self.VECTORS["cases"]:
            with self.subTest(case=case["name"]):
                r = case["record"]
                reagent = {"supplier": r["s"], "gene": r["g"], "clone": r["cl"],
                           "gene_names": aliases.get(r["g"], []), "rrid": "AB_0",
                           "catalogue": case["number"]}
                text = case["text"]
                start = text.index(case["number"])
                got = E.shared_number_refusal(reagent, text, start, start + len(case["number"]),
                                              case["page"] or text)
                self.assertEqual(got, case["expect"])


def _found(xml, attributed=()):
    """Spans drawn when the paper is credited with ``attributed`` and the build
    may also find identifiers only one product carries."""
    reagents = E.reagents_for({r: {"applications": ["WB"]} for r in attributed}, UNATTRIBUTED_INDEX)
    refused, added = [], []
    anns, _ = E.annotate(E.sections_from_jats(xml), reagents, UNATTRIBUTED_INDEX["source"],
                         refused=refused, extra=E.unattributed_keys(UNATTRIBUTED_INDEX),
                         added=added)
    return [a["exact"] for a in anns], refused, added


UNATTRIBUTED_INDEX = {
    "source": "https://onlygoodantibodies.co.uk",
    "antibodies": {
        "AB_1845834": {"n": "HPA023873", "g": "C9orf72", "s": "Atlas Antibodies",
                       "a": {"WB": 2, "IP": 0, "IF": 1, "FC": 0}},
        "AB_10709750": {"n": "sc-138763", "g": "C9orf72", "s": "Santa Cruz Biotechnology",
                        "a": {"WB": 2, "IP": 0, "IF": 0, "FC": 0}},
        "AB_659884": {"n": "9532", "g": "PARP1", "s": "Cell Signaling Technology",
                      "a": {"WB": 2, "IP": 0, "IF": 0, "FC": 0}},
        "AB_2144452": {"n": "MAB1234", "g": "MMP7", "s": "R&D Systems",
                       "a": {"WB": 2, "IP": 0, "IF": 0, "FC": 0}},
    },
}


class AnIdentifierOnlyOneProductCarriesIsFoundWithoutCiteAbsWordTests(SimpleTestCase):
    """CiteAb credited Satoh 2012 (PMC3506947) with sc-138763 alone; the paper
    prints HPA023873 forty-four times and none was annotated (owner's review,
    4 Dec 2026). A prefixed catalogue number or an RRID names one product, so
    it is found in any paper the snapshot lists; a bare number is not."""

    def test_a_prefixed_number_the_snapshot_missed_is_found(self):
        marks, _, added = _found(_article(
            "C9orf72 was detected with sc-138763 (Santa Cruz) or HPA023873 (Sigma)."),
            attributed=["AB_10709750"])
        self.assertEqual(marks, ["sc-138763", "HPA023873"])
        self.assertEqual([a["catalogue"] for a in added], ["HPA023873"])

    def test_an_all_digit_number_still_needs_the_snapshot(self):
        marks, _, _ = _found(_article(
            "PARP1 was blotted with Cell Signaling antibody #9532 at 1:1000."))
        self.assertEqual(marks, [])

    def test_a_clause_naming_another_supplier_refuses_it(self):
        marks, refused, _ = _found(_article(
            "MMP7 was detected with anti-MMP7 (Millipore, MAB1234) at 1:500."))
        self.assertEqual(marks, [])
        self.assertEqual(refused[0]["reason"], "unattributed_another_supplier")

    def test_an_article_that_never_names_it_refuses_it(self):
        marks, refused, _ = _found(_article(
            "Patient HPA023873 was enrolled in the second cohort."))
        self.assertEqual(marks, [])
        self.assertEqual(refused[0]["reason"], "unattributed_article_never_names_it")

    def test_an_rrid_is_found_on_its_own(self):
        marks, _, added = _found(_article("Antibodies: RRID:AB_1845834 was used."))
        self.assertEqual(marks, ["RRID:AB_1845834"])
        self.assertEqual(len(added), 1)

    def test_the_snapshots_own_reagents_keep_their_rules(self):
        """A key the paper's own reagent holds is never replaced by the
        unattributed one, so an attributed span is not reported as added."""
        _, _, added = _found(_article("C9orf72 (Santa Cruz, sc-138763) at 1:200."),
                             attributed=["AB_10709750"])
        self.assertEqual(added, [])


class APaperCiteAbDoesNotListIsReadOnlyForWhatItPrintsTests(SimpleTestCase):
    """Searching Europe PMC and NCBI for an identifier finds papers CiteAb never
    listed (4 Dec 2026). Silent failures pinned: a bare number asked of a
    search index (anybody's number); a search hit drawn as a mark without the
    text bearing it out; a paper the snapshot holds read twice; a found paper
    that marks nothing reported as a CiteAb gap."""

    def test_only_identifiers_one_product_carries_are_asked(self):
        from core import europepmc_discovery as D
        terms = D.search_terms(UNATTRIBUTED_INDEX)
        asked = {t for _, t in terms}
        self.assertIn("HPA023873", asked)
        self.assertIn("AB_659884", asked, "an RRID is one product's whatever its catalogue")
        self.assertNotIn("9532", asked)
        self.assertEqual({s for s, t in terms if t == "HPA023873"}, {"ncbi"})
        self.assertEqual({s for s, t in terms if t == "AB_1845834"}, {"annotations", "ncbi"})
        every = D.search_terms(UNATTRIBUTED_INDEX, D.ALL_SOURCES)
        self.assertEqual({s for s, t in every if t == "HPA023873"}, {"epmc", "ncbi"})

    def test_a_phrase_ncbi_has_never_seen_finds_nothing_not_everything(self):
        from core import europepmc_discovery as D

        def fallback(url, email):
            return {"esearchresult": {"count": "2407287", "idlist": ["1", "2", "3"],
                                      "warninglist": {"phrasesignored": [],
                                                      "quotedphrasesnotfound": ['"AB_3760205"']}}}

        def found(url, email):
            return {"esearchresult": {"count": "2", "idlist": ["7", "8"]}}

        self.assertEqual(D.ncbi_ids("AB_3760205", None, fetch=fallback), [])
        self.assertEqual([r["pmcid"] for r in D.ncbi_ids("AB_615042", None, fetch=found)],
                         ["PMC7", "PMC8"])

    def test_hits_are_joined_resolved_cached_and_the_snapshot_left_out(self):
        from core import europepmc_discovery as D
        asked = []

        def finder(source):
            def go(term, email):
                asked.append((source, term))
                if term == "HPA023873" and source == "epmc":
                    return [{"pmid": "900", "pmcid": "PMC900"}, {"pmid": "111", "pmcid": ""}]
                if term == "HPA023873" and source == "ncbi":
                    return [{"pmid": "", "pmcid": "PMC900"}, {"pmid": "", "pmcid": "PMC901"},
                            {"pmid": "", "pmcid": "PMC902"}]
                return []
            return go

        finders = {s: finder(s) for s in D.ALL_SOURCES}
        resolve = lambda pmcids, email: {p: {"PMC901": "901"}.get(p, "") for p in pmcids}
        with tempfile.TemporaryDirectory() as tmp:
            found = D.discover(UNATTRIBUTED_INDEX, tmp, snapshot={"111": 0}, finders=finders,
                               sleep=lambda s: None, say=lambda *a, **k: None, resolve=resolve,
                               sources=D.ALL_SOURCES)
            self.assertEqual(sorted(found["by_pmid"]), ["900", "901"])
            self.assertIn("ncbi:HPA023873", found["by_pmid"]["900"])
            self.assertEqual(found["no_pmid"], ["PMC902"])
            self.assertEqual(found["already_in_snapshot"], 1)
            n = len(asked)
            D.discover(UNATTRIBUTED_INDEX, tmp, snapshot={"111": 0}, finders=finders,
                       sleep=lambda s: None, say=lambda *a, **k: None, resolve=resolve,
                       sources=D.ALL_SOURCES)
            self.assertEqual(len(asked), n, "a second run asks nothing again")

    def test_pubmed_ids_come_from_ncbis_converter_for_every_id_asked(self):
        """Europe PMC's OR-joined PMCID query answered one id of two, so most
        search-found articles were filed as having no PubMed id."""
        from core import europepmc_discovery as D
        asked = []

        def fetch(url, email):
            asked.append(url)
            return {"records": [
                {"pmcid": "PMC10002657", "pmid": 36909558, "requested-id": "PMC10002657"},
                {"pmcid": "PMC10000335", "requested-id": "PMC10000335"}]}

        got = D.pmids_for_pmcids(["PMC10002657", "PMC10000335"], None, fetch=fetch)
        self.assertEqual(got, {"PMC10002657": "36909558", "PMC10000335": ""})
        self.assertTrue(asked[0].startswith(D.NCBI_IDCONV))

    def test_a_supplier_in_the_bracket_after_an_unattributed_code_is_read(self):
        s = "Mouse monoclonal anti-α-Dystroglycan IIH6C4 antibody (Millipore, 05-593-I) was used."
        i = s.index("IIH6C4")
        self.assertIn("Millipore", E.following_bracket(s, i + 6))
        listed = "Dystroglycan IIH6C4, actin (Millipore) and tubulin."
        i = listed.index("IIH6C4")
        self.assertEqual(E.following_bracket(listed, i + 6), "", "the next reagent's bracket")
        joined = "Dystroglycan IIH6C4 and actin (Millipore)."
        self.assertEqual(E.following_bracket(joined, joined.index("IIH6C4") + 6), "")

    def test_bethyl_is_proteintech(self):
        reagent = {"catalogue": "A300-591A", "clone": "", "gene": "ARF1",
                   "gene_names": [], "supplier": "Proteintech"}
        s = "Blots were probed with A300-591A (Bethyl Laboratories) at 1:1000."
        i = s.index("A300-591A")
        self.assertIsNone(E.unattributed_refusal(reagent, s, i, i + 9, s))

    def test_a_clone_that_is_the_catalogue_number_does_not_vouch_for_itself(self):
        hermes = {"catalogue": "HERMES-1", "clone": "HERMES-1", "gene": "CD44",
                  "gene_names": [], "supplier": "DSHB"}
        line = "HERMES-1 cells (transformed melanocytes) were transfected with MC1R."
        self.assertFalse(E.article_names(hermes, line), "a cell line called HERMES-1")
        self.assertTrue(E.article_names(hermes, line + " CD44 was blotted."), "the gene still counts")
        epr = {"catalogue": "ab109267", "clone": "EPR1403", "gene": "PLCG2",
               "gene_names": [], "supplier": "Abcam"}
        self.assertTrue(E.article_names(epr, "clone EPR1403 was used"), "a separate clone still counts")

    def test_a_found_paper_is_marked_only_where_its_text_bears_it_out(self):
        artefact = {"rrids": ["AB_10709750"], "tokens": [], "papers": ["0:1"],
                    "by_pmid": {"111": 0}}
        texts = {
            "PMC900": _article("C9orf72 was blotted with HPA023873 (Atlas Antibodies) at 1:500."),
            "PMC901": _article("Strain HPA023873 was isolated from soil."),
        }

        def search(pmids, email):
            return {p: {"pmcid": f"PMC{p}", "open_access": True, "title": "T", "abstract": ""}
                    for p in pmids}

        with tempfile.TemporaryDirectory() as tmp:
            rows, report = E.build(artefact, UNATTRIBUTED_INDEX, "oga", E.Cache(tmp),
                                   search=search, fetch=lambda p, e: texts.get(p, _article("x")),
                                   sleep=lambda s: None, preprint_search=_no_network,
                                   say=lambda *a, **k: None,
                                   discovered={"900": ["epmc:HPA023873"], "901": ["epmc:HPA023873"],
                                               "111": ["epmc:sc-138763"]})
        found = report["found_by_search"]
        self.assertEqual(found["papers"], ["900", "901"], "111 is the snapshot's, read once")
        self.assertEqual(found["annotated"], ["900"])
        self.assertEqual(found["not_printed"], ["901"])
        self.assertNotIn("901", report["left_out"]["identifier_not_printed"])
        self.assertEqual([(r["id"], [a["exact"] for a in r["anns"]]) for r in rows],
                         [("PMC900", ["HPA023873"])])


BARE_INDEX = {
    "source": "https://onlygoodantibodies.co.uk",
    "aliases": {"beclin 1": "BECN1", "nrf2": "NFE2L2"},
    "antibodies": {
        "AB_659884": {"n": "9532", "g": "PARP1", "s": "Cell Signaling Technology", "cl": "46D11"},
        "AB_1903911": {"n": "3495", "g": "BECN1", "s": "Cell Signaling Technology", "cl": "D40C5"},
        "AB_2715528": {"n": "12721", "g": "NFE2L2", "s": "Cell Signaling Technology",
                       "cl": "D1Z9C"},
        "AB_0012041": {"n": "12041", "g": "ACSL5", "s": "Cell Signaling Technology"},
        # One number, two suppliers: neither is offered without CiteAb's word.
        "AB_0002527": {"n": "2527", "g": "TFRC", "s": "Cell Signaling Technology"},
        "AB_0002528": {"n": "2527", "g": "CD86", "s": "BioLegend"},
    },
}


def _bare(*methods, bare_numbers=True):
    refused, added = [], []
    anns, _ = E.annotate(E.sections_from_jats(_article(*methods)), [], BARE_INDEX["source"],
                         refused=refused, added=added,
                         extra=E.unattributed_keys(BARE_INDEX, bare_numbers=bare_numbers))
    return [a["exact"] for a in anns], [r["reason"] for r in refused]


class ABareCellSignalingNumberNeedsTheTextToTieItToSupplierAndTargetTests(SimpleTestCase):
    """Cell Signaling's numbers are bare digits, so without CiteAb's word one
    is marked only where the text ties it to Cell Signaling and to its target
    (trial of 4 Dec 2026, every sentence below is one it met). Silent failures
    pinned: a Tocris compound, a lab value or a range drawn as an antibody; a
    number two suppliers share offered at all; the rule on without asking."""

    def test_off_unless_asked(self):
        self.assertEqual(_bare("NRF2 (Cell Signaling Technology, Cat# 12721) at 1:1000.",
                               bare_numbers=False)[0], [])

    def test_the_clause_names_the_supplier_and_the_article_the_target(self):
        self.assertEqual(_bare("NRF2 (1:1000, Cell Signaling Technology, Cat# 12721).")[0],
                         ["12721"])

    def test_the_supplier_named_once_for_a_list_counts_where_the_target_is_beside_it(self):
        marks, _ = _bare("Beclin1 (#3495), LC3 (#4108) and p62 (#5114) were purchased "
                         "from Cell Signaling Technology.")
        self.assertEqual(marks, ["3495"], "Beclin1 is the alias beclin 1 without its space")

    def test_the_pack_size_form_with_its_target_beside_it_needs_no_supplier(self):
        self.assertEqual(_bare("Membranes were probed with anti-Nrf2 (1:800; 12721S) and "
                               "anti-HO-1 (1:1000; 43966S).")[0], ["12721S"])

    def test_another_supplier_in_the_clause_refuses_it(self):
        marks, why = _bare("NRF2 antibody (Santa Cruz, 12721) was used at 1:500.")
        self.assertEqual((marks, why), ([], ["bare_another_supplier"]))

    def test_another_supplier_in_the_bracket_after_it_refuses_it(self):
        marks, why = _bare("NRF2 antibody 12721 (Santa Cruz) was used; other antibodies "
                           "were from Cell Signaling Technology.")
        self.assertEqual((marks, why), ([], ["bare_another_supplier"]))

    def test_the_next_reagents_bracket_is_not_its_own(self):
        """A span already inside brackets has had its supplier said; the
        bracket after the ``)`` is the next reagent's."""
        self.assertEqual(E.following_bracket("Nrf2 (Cell Signaling Technology, 12721S) "
                                             "Rabbit IgG-HRP (Abclonal, AS030).", 39), "")
        self.assertEqual(_bare("Nrf2 (Cell Signaling Technology, 12721S) Rabbit IgG-HRP "
                               "(Abclonal, AS030) was used.")[0], ["12721S"])

    def test_a_number_nothing_ties_to_the_antibody_is_refused(self):
        marks, why = _bare("Fludarabine was from Tocris (cat. no. 3495); Beclin 1 antibodies "
                           "were from Cell Signaling Technology.")
        self.assertEqual((marks, why), ([], ["bare_not_tied_to_supplier_and_target"]))

    def test_a_pack_size_form_labelled_as_another_target_is_refused(self):
        marks, why = _bare("Antibodies to cleaved caspase 9 (#9532S, 1:1000) and Bax "
                           "(#2772, 1:1000) were used.")
        self.assertEqual((marks, why), ([], ["bare_not_tied_to_supplier_and_target"]))

    def test_a_range_is_never_read_as_a_number(self):
        """Only the exact form is a key: collapsed, "1.20–41" was 12041."""
        self.assertEqual(_bare("ACSL5 antibody (Cell Signaling) was used; uric acid "
                               "4.05 (1.20–41) mg/dL.")[0], [])

    def test_a_number_two_suppliers_carry_is_not_offered(self):
        keys = E.bare_number_keys(BARE_INDEX)
        self.assertNotIn(("id", "2527"), keys)
        self.assertIn(("id", "9532s"), keys)
        self.assertNotIn(("collapsed", "12721"), keys)

    def test_the_search_asks_for_the_number_beside_the_supplier(self):
        from core import europepmc_discovery as D
        asked = {t for s, t in D.search_terms(BARE_INDEX, bare_numbers=True) if s == "ncbi"}
        self.assertTrue({"bare:9532", "9532S", "bare:12721"} <= asked)
        self.assertNotIn("bare:2527", asked)
        self.assertNotIn("bare:9532", {t for _, t in D.search_terms(BARE_INDEX)})
        self.assertEqual(D.ncbi_query("bare:9532"),
                         '"9532" AND ("Cell Signaling" OR "Cell Signalling" OR "CST")')
        self.assertEqual(D.ncbi_query("9532S"), '"9532S"')


class NCBIsCopyDecidesWhatToDownloadNeverWhatIsWrittenTests(SimpleTestCase):
    """``screen`` reads NCBI's copy first and downloads Europe PMC's only where
    it yields a mark (4 Dec 2026). Silent failures pinned: a row built from
    NCBI's text; a screened-out paper reported as nothing at all, or as a
    CiteAb gap; a kept paper Europe PMC's text then marks nothing dropped
    unlisted; a paper NCBI could not answer for screened out."""

    ARTEFACT = {"rrids": ["AB_10709750"], "tokens": [], "papers": ["0:1"],
                "by_pmid": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}}
    MARKED = _article("C9orf72 was detected with sc-138763 (Santa Cruz) at 1:200.")
    EPMC_MARKED = _article("Keywords: C9orf72", "C9orf72 was detected with sc-138763 "
                           "(Santa Cruz Biotechnology) at 1:200.")
    BLANK = _article("Nothing here names an antibody.")

    def _build(self, ncbi, epmc, screen=True, fails=False):
        downloaded = []

        def search(pmids, email):
            return {p: {"pmcid": f"PMC{p}", "open_access": True, "title": "T", "abstract": ""}
                    for p in pmids}

        def fetch(pmcid, email):
            downloaded.append(pmcid)
            return epmc[pmcid]

        def ncbi_fetch(pmcids):
            if fails:
                raise OSError("NCBI down")
            return {p: ncbi[p] for p in pmcids if ncbi.get(p)}

        with tempfile.TemporaryDirectory() as tmp:
            rows, report = E.build(self.ARTEFACT, UNATTRIBUTED_INDEX, "oga", E.Cache(tmp),
                                   search=search, fetch=fetch, sleep=lambda s: None,
                                   preprint_search=_no_network, say=lambda *a, **k: None,
                                   screen=ncbi_fetch if screen else None)
        return rows, report, downloaded

    def test_a_paper_whose_ncbi_copy_marks_nothing_is_not_downloaded_and_is_listed(self):
        rows, report, downloaded = self._build(
            ncbi={"PMC1": self.MARKED, "PMC2": self.BLANK, "PMC3": self.MARKED,
                  "PMC4": "", "PMC5": self.BLANK},
            epmc={"PMC1": self.EPMC_MARKED, "PMC3": self.BLANK, "PMC4": self.EPMC_MARKED})
        self.assertEqual(sorted(downloaded), ["PMC1", "PMC3", "PMC4"])
        screen = report["screen"]
        self.assertEqual([x["pmcid"] for x in screen["screened_out"]], ["PMC2", "PMC5"])
        self.assertEqual({x["reason"] for x in screen["screened_out"]}, {"no_mark_in_ncbi_text"})
        self.assertNotIn("2", report["left_out"]["identifier_not_printed"],
                         "not read on Europe PMC, so not a CiteAb gap")
        self.assertEqual(screen["kept_but_europe_pmc_marked_nothing"], ["PMC3"])
        self.assertEqual([(x["pmcid"], x["reason"]) for x in screen["downloaded_unscreened"]],
                         [("PMC4", "ncbi_has_no_full_text")])

    def test_rows_are_built_from_europe_pmcs_text(self):
        rows, _, _ = self._build(ncbi={"PMC1": self.MARKED, "PMC2": "", "PMC3": "",
                                       "PMC4": "", "PMC5": ""},
                                 epmc={p: self.EPMC_MARKED for p in
                                       ("PMC1", "PMC2", "PMC3", "PMC4", "PMC5")})
        row = next(r for r in rows if r["id"] == "PMC1")
        self.assertEqual(row["anns"][0]["position"], "4.1",
                         "Europe PMC's sentence count; NCBI's copy has no keywords line and says 3.1")
        self.assertIn("(Santa Cruz Biotechnology)", row["anns"][0]["postfix"])

    def test_ncbi_unreachable_screens_nothing_out(self):
        _, report, downloaded = self._build(
            ncbi={}, epmc={p: self.EPMC_MARKED for p in ("PMC1", "PMC2", "PMC3", "PMC4", "PMC5")},
            fails=True)
        self.assertEqual(len(downloaded), 5)
        self.assertEqual({x["reason"] for x in report["screen"]["downloaded_unscreened"]},
                         {"ncbi_fetch_failed"})

    def test_off_unless_asked(self):
        _, report, downloaded = self._build(
            ncbi={}, epmc={p: self.BLANK for p in ("PMC1", "PMC2", "PMC3", "PMC4", "PMC5")},
            screen=False)
        self.assertEqual(len(downloaded), 5)
        self.assertIsNone(report["screen"])

    def test_a_table_ncbi_nests_in_a_paragraph_is_still_read(self):
        """PMC5697095: cells run together as "MilliporeMAB3420" in the paragraph."""
        xml = ("<article><body><sec><title>Methods</title><p>Antibodies were:<table-wrap>"
               "<table><tr><td>Tau1</td><td>Millipore</td><td>HPA023873</td><td>1:100</td></tr>"
               "</table></table-wrap></p></sec></body></article>")
        texts = [t for _, t in E.screen_blocks(xml)]
        self.assertIn("Tau1 Millipore HPA023873 1:100", texts)
