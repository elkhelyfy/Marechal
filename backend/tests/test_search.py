from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.exceptions import ValidationFailed
from app.schemas.search import SearchRequest
from app.services.search import _group, _Hit, _snippets, _window


def _hit(
    document_id=None,
    *,
    page=None,
    score=0.5,
    snippet="snippet",
):
    return _Hit(
        document_id=document_id or uuid4(),
        page_number=page,
        score=score,
        snippet=snippet,
    )


class TestGroup:
    def test_hits_fold_into_one_group_per_document(self):
        doc = uuid4()
        groups = _group(
            [_hit(doc, page=1), _hit(doc, page=2), _hit(doc, page=2)],
            keep=10,
        )
        assert len(groups) == 1
        group = groups[0]
        assert group.document_id == doc
        assert group.matched_chunks == 3
        assert group.pages == [1, 2]

    def test_null_pages_are_excluded_silently(self):
        doc = uuid4()
        groups = _group([_hit(doc, page=None), _hit(doc, page=7)], keep=10)
        assert groups[0].pages == [7]
        assert groups[0].matched_chunks == 2

    def test_groups_sort_by_best_score_desc(self):
        weak = uuid4()
        strong = uuid4()
        groups = _group(
            [
                _hit(weak, score=0.1),
                _hit(strong, score=0.9),
                _hit(weak, score=0.4),
            ],
            keep=10,
        )
        assert [g.document_id for g in groups] == [strong, weak]
        assert groups[1].score == 0.4

    def test_keep_truncates_documents_not_chunks(self):
        docs = [uuid4() for _ in range(5)]
        hits = [_hit(doc, score=0.1 * i) for i, doc in enumerate(docs)]
        groups = _group(hits, keep=2)
        assert len(groups) == 2
        assert [round(g.score, 4) for g in groups] == [0.4, 0.3]

    def test_empty_input_gives_no_groups(self):
        assert _group([], keep=3) == []

    def test_ties_keep_arrival_order(self):
        first = uuid4()
        second = uuid4()
        groups = _group([_hit(first, score=0.5), _hit(second, score=0.5)], keep=10)
        assert [g.document_id for g in groups] == [first, second]


class TestSnippets:
    def test_at_most_three_snippets(self):
        hits = [_hit(page=i + 1, snippet=f"s{i}") for i in range(6)]
        assert _snippets(hits) == ["s0", "s1", "s2"]

    def test_distinct_pages_are_preferred_over_better_scores_on_one_page(self):
        hits = [
            _hit(page=1, snippet="a"),
            _hit(page=1, snippet="b"),
            _hit(page=1, snippet="c"),
            _hit(page=2, snippet="d"),
        ]
        snippets = _snippets(hits)
        assert snippets[0] == "a"
        assert "d" in snippets

    def test_null_page_hits_are_not_dropped_only_deferred(self):
        hits = [
            _hit(page=None, snippet="a"),
            _hit(page=None, snippet="b"),
            _hit(page=None, snippet="c"),
        ]
        assert _snippets(hits) == ["a", "b", "c"]


class TestWindow:
    def test_short_text_passes_through_intact(self):
        text = "the <em>needle</em> in a small haystack"
        assert _window(text) == "the <em>needle</em> in a small haystack"

    def test_long_text_is_capped_at_320_chars(self):
        text = ("word " * 200) + "<em>needle</em> " + ("word " * 200)
        snippet = _window(text)
        assert len(snippet) <= 320
        assert "<em>needle</em>" in snippet

    def test_window_centers_on_the_first_match(self):
        before = "filler " * 100
        text = f"{before}<em>needle</em> " + ("tail " * 100)
        snippet = _window(text)
        assert "<em>needle</em>" in snippet
        assert snippet.index("<em>") > 0
        assert len(snippet) <= 320

    def test_edges_never_cut_a_word_in_half(self):
        text = ("alpha " * 50) + "<em>needle</em> " + ("omega " * 50)
        snippet = _window(text)
        body = snippet.replace("<em>", "").replace("</em>", "")
        assert body.split()[0] == "alpha" or snippet.startswith("alpha")
        assert body.split()[-1] == "omega"

    def test_no_highlight_falls_back_to_head_truncation(self):
        text = "plain " * 200
        snippet = _window(text)
        assert snippet == text[:320]
        assert len(snippet) <= 320

    def test_newlines_are_flattened(self):
        text = "para one\n\npara two with <em>match</em>\n\npara three"
        snippet = _window(text)
        assert "\n" not in snippet

    def test_only_the_first_match_drives_the_window(self):
        text = ("<em>first</em> " * 60) + "middle " * 30 + ("<em>second</em>")
        snippet = _window(text)
        assert snippet.startswith("<em>first</em>")


class TestSearchRequest:
    def test_query_is_stripped(self):
        request = SearchRequest(query="  needle  ")
        assert request.query == "needle"

    def test_blank_query_raises_invalid_query_envelope_code(self):
        with pytest.raises(ValidationFailed) as excinfo:
            SearchRequest(query="   ")
        assert excinfo.value.code == "invalid_query"

    def test_missing_query_is_a_validation_error(self):
        with pytest.raises(ValidationError):
            SearchRequest()

    def test_overlong_query_is_rejected(self):
        with pytest.raises(ValidationError):
            SearchRequest(query="x" * 1001)

    def test_top_k_bounds_are_enforced(self):
        with pytest.raises(ValidationError):
            SearchRequest(query="q", top_k=0)
        with pytest.raises(ValidationError):
            SearchRequest(query="q", top_k=51)
        assert SearchRequest(query="q", top_k=50).top_k == 50
        assert SearchRequest(query="q").top_k is None

    def test_mode_is_a_closed_set(self):
        with pytest.raises(ValidationError):
            SearchRequest(query="q", mode="fuzzy")
        for mode in ("lexical", "semantic", "hybrid"):
            assert SearchRequest(query="q", mode=mode).mode == mode

    def test_chunk_type_is_a_closed_set(self):
        with pytest.raises(ValidationError):
            SearchRequest(query="q", chunk_type="heading")
        assert SearchRequest(query="q", chunk_type="image_caption").chunk_type == "image_caption"

    def test_defaults_match_the_wire_contract(self):
        request = SearchRequest(query="q")
        assert request.mode == "hybrid"
        assert request.top_k is None
        assert request.document_id is None
        assert request.chunk_type is None
        assert request.mime_type is None


class TestGroupKeepContract:
    def test_keep_of_one_returns_only_the_best_document(self):
        winner = uuid4()
        groups = _group(
            [_hit(uuid4(), score=0.2), _hit(winner, score=0.8)],
            keep=1,
        )
        assert [g.document_id for g in groups] == [winner]
