"""The western blot check (4 Dec 2026; three results since 5 Dec): a result is the three
values Judge outcomes stores, the readers' file never writes by itself, the
number on the bulk button is what the press decides, and a decision is held:
nothing public moves until go-live applies them all."""
from __future__ import annotations

import datetime
import json
import sys
import tempfile
from pathlib import Path
from unittest import skipIf

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from OGA_website.public_snapshot import REASON, withheld
from pipeline.models import (Antibody, JudgementChange, PublicationImage, Site,
                             Target, WbBlindRead, WbBlindReading,
                             WbHeldDecision)
from pipeline.services import outcomes as outcome_svc
from pipeline.services import wb_blind_store, wb_levels
from pipeline.tests_timeouts import DB, _member_client

FUTURE = "2099-01-01T00:00:00+00:00"
PAST = "2000-01-01T00:00:00+00:00"


class _Reads:
    """Point the service at a readings file of the test's own."""

    def use_reads(self, reads):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = Path(d.name) / "reads.json"
        path.write_text(json.dumps({"reads": reads}))
        old = wb_levels.READS_PATH
        wb_levels.READS_PATH = path
        wb_levels._cache.update(mtime=None, doc=None)

        def back():
            wb_levels.READS_PATH = old
            wb_levels._cache.update(mtime=None, doc=None)
        self.addCleanup(back)

    def read(self, ab, level, at=PAST, **extra):
        return {str(ab.pk): dict({
            "gene": "CTSB", "catalogue": ab.catalogue_number, "level": level,
            "levels": [level, level], "seen": "A band is lost.",
            "read_at": at}, **extra)}


class WbLevelTests(_Reads, TestCase):
    databases = {"pipeline_db", "academy_db"}

    def setUp(self):
        self.target = Target.objects.using(DB).create(gene_name="CTSB")
        self.abs = []
        for cat in ("ZRB1635", "31718", "ab58802"):
            ab = Antibody.objects.using(DB).create(
                target=self.target, catalogue_number=cat)
            PublicationImage.objects.using(DB).create(
                antibody=ab, application_type="WB", image=f"{cat}.png")
            self.abs.append(ab)
        self.client = _member_client(self, Site.objects.using(DB).create(
            name="Leicester", short_code="LEI"))

    def _stored(self, ab):
        ab = Antibody.objects.using(DB).get(pk=ab.pk)
        axes = outcome_svc.for_gene(ab.target_id, "WB")[ab.pk]
        return (ab.wb_recommended, axes["detects"]["value"],
                axes["selective"]["value"])

    def _level(self, ab):
        ab = Antibody.objects.using(DB).get(pk=ab.pk)
        return wb_levels.level_of(
            ab.wb_recommended, outcome_svc.for_gene(ab.target_id, "WB")[ab.pk])

    def _post(self, name, body):
        return self.client.post(reverse(f"pipeline:{name}"), json.dumps(body),
                                content_type="application/json")

    def test_each_level_stores_its_three_values_and_reads_back_as_itself(self):
        ab = self.abs[0]
        for code in wb_levels.ORDER:
            flag_before = Antibody.objects.using(DB).get(pk=ab.pk).wb_recommended
            wb_levels.set_level(Antibody.objects.using(DB).get(pk=ab.pk), code,
                                actor="k")
            flag, detects, selective = wb_levels.LEVELS[code]["stores"]
            self.assertEqual(self._stored(ab), (
                flag_before if flag is None else flag, detects, selective))
            self.assertEqual(self._level(ab), code)

    def test_the_middle_result_is_one_result_and_takes_the_flag_off(self):
        """Owner, 5 Dec 2026: *Supportive, other bands present* and *Limited
        support* are one result, its own category, and nothing is
        recommended — so writing it (only ever at go-live, by ``apply_held``
        or ``clear_middle_flags``) takes the flag off. Its axes still tell it
        from *Not supportive*."""
        up, down, _ = self.abs
        wb_levels.set_level(up, "S", actor="k")
        wb_levels.set_level(down, "N", actor="k")
        for ab in (up, down):
            wb_levels.set_level(Antibody.objects.using(DB).get(pk=ab.pk), "O",
                                actor="k")
        self.assertEqual(self._stored(up), (False, "yes", "no"))
        self.assertEqual(self._stored(down), (False, "yes", "no"))
        self.assertEqual((self._level(up), self._level(down)), ("O", "O"))
        # Read as the middle result, neither is "read differently".
        reads = {}
        reads.update(self.read(up, "O"))
        reads.update(self.read(down, "O"))
        self.use_reads(reads)
        rows = wb_levels.gene_state(self.target)
        self.assertEqual([r["agrees"] for r in rows if r["read"]], [True, True])

    def _held(self, ab):
        h = wb_levels.held([ab.pk]).get(ab.pk)
        return h.level if h else None

    def test_a_press_is_held_and_nothing_public_moves_until_go_live(self):
        """Owner, 5 Dec 2026: review everything, then make it public in one
        go. A press must not reach the antibody, where the API reads it at
        once; go-live writes all three values and the history."""
        ab = self.abs[0]
        self.use_reads(self.read(ab, "S"))
        before = self._stored(ab)
        r = self._post("wb_check_set", {"antibody_id": ab.pk, "level": "S"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._stored(ab), before)
        self.assertFalse(JudgementChange.objects.using(DB).exists())
        card = next(c for c in r.json()["cards"] if c["id"] == ab.pk)
        self.assertEqual(card["held"]["code"], "S")
        self.assertNotEqual(card["now"]["code"], "S")
        self.assertTrue(card["checked"])
        self.assertTrue(card["agrees"])
        self.assertEqual(r.json()["changed"], 1)
        self.assertEqual(r.json()["holding"],
                         {"held": 1, "changes": 1, "problems": 0})

        with self.assertRaises(ValueError):
            wb_levels.apply_held(actor="k", consented=(2, 2))
        self.assertEqual(self._stored(ab), before)
        done = wb_levels.apply_held(actor="k", consented=(1, 1))
        self.assertEqual((done["applied"], done["changed"], done["left"]),
                         (1, 1, []))
        self.assertEqual(self._stored(ab), (True, "yes", "yes"))
        self.assertTrue(JudgementChange.objects.using(DB).filter(
            catalogue_number="ZRB1635", field="recommended").exists())
        self.assertEqual(wb_levels.held(), {})
        # Applied, it is still checked: the judgement's own stamp says so.
        row = next(r for r in wb_levels.gene_state(self.target)
                   if r["ab"].pk == ab.pk)
        self.assertTrue(row["checked"])
        self.assertIsNone(row["held"])

    def test_a_held_decision_on_a_blot_that_changed_is_named_and_left(self):
        """A decision is about one blot. If its number now names another
        antibody, go-live must not write it there."""
        ab, other, _ = self.abs
        wb_levels.hold(ab, "S", actor="k")
        wb_levels.hold(other, "N", actor="k")
        Antibody.objects.using(DB).filter(pk=ab.pk).update(
            catalogue_number="RENAMED")
        self.assertEqual(wb_levels.held_counts(),
                         {"held": 1, "changes": 0, "problems": 1})
        done = wb_levels.apply_held(actor="k")
        self.assertEqual(done["applied"], 1)
        self.assertIn("ZRB1635", done["left"][0])
        self.assertEqual(self._stored(ab), (False, None, None))
        self.assertTrue(WbHeldDecision.objects.using(DB).filter(
            antibody_id=ab.pk, applied_at__isnull=True).exists())

    def test_agreeing_with_what_is_published_changes_nothing_and_still_checks(self):
        ab = self.abs[0]
        wb_levels.set_level(ab, "N", actor="k")
        self.use_reads(self.read(ab, "N", at=FUTURE))
        row = wb_levels.gene_state(self.target)[0]
        self.assertFalse(row["checked"])      # judged before it was read
        self.use_reads(self.read(ab, "N"))
        r = self._post("wb_check_set", {"antibody_id": ab.pk, "level": "N"})
        self.assertEqual(r.json()["changed"], 0)
        self.assertTrue(next(c for c in r.json()["cards"]
                             if c["id"] == ab.pk)["checked"])

    def test_the_bulk_press_writes_what_its_button_counted_or_nothing(self):
        a, b, c = self.abs
        wb_levels.set_level(a, "S", actor="k")
        wb_levels.set_level(b, "N", actor="k")
        # Read after those two judgements were made, so neither is checked.
        now = timezone.now().isoformat()
        reads = {}
        reads.update(self.read(a, "S", at=now))         # same as published
        reads.update(self.read(b, "O", at=now))         # read differently
        self.use_reads(reads)                           # c: not read
        page = self.client.get(reverse("pipeline:wb_check_gene"),
                               {"gene": "CTSB"}).json()
        self.assertEqual(page["accept"], {"count": 2, "changes": 1})
        self.assertEqual(page["counts"]["not_read"], 1)

        wrong = self._post("wb_check_accept",
                           {"gene": "CTSB", "count": 3, "changes": 1})
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(self._level(b), "N")

        ok = self._post("wb_check_accept",
                        {"gene": "CTSB", "count": 2, "changes": 1})
        self.assertEqual(ok.status_code, 200, ok.content)
        # Decided and held: the public result has not moved.
        self.assertEqual((self._held(a), self._held(b)), ("S", "O"))
        self.assertEqual(self._level(b), "N")
        self.assertIsNone(self._held(c))                 # not read: untouched
        self.assertEqual(ok.json()["accept"]["count"], 0)
        self.assertEqual(ok.json()["holding"],
                         {"held": 2, "changes": 1, "problems": 0})
        wb_levels.apply_held(actor="k", consented=(2, 1))
        self.assertEqual((self._level(a), self._level(b)), ("S", "O"))
        self.assertEqual(self._stored(c), (False, None, None))

    def test_the_differences_view_holds_and_writes_only_what_differs(self):
        """Owner, 5 Dec 2026: only the blots read differently from the public
        page. The bulk press in that view must not reach a blot it does not
        draw, and a blot set this visit stays drawn."""
        a, b, c = self.abs
        wb_levels.set_level(a, "S", actor="k")
        wb_levels.set_level(b, "N", actor="k")
        now = timezone.now().isoformat()
        reads = {}
        reads.update(self.read(a, "S", at=now))         # same as published
        reads.update(self.read(b, "O", at=now))         # read differently
        self.use_reads(reads)
        url = reverse("pipeline:wb_check_gene")
        page = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        self.assertEqual([c_["id"] for c_ in page["cards"]], [b.pk])
        self.assertEqual(page["accept"], {"count": 1, "changes": 1})
        self.assertEqual(page["counts"]["figures"], 3)   # counted over the gene

        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()["genes"]
        self.assertEqual((genes[0]["differ"], genes[0]["differ_any"]), (1, 1))

        ok = self._post("wb_check_accept", {"gene": "CTSB", "count": 1,
                                            "changes": 1, "only": "differ"})
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual((self._held(b), self._level(b)), ("O", "N"))
        # ``a`` was not drawn, so it is not decided by that press.
        every = self.client.get(url, {"gene": "CTSB"}).json()["cards"]
        self.assertFalse(next(x for x in every if x["id"] == a.pk)["checked"])
        self.assertIsNone(self._held(a))
        # The blot just decided still differs from the public page, so it
        # stays in the list on a later visit too, drawn as decided: that is
        # where a decision is changed before go-live.
        self.assertEqual([x["id"] for x in ok.json()["cards"]], [b.pk])
        later = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        self.assertEqual([(x["id"], x["checked"], x["held"]["code"])
                          for x in later["cards"]], [(b.pk, True, "O")])
        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()
        self.assertEqual((genes["genes"][0]["differ"],
                          genes["genes"][0]["differ_any"]), (0, 1))
        # Once it is public the difference is over.
        wb_levels.apply_held(actor="k")
        gone = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        self.assertEqual(gone["cards"], [])

    def test_a_blot_the_readers_disagreed_on_is_put_to_a_person(self):
        """Owner, 5 Dec 2026: a blot the readers disagreed with each other on
        is shown even where their majority matches the page. One they agreed
        on and were only unsure of is not ("if they were all unsure but match
        my existing read, I don't need to look again")."""
        hard, unsure, plain = self.abs
        for ab in self.abs:
            wb_levels.set_level(ab, "O", actor="k")
        now = timezone.now().isoformat()
        self.use_reads({
            **self.read(hard, "O", at=now, levels=["O", "S", "O"]),
            **self.read(unsure, "O", at=now, unsure=2),
            **self.read(plain, "O", at=now)})
        url = reverse("pipeline:wb_check_gene")
        page = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        self.assertEqual([(c["id"], c["split"]) for c in page["cards"]],
                         [(hard.pk, True)])
        self.assertIn("The readers disagreed with each other",
                      page["cards"][0]["why"][0])
        self.assertEqual((page["counts"]["split"], page["counts"]["differ"]),
                         (1, 0))
        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()
        self.assertEqual((genes["total_split"], genes["total_differ"],
                          genes["genes"][0]["split"]), (1, 0, 1))
        # Deciding it ends it: nothing about the public page differs.
        ok = self._post("wb_check_set", {"antibody_id": hard.pk, "level": "O",
                                         "only": "differ"})
        self.assertEqual(ok.status_code, 200, ok.content)
        later = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        self.assertEqual(later["cards"], [])
        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()
        self.assertEqual(genes["total_split"], 0)

    def test_a_consistency_point_is_put_to_a_person_until_one_is_pressed(self):
        """Owner, 5 Dec 2026: "put the consistency reviews to me on the live
        site". A point names blots that look alike and were decided
        differently; its blots are drawn though nothing about them differs
        from the readers, the bulk press does not take them, and one press on
        any of them, the same result included, is the point looked at."""
        from pipeline.services import wb_consistency
        odd, same, other = self.abs
        wb_levels.set_level(odd, "N", actor="k")
        wb_levels.set_level(same, "O", actor="k")
        wb_levels.set_level(other, "S", actor="k")
        self.use_reads({**self.read(odd, "N"), **self.read(same, "O"),
                        **self.read(other, "S")})
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = Path(d.name) / "points.json"
        path.write_text(json.dumps({"points": [{
            "gene": "CTSB", "made_at": PAST,
            "blots": [{"id": odd.pk, "catalogue": odd.catalogue_number,
                       "result": "N"},
                      {"id": same.pk, "catalogue": same.catalogue_number,
                       "result": "O"},
                      {"id": 987654, "catalogue": "gone", "result": "O"}],
            "alike": "Both lose the 40 kDa band partly.",
            "difference": "none seen", "odd_one_out": odd.pk,
            "would_expect": "O", "confidence": "high"}]}))
        old = wb_consistency.PATH
        wb_consistency.PATH = path
        wb_consistency._cache.update(mtime=None, doc=None)

        def back():
            wb_consistency.PATH = old
            wb_consistency._cache.update(mtime=None, doc=None)
        self.addCleanup(back)

        url = reverse("pipeline:wb_check_gene")
        page = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        point = page["consistency"][0]
        self.assertEqual(
            ([b["catalogue"] for b in point["blots"]], point["gone"],
             point["looked_at"], point["would_expect"]["code"]),
            ([odd.catalogue_number, same.catalogue_number], 1, False, "O"))
        # Drawn, though the readers agree with what is published on both.
        self.assertEqual({c["id"] for c in page["cards"] if c["in_point"]},
                         {odd.pk, same.pk})
        self.assertEqual(page["accept"]["count"], 0)
        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()
        self.assertEqual((genes["total_consistency"],
                          genes["genes"][0]["consistency"]), (1, 1))
        # Keeping the result is an answer: the point is looked at.
        ok = self._post("wb_check_set", {"antibody_id": odd.pk, "level": "N",
                                         "only": "differ"})
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertTrue(ok.json()["consistency"][0]["looked_at"])
        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()
        self.assertEqual(genes["total_consistency"], 0)

    def test_a_gene_opens_with_its_clearest_blots(self):
        """Owner, 5 Dec 2026: the review screen shows the best blot or two.
        Only a blot that stands as Supportive with both readers agreeing is
        an example; a gene with none says so and shows nothing weaker."""
        clean, flagged, middle = self.abs
        wb_levels.set_level(clean, "S", actor="k")
        wb_levels.set_level(flagged, "S", actor="k")
        wb_levels.set_level(middle, "O", actor="k")
        self.use_reads({
            **self.read(clean, "S", seen="Nothing clear stays."),
            **self.read(flagged, "S", unsure=1),
            **self.read(middle, "S")})
        url = reverse("pipeline:wb_check_gene")
        page = self.client.get(url, {"gene": "CTSB"}).json()
        self.assertEqual([r["id"] for r in page["reference"]],
                         [clean.pk, flagged.pk])
        self.assertEqual(page["reference"][0]["stands"]["code"], "S")
        wb_levels.set_level(clean, "O", actor="k")
        wb_levels.set_level(flagged, "N", actor="k")
        page = self.client.get(url, {"gene": "CTSB"}).json()
        self.assertEqual(page["reference"], [])

    def test_a_card_says_why_it_is_here_to_check(self):
        """Owner, 5 Dec 2026: the person reviewing should know exactly why a
        blot has come for review."""
        up, jump, same = self.abs
        wb_levels.set_level(up, "O", actor="k")
        wb_levels.set_level(jump, "N", actor="script:october")
        wb_levels.set_level(same, "S", actor="k")
        self.use_reads({
            **self.read(up, "S", reasons=["A reader was unsure of the result."]),
            **self.read(jump, "S"), **self.read(same, "S")})
        page = self.client.get(reverse("pipeline:wb_check_gene"),
                               {"gene": "CTSB"}).json()
        why = {c["id"]: c["why"] for c in page["cards"]}
        self.assertEqual(why[up.pk], [
            "The readers' result is one step better than the published one.",
            "A reader was unsure of the result."])
        self.assertIn("two steps better", why[jump.pk][0])
        self.assertIn("yours to decide by eye", why[jump.pk][0])
        self.assertIn("set by a script", why[jump.pk][1])
        self.assertEqual(why[same.pk], [])
        self.assertContains(self.client.get(reverse("pipeline:wb_check")),
                            "Why this is here to check")

    def test_a_read_of_another_blot_is_not_drawn_under_this_one(self):
        ab = self.abs[0]
        self.use_reads({str(ab.pk): {"gene": "CTSB", "catalogue": "SOMETHING-ELSE",
                                     "level": "S", "levels": ["S", "S"],
                                     "read_at": PAST}})
        self.assertIsNone(wb_levels.gene_state(self.target)[0]["read"])

    def test_the_page_and_its_picker_answer(self):
        self.use_reads(self.read(self.abs[0], "S"))
        self.assertEqual(self.client.get(reverse("pipeline:wb_check")).status_code, 200)
        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()
        self.assertEqual([g["gene"] for g in genes["genes"]], ["CTSB"])
        self.assertEqual(genes["total_read"], 1)

    def test_the_gene_says_where_its_protein_runs_and_how_a_blot_was_read(self):
        """Owner, 5 Dec 2026: a gene is read whole. The sizes the readers
        agreed on are drawn once for the gene, and a blot read before that
        says it was read on its own."""
        ab = self.abs[0]
        self.use_reads(self.read(ab, "S"))
        doc = json.loads(wb_levels.READS_PATH.read_text())
        doc["genes"] = {"CTSB": {"target_kda": [28, 42]}}
        doc["reads"].update(self.read(self.abs[1], "N", context="gene"))
        wb_levels.READS_PATH.write_text(json.dumps(doc))
        wb_levels._cache.update(mtime=None, doc=None)
        page = self.client.get(reverse("pipeline:wb_check_gene"),
                               {"gene": "CTSB"}).json()
        self.assertEqual(page["sizes"], [28, 42])
        how = {c["id"]: c["read"]["context"] for c in page["cards"] if c["read"]}
        self.assertEqual(how, {ab.pk: "alone", self.abs[1].pk: "gene"})


class ReadersNotesInTheDatabaseTests(_Reads, TestCase):
    """The readers' readings are copied into two tables of their own (owner,
    5 Dec 2026): each reader's description and each answer in a field, level
    with the files, and nothing else is written."""
    databases = {"pipeline_db", "academy_db"}

    OBS = [{"control": "KO", "lost": "lost", "lost_kda": 38,
            "at_target": "yes", "distinct": True, "neighbour": "none",
            "thin_beside": "thin", "remaining": "none_or_faint",
            "strongest_staying": "none", "r": "O", "conf": "low",
            "why": "38 kDa lost; thin 35 line stays"},
           {"control": "KO", "lost": "lost", "lost_kda": 37,
            "at_target": "yes", "distinct": True, "neighbour": "none",
            "thin_beside": "trace", "remaining": "none_or_faint",
            "strongest_staying": "none", "r": "S", "conf": "high",
            "why": "37 kDa lost; KO lane clean"}]

    def setUp(self):
        self.target = Target.objects.using(DB).create(gene_name="CTSB")
        self.ab = Antibody.objects.using(DB).create(
            target=self.target, catalogue_number="ZRB1635", wb_recommended=True)
        self.client = _member_client(self, Site.objects.using(DB).create(
            name="Leicester", short_code="LEI"))
        self.url = reverse("pipeline:wb_check_store")

    def _files(self, level="O", obs=None):
        self.use_reads(self.read(
            self.ab, level, levels=["O", "S"], brief=8, control="KO",
            reasons=["A reader saw a thin band."],
            seen_by_each=["A thin band stays.", "Nothing clear stays."],
            why=["38 kDa lost; thin 35 line stays",
                 "37 kDa lost; KO lane clean"]))
        (wb_levels.READS_PATH.parent / wb_blind_store.OBS_NAME).write_text(
            json.dumps({"observations": {
                str(self.ab.pk): obs or self.OBS}}))

    def _superuser(self):
        from django.contrib.auth.models import User
        User.objects.using("academy_db").filter(username="carl").update(
            is_superuser=True)

    def test_the_copy_holds_each_readers_words_and_answers_in_fields(self):
        self._files()
        history = JudgementChange.objects.using(DB).count()
        found = wb_blind_store.plan()
        self.assertEqual((found["on_file"], found["stored"],
                          found["new"], found["current"]),
                         (1, 0, [self.ab.pk], False))
        done = wb_blind_store.apply(stamp=found["stamp"])
        self.assertEqual((done["written"], done["readings"]), (1, 2))
        read = WbBlindRead.objects.using(DB).get(antibody_id=self.ab.pk)
        self.assertEqual((read.gene, read.catalogue_number, read.level,
                          read.brief), ("CTSB", "ZRB1635", "O", 8))
        self.assertEqual(read.reasons, ["A reader saw a thin band."])
        first, second = read.readings.order_by("reader")
        self.assertEqual(
            (first.reader, first.level, first.description, first.thin_beside,
             first.lost_kda, first.lost_band_distinct, first.confidence,
             first.own_result),
            (1, "O", "38 kDa lost; thin 35 line stays", "thin", 38.0, True,
             "low", "O"))
        self.assertEqual((second.level, second.thin_beside,
                          second.seen), ("S", "trace", "Nothing clear stays."))
        # An answer the brief did not ask is empty, never a "no".
        self.assertIsNone(first.shift_shared)
        self.assertEqual(first.observations["why"], self.OBS[0]["why"])
        # The antibody is as it was: this writes the copy and nothing else.
        self.assertTrue(Antibody.objects.using(DB).get(
            pk=self.ab.pk).wb_recommended)
        self.assertFalse(WbHeldDecision.objects.using(DB).exists())
        self.assertEqual(JudgementChange.objects.using(DB).count(), history)
        self.assertTrue(wb_blind_store.plan()["current"])

    def test_a_blot_read_again_is_rewritten_and_one_gone_is_removed(self):
        self._files()
        wb_blind_store.apply()
        again = [dict(self.OBS[0], thin_beside="none"), self.OBS[1]]
        self._files(obs=again)
        found = wb_blind_store.plan()
        self.assertEqual((found["new"], found["changed"]),
                         ([], [self.ab.pk]))
        wb_blind_store.apply(stamp=found["stamp"])
        self.assertEqual(WbBlindReading.objects.using(DB).count(), 2)
        self.assertEqual(WbBlindReading.objects.using(DB).get(
            reader=1).thin_beside, "none")
        self.use_reads({})
        found = wb_blind_store.plan()
        self.assertEqual(found["gone"], [self.ab.pk])
        self.assertEqual(wb_blind_store.apply()["removed"], 1)
        self.assertFalse(WbBlindRead.objects.using(DB).exists())
        self.assertFalse(WbBlindReading.objects.using(DB).exists())

    def test_the_press_is_a_superusers_and_refuses_a_count_that_moved(self):
        self._files()
        post = lambda body: self.client.post(
            self.url, json.dumps(body), content_type="application/json")
        stamp = wb_blind_store.plan()["stamp"]
        self.assertEqual(post({"stamp": stamp}).status_code, 403)
        self.assertFalse(WbBlindRead.objects.using(DB).exists())
        self._superuser()
        stale = post({"stamp": "not-the-one-the-page-drew"})
        self.assertEqual(stale.status_code, 409)
        self.assertFalse(WbBlindRead.objects.using(DB).exists())
        done = post({"stamp": stamp})
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.json()["written"], 1)
        self.assertTrue(done.json()["stored_now"]["current"])
        # The page is told how the copy stands, with the gene list.
        stored = self.client.get(
            reverse("pipeline:wb_check_genes")).json()["stored"]
        self.assertEqual((stored["stored"], stored["on_file"],
                          stored["may_store"]), (1, 1, True))


class ReadersNotesFitTheirColumnsTests(TestCase):
    """SQLite does not enforce a column's length and PostgreSQL does, so a
    reader's answer longer than its column would pass every test here and
    fail the press on the live site. Every value on file is measured."""
    databases = {"pipeline_db", "academy_db"}

    @skipIf(withheld(wb_levels.READS_PATH), REASON)
    def test_every_value_on_file_fits_the_column_it_is_stored_in(self):
        found = wb_blind_store.plan()
        self.assertGreater(found["on_file"], 1000)
        done = wb_blind_store.apply(stamp=found["stamp"])
        self.assertEqual(done["stored"], found["on_file"])
        self.assertEqual(done["readings"], found["readings_on_file"])
        too_long = []
        for model in (WbBlindRead, WbBlindReading):
            limits = {f.name: f.max_length for f in model._meta.fields
                      if getattr(f, "max_length", None)}
            for row in model.objects.using(DB).values(*limits):
                too_long += [(model.__name__, name, value)
                             for name, value in row.items()
                             if len(value or "") > limits[name]]
        self.assertEqual(too_long, [])
        # Every reader has a description, and the copy is level.
        self.assertFalse(WbBlindReading.objects.using(DB).filter(
            description="").exists())
        self.assertTrue(wb_blind_store.plan()["current"])


class ReadingsFileTests(TestCase):
    databases = {"pipeline_db"}

    def test_the_scripts_and_the_page_know_the_same_three_results(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import rule
        finally:
            sys.path.pop(0)
        self.assertEqual(tuple(rule.LEVELS), wb_levels.ORDER)
        obs = {"control": "KO", "lost": "lost", "distinct": True,
               "neighbour": "none", "remaining": "none_or_faint",
               "strongest_staying": "none"}
        self.assertEqual(rule.level(obs), "S")
        self.assertEqual(rule.level(dict(obs, strongest_staying="similar")), "O")
        # A stronger band that stays is the same result as a weaker one
        # (owner, 5 Dec 2026): the line between them split identical blots.
        self.assertEqual(rule.level(dict(obs, strongest_staying="stronger")), "O")
        self.assertEqual(rule.level(dict(obs, neighbour="clearly_stronger")), "O")
        # A band that is gone but cannot be picked out among the others.
        self.assertEqual(rule.level(dict(obs, distinct=False)), "N")
        self.assertEqual(set(rule.EARLIER_CODES.values()), {"O"})
        self.assertEqual(rule.level(dict(obs, lost="none")), "N")
        # A knockdown's residual is expected; a knockout's is other signal.
        self.assertEqual(rule.level(dict(obs, lost="obvious_partial")), "O")
        self.assertEqual(rule.level(dict(obs, lost="obvious_partial",
                                         control="KD")), "S")

    def test_an_uncertain_or_unreadable_reduction_is_not_supportive(self):
        """Owner, 5 Dec 2026, after checking CTSB: three blots read as Limited
        support on a "perhaps", or on a band weaker but still there among
        stronger ones. Limited support prints as "detects the target"."""
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import rule
        finally:
            sys.path.pop(0)
        obs = {"control": "KO", "distinct": True, "neighbour": "none",
               "remaining": "clear", "strongest_staying": "weaker"}
        self.assertEqual(rule.level(dict(obs, lost="ambiguous_partial")), "N")
        partial = dict(obs, lost="obvious_partial")
        self.assertEqual(rule.level(partial), "O")
        self.assertEqual(rule.level(dict(partial, strongest_staying="stronger")), "N")
        self.assertEqual(rule.level(dict(partial, distinct=False)), "N")
        self.assertEqual(rule.level(dict(partial, interpretable=False)), "N")
        # A knockdown is given more room, and a band that is gone still
        # counts however crowded the blot.
        self.assertEqual(rule.level(dict(partial, control="KD",
                                         strongest_staying="stronger")), "O")
        self.assertEqual(rule.level(dict(obs, lost="lost",
                                         strongest_staying="stronger")), "O")

    def test_faint_signal_left_in_the_knockout_is_not_another_band(self):
        """Owner, 5 Dec 2026, after checking ARID1A: a dark band gone and thin
        grey traces left was read as "other bands present", because any band
        beside the lost one counted. How much faint signal a blot shows
        depends on its exposure."""
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import rule
        finally:
            sys.path.pop(0)
        beside = {"control": "KO", "lost": "lost", "distinct": True,
                  "neighbour": "weaker_or_equal",
                  "remaining": "none_or_faint", "strongest_staying": "weaker"}
        self.assertEqual(rule.level(beside), "S")
        self.assertIn("not counted as another band", rule.seen(beside))
        self.assertNotIn("directly beside it stays", rule.seen(beside))
        # A clear band that stays, or one as strong as the lost band, still is.
        self.assertEqual(rule.level(dict(beside, remaining="clear")), "O")
        self.assertEqual(rule.level(dict(beside, strongest_staying="similar")),
                         "O")
        self.assertEqual(rule.level(dict(beside, neighbour="clearly_stronger")),
                         "O")

    def test_a_band_lost_where_no_other_antibody_loses_one_is_not_the_target(self):
        """Owner, 5 Dec 2026, after the 227 differences: 25 reads reached a
        result on a band the reader had marked as not at the gene's size.
        And a band replaced by a smaller one is a shortened protein only
        where other antibodies show the same; a weak lost band is the middle
        result at best."""
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import rule
        finally:
            sys.path.pop(0)
        clean = {"control": "KO", "lost": "lost", "distinct": True,
                 "neighbour": "none", "remaining": "none_or_faint",
                 "strongest_staying": "none", "at_target": "yes",
                 "lost_strength": "strong"}
        self.assertEqual(rule.level(clean), "S")
        off = dict(clean, at_target="no")
        self.assertEqual(rule.level(off), "N")
        self.assertIn("not counted as the target", rule.seen(off))
        # A gene with no recorded size is read on what the blot shows.
        self.assertEqual(rule.level(dict(clean, at_target="unknown")), "S")
        shifted = dict(clean, lost="shifted")
        self.assertEqual(rule.level(dict(shifted, shift_shared=True)), "S")
        self.assertEqual(rule.level(dict(shifted, shift_shared=False)), "O")
        # An answer nobody gave is not a yes.
        self.assertEqual(rule.level(shifted), "O")
        self.assertEqual(rule.level(dict(clean, lost_strength="weak")), "O")
        # None of the three lifts a blot that was Not supportive already.
        self.assertEqual(rule.level(dict(clean, lost="none",
                                         lost_strength="weak")), "N")
        # Thin is not faint (owner, 5 Dec 2026): a thin band directly beside
        # the lost one is the middle result; a pale trace there is said and
        # changes nothing; neither lifts a blot that was Not supportive.
        thin = dict(clean, thin_beside="thin")
        self.assertEqual(rule.level(thin), "O")
        self.assertIn("A thin band stays directly beside it", rule.seen(thin))
        self.assertEqual(rule.reason_codes([clean, thin], None),
                         ["thin_beside"])
        trace = dict(clean, thin_beside="trace")
        self.assertEqual(rule.level(trace), "S")
        self.assertIn("not counted as a band", rule.seen(trace))
        self.assertEqual(rule.reason_codes([trace], None), ["trace_beside"])
        self.assertEqual(rule.level(dict(thin, lost="none")), "N")
        # A sharp line that stays anywhere in the knockout lane is another
        # band (owner, 5 Dec 2026, after HTT MA5-16703); haze is not.
        far = dict(clean, thin_elsewhere="thin", thin_elsewhere_kda=60)
        self.assertEqual(rule.level(far), "O")
        self.assertIn("A thin band stays elsewhere in the lane, at about "
                      "60 kDa.", rule.seen(far))
        self.assertEqual(rule.reason_codes([clean, far], None),
                         ["thin_elsewhere"])
        self.assertEqual(rule.level(dict(clean, thin_elsewhere="trace")), "S")
        self.assertEqual(rule.level(dict(far, lost="none")), "N")
        # A blot read before that was asked: a note naming a band that stays
        # is taken at its word, quoted, and said to be why.
        noted = dict(clean, band_in_note='reader 1: "only faint 33 band stays"')
        self.assertEqual(rule.level(noted), "O")
        self.assertIn('only faint 33 band stays', rule.seen(noted))
        self.assertEqual(rule.reason_codes([noted, noted], None),
                         ["band_in_note"])
        self.assertEqual(rule.level(dict(noted, lost="none")), "N")
        # Brief 7's answer held thin and faint together and is not read.
        self.assertEqual(rule.level(dict(clean, faint_beside=True)), "S")

    def test_brief_10_reads_what_stays_by_one_exposure_test(self):
        """The owner's decisions on 197 blots (5 Dec 2026): what stays counts
        only if it would still show with the lost band just clearly visible;
        a clearly stronger band beside the lost one, and a reduction in a
        noisy region, are Not supportive; one sure reader settles a blot.
        None of it moves a blot read before the question was asked."""
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import collect
            import rule
        finally:
            sys.path.pop(0)
        old = {"control": "KO", "lost": "lost", "distinct": True,
               "neighbour": "none", "remaining": "none_or_faint",
               "strongest_staying": "none", "at_target": "yes",
               "lost_strength": "strong", "thin_elsewhere": "thin",
               "thin_elsewhere_kda": 60}
        self.assertEqual(rule.level(old), "O")
        # The same blot under brief 10, the line much dimmer than the band:
        # Supportive, and the line is still named for a person.
        dim = dict(old, staying_shows=False)
        self.assertEqual(rule.level(dim), "S")
        self.assertEqual(rule.reason_codes([dim], "S"), ["dim_line"])
        self.assertIn("would not show, so it is not counted", rule.seen(dim))
        self.assertNotIn("A thin band stays elsewhere", rule.seen(dim))
        shows = dict(old, staying_shows=True)
        self.assertEqual(rule.level(shows), "O")
        self.assertEqual(rule.reason_codes([shows], "O"), ["thin_elsewhere"])
        # A stronger band right beside the lost one: Not supportive under
        # brief 10, the middle result on a blot read before it.
        beside = dict(old, neighbour="clearly_stronger")
        self.assertEqual(rule.level(beside), "O")
        self.assertEqual(rule.level(dict(beside, staying_shows=True)), "N")
        # A stronger band elsewhere stays the middle result, for a person.
        away = dict(old, thin_elsewhere="none", strongest_staying="stronger",
                    staying_shows=True)
        self.assertEqual(rule.level(away), "O")
        self.assertEqual(rule.reason_codes([away], "O"), ["stronger_elsewhere"])
        # A reduction in a knockout: a clean region keeps the middle result,
        # a noisy one does not.
        partial = dict(old, lost="obvious_partial", thin_elsewhere="none",
                       interpretable=True, staying_shows=False)
        self.assertEqual(rule.level(dict(partial, region_clean=True)), "O")
        noisy = dict(partial, region_clean=False)
        self.assertEqual(rule.level(noisy), "N")
        self.assertEqual(rule.reason_codes([noisy], "N"),
                         ["partial", "noisy_region"])
        # One reader who is sure settles a blot; an unsure one waits for a
        # second, and two who differ wait for a third, as before.
        self.assertEqual(collect.settle([(1, dim)]), ("S", ["S"]))
        self.assertEqual(collect.settle([(1, dict(dim, conf="low"))]),
                         (None, ["S"]))
        self.assertEqual(collect.settle([(1, dict(dim, conf="low")), (2, dim)]),
                         ("S", ["S", "S"]))
        self.assertEqual(collect.settle([(1, dim), (2, shows)]),
                         (None, ["S", "O"]))
        self.assertEqual(collect.settle([(1, dim), (2, shows), (3, shows)])[0],
                         "O")

    def test_a_read_says_why_a_person_is_asked_to_look(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import rule
        finally:
            sys.path.pop(0)
        clean = {"control": "KO", "lost": "lost", "distinct": True,
                 "neighbour": "none", "remaining": "none_or_faint",
                 "strongest_staying": "none", "at_target": "yes"}
        self.assertEqual(rule.reason_codes([clean, clean], "S"), [])
        # Raised when ANY reader saw it, in the order the page prints them.
        self.assertEqual(
            rule.reason_codes([dict(clean, at_target="no"),
                               dict(clean, control="KD", conf="low",
                                    lost_strength="weak")], None),
            ["unsure", "off_size", "weak", "knockdown"])
        self.assertEqual(
            rule.reason_codes([dict(clean, lost="shifted", shift_shared=True),
                               dict(clean, lost="obvious_partial")], "S"),
            ["shift_shared", "partial"])
        self.assertEqual(len(rule.reasons([dict(clean, lost="shifted")], "O")), 1)
        # Every code has a sentence, and no sentence is given twice.
        self.assertEqual(len({s for _, s in rule.REASONS}), len(rule.REASONS))

    @skipIf(withheld(wb_levels.READS_PATH), REASON)
    def test_every_shipped_consistency_point_names_blots_that_were_read(self):
        """A point the page cannot place is a point nobody is shown."""
        from pipeline.services import wb_consistency
        shipped = json.loads(wb_levels.READS_PATH.read_text())["reads"]
        for point in json.loads(wb_consistency.PATH.read_text())["points"]:
            ids = [b["id"] for b in point["blots"]]
            self.assertIn(point["odd_one_out"], ids, point["gene"])
            self.assertIn(point["would_expect"], wb_levels.LEVELS)
            self.assertIsNotNone(wb_consistency._when(point["made_at"]))
            for blot in point["blots"]:
                read = shipped[str(blot["id"])]
                self.assertEqual((read["gene"], read["catalogue"]),
                                 (point["gene"], blot["catalogue"]))
                self.assertIn(blot["result"], wb_levels.LEVELS)

    def test_every_read_in_the_shipped_file_is_one_the_page_can_draw(self):
        from OGA_website.public_snapshot import REASON, withheld
        if withheld(wb_levels.READS_PATH):
            self.skipTest(REASON)
        doc = json.loads(wb_levels.READS_PATH.read_text())
        for ab_id, read in doc["reads"].items():
            self.assertTrue(ab_id.isdigit(), ab_id)
            self.assertIn(read["level"], set(wb_levels.ORDER) | {None}, ab_id)
            self.assertTrue(read["gene"] and read["catalogue"], ab_id)
            datetime.datetime.fromisoformat(read["read_at"])
