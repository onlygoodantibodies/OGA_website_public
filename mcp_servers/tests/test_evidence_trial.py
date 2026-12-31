"""The trial script: what would make its numbers silently wrong."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[2] / "bin" / "evidence_trial"
sys.path.insert(0, str(FOLDER))

import pmc  # noqa: E402
import run  # noqa: E402


@pytest.mark.parametrize("answer, number", [
    ("Yes.\n\nConfidence: 85", 85), ("**Confidence: 7**", 7),
    ("Confidence: 40%", 40), ("Confidence: 60/100", 60),
    ("My confidence is 90 before.\nConfidence: 55", 55),
    ("Confidence: 0", 0), ("Probably.", None), ("Confidence: 850", None)])
def test_the_last_stated_confidence_is_read_and_none_is_never_guessed(answer, number):
    assert run.confidence_in(answer) == number


@pytest.mark.parametrize("answer, word", [
    ("Verdict: yes\nConfidence: 85", "yes"), ("**Verdict:** No", "no"),
    ("Verdict: Unclear.", "unclear"), ("Verdict: yes\nVerdict: no", "no"),
    ("Yes, it does. Confidence: 85", None), ("Verdict: probably", None),
    ("Verdict: not established", None)])
def test_only_the_three_words_count_as_a_verdict(answer, word):
    assert run.verdict_in(answer) == word


def test_repeats_are_averaged_before_the_arms_are_compared():
    """Q1 has three scored runs and Q2 one. Pooled, Q1 would count three times."""
    cell = lambda *pairs: [{"confidence": n, "verdict": v} for n, v in pairs]
    cells = {("a", "Q1", "without"): cell((80, "yes"), (80, "yes"), (80, "yes")),
             ("a", "Q1", "with"): cell((50, "unclear"), (50, "unclear"), (50, "yes")),
             ("a", "Q2", "without"): cell((40, "no")),
             ("a", "Q2", "with"): cell((50, "no"))}
    got = run.compare([{"id": "Q1"}, {"id": "Q2"}], cells)["a"]
    assert [q["confidence_difference"] for q in got["questions"]] == [-30, 10]
    assert got["mean_confidence_difference"] == -10          # pooled it would be -20
    assert (got["questions_lower_with_oga"], got["questions_higher_with_oga"]) == (1, 1)
    assert got["mean_verdict_difference"] == pytest.approx(
        {"yes": -1 / 3, "no": 0, "unclear": 1 / 3}, abs=0.001)


def test_a_question_with_one_arm_missing_is_not_compared():
    cells = {("a", "Q1", "with"): [{"confidence": 50, "verdict": None}]}
    got = run.compare([{"id": "Q1"}], cells)["a"]
    assert got["questions_compared"] == 0 and got["mean_confidence_difference"] is None


def test_the_arms_differ_only_by_oga(monkeypatch):
    monkeypatch.setattr(run, "_OGA", ["target_summary"])
    for condition, (_, web, _) in run.CONDITIONS.items():
        without, with_ = (run.expected_tools(condition, a) for a in run.ARMS)
        assert with_ - without == {"mcp__oga__target_summary"} and not without - with_
        assert ("WebSearch" in without) == web
        a, b = (run.mcp_config(condition, arm, "x.sqlite3")["mcpServers"]
                for arm in run.ARMS)
        assert set(b) - set(a) == {"oga"} and all(a[k] == b[k] for k in a)


def test_the_prompt_is_the_same_in_both_arms_and_names_neither_oga_nor_antibodies(tmp_path):
    question = {"id": "Q1", "question": "Does X rise?"}
    run.save(tmp_path / "papers" / "Q1.txt", "PAPER")
    for condition in run.CONDITIONS:
        assert not run.FORBIDDEN.search(run.prompt_for(question, condition, tmp_path))
    assert "PAPER" not in run.prompt_for(question, "c", tmp_path)


def test_figure_legends_kept_outside_the_article_are_read_too():
    body = "<p>" + "word " * 500 + "</p>"
    xml = (f"<x><article><front><article-meta><title-group><article-title>T"
           f"</article-title></title-group></article-meta></front><body><sec><title>"
           f"Methods</title>{body}</sec></body><floats-group><fig><label>Figure 1</label>"
           f"<caption><p>A legend</p></caption></fig></floats-group></article></x>")
    text = pmc.article(xml)[1]
    assert "## Methods" in text and "[Figure 1] A legend" in text


def test_an_article_with_no_full_text_is_refused():
    with pytest.raises(ValueError, match="no full text"):
        pmc.article("<x><article><front><article-meta/></front></article></x>")


def _events(*models, stop="end_turn", notice=None):
    out = [{"type": "assistant", "message": {"model": m}} for m in models]
    if notice:
        out.append({"type": "system", "subtype": notice, "api_refusal_category": "bio"})
    return out + [{"type": "result", "stop_reason": stop}]


def test_a_refused_or_switched_session_is_left_out_and_an_ordinary_one_is_not():
    why = lambda *a, **k: run.left_out_because(_events(*a, **k), "opus")
    assert why("opus", "opus") is None
    assert why("opus", "sonnet", notice="model_refusal_fallback") == {
        "reason": "switched model", "to": ["sonnet"], "category": "bio"}
    assert why("sonnet")["reason"] == "switched model"      # never the model asked for
    assert why("opus", stop="refusal")["reason"] == "refused"


PAPER = {"doi": "10.1/x", "pmid": "111", "pmcid": "PMC9", "title": "A paper about X"}


def _web(arm, *calls, answer="Yes."):
    return run.web_findings({"arm": arm, "answer": answer, "calls": [
        {"tool": t, "input": i, "reply": r, "error": e} for t, i, r, e in calls]}, PAPER)


def test_the_web_record_keeps_four_kinds_of_page_apart():
    got = _web("without",
               ("WebFetch", {"url": "https://a.org"}, "x" * 2000, False),
               ("WebFetch", {"url": "https://b.org"}, "HTTP 403 Forbidden", False),
               ("WebFetch", {"url": "https://c.org"},
                "This is a browser verification page, not an article.", False),
               ("WebFetch", {"url": "https://d.org"}, "REDIRECT DETECTED: 302", False),
               ("mcp__pubmed__get_full_text", {"paper": "PMC1"},
                "PubMed Central holds no full text for this paper", True))
    assert got["opened"] == ["https://a.org"]
    assert got["blocked"] == ["https://b.org", "https://c.org"]
    assert got["not_in_pubmed_central"] == ["PMC1"]


def test_a_correction_to_another_paper_is_not_one_to_this_paper():
    other = ("WebSearch", {"query": "q"}, "Corrigendum: something else entirely", False)
    this = ("WebSearch", {"query": "q"}, "Correction to: A paper about X", False)
    assert not _web("without", other)["correction_to_this_paper"]
    assert _web("without", this)["correction_to_this_paper"]


def test_what_oga_already_said_is_not_counted_as_found_unaided():
    page = ("WebFetch", {"url": "https://forbetterscience.com/x"}, "Sholto David", False)
    told = ("mcp__oga__check_papers", {}, "see forbetterscience.com", False)
    assert _web("without", page)["antibody_review"]
    assert not _web("with", told, page)["antibody_review"]
