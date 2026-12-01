from app.core.config import settings
from app.retrieval.rerank import _order_from_results
from app.retrieval.search import _candidate_pool


class TestOrderFromResults:
    def test_the_providers_order_is_taken_as_given(self):
        results = [{"index": 3}, {"index": 0}, {"index": 8}]
        assert _order_from_results(results, count=10, keep=3) == [3, 0, 8]

    def test_keep_truncates(self):
        results = [{"index": 2}, {"index": 5}, {"index": 1}]
        assert _order_from_results(results, count=10, keep=2) == [2, 5]

    def test_out_of_range_indices_are_dropped_not_clamped(self):
        results = [{"index": 11}, {"index": 2}, {"index": -1}]
        assert _order_from_results(results, count=10, keep=5) == [2]

    def test_duplicates_are_ignored_after_the_first(self):
        results = [{"index": 4}, {"index": 4}, {"index": 1}]
        assert _order_from_results(results, count=10, keep=5) == [4, 1]

    def test_a_non_integer_index_is_skipped(self):
        results = [{"index": "2"}, {"index": 2.0}, {"index": None}, {"index": 3}]
        assert _order_from_results(results, count=10, keep=5) == [3]

    def test_a_bool_is_not_an_index(self):
        assert _order_from_results([{"index": True}], count=10, keep=5) == []

    def test_a_malformed_entry_is_skipped(self):
        assert _order_from_results(["nope", 7, {"index": 0}], count=10, keep=5) == [0]

    def test_empty_results_give_an_empty_order(self):
        assert _order_from_results([], count=10, keep=5) == []

    def test_every_returned_index_addresses_a_real_passage(self):
        results = [{"index": i} for i in range(-3, 15)]
        order = _order_from_results(results, count=6, keep=6)
        passages = list(range(6))
        assert [passages[i] for i in order] == [0, 1, 2, 3, 4, 5]


class TestCandidatePool:
    def test_reranking_off_leaves_headroom_for_deleted_documents(self, monkeypatch):
        monkeypatch.setattr(settings, "rerank_enabled", False)
        assert _candidate_pool(5) > 5

    def test_reranking_on_uses_the_configured_candidate_count(self, monkeypatch):
        monkeypatch.setattr(settings, "rerank_enabled", True)
        monkeypatch.setattr(settings, "rerank_candidates", 20)
        assert _candidate_pool(5) == 20

    def test_the_pool_is_never_smaller_than_what_is_kept(self, monkeypatch):
        monkeypatch.setattr(settings, "rerank_enabled", True)
        monkeypatch.setattr(settings, "rerank_candidates", 20)
        assert _candidate_pool(50) == 50
