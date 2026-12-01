from types import SimpleNamespace
from uuid import UUID

import pytest

from app.pipeline.chunk import chunk_blocks, chunk_text, count_tokens
from app.retrieval.fuse import reciprocal_rank_fusion


def _words(n: int) -> str:
    return " ".join(f"word{i}" for i in range(n))


class TestChunkText:
    def test_short_text_is_one_chunk(self):
        chunks = chunk_text("A single short sentence.", chunk_tokens=100, overlap_tokens=10)
        assert len(chunks) == 1
        assert chunks[0].text == "A single short sentence."
        assert chunks[0].chunk_index == 0

    def test_small_paragraphs_pack_into_one_chunk(self):
        text = "First para about revenue.\n\nSecond about staff.\n\nThird about offices."
        chunks = chunk_text(text, chunk_tokens=200, overlap_tokens=20)
        assert len(chunks) == 1
        assert all(word in chunks[0].text for word in ("revenue", "staff", "offices"))

    def test_every_chunk_respects_the_budget(self):
        chunks = chunk_text(
            "\n\n".join(_words(60) for _ in range(5)), chunk_tokens=100, overlap_tokens=20
        )
        assert len(chunks) > 1
        assert all(c.token_count <= 100 for c in chunks)

    def test_chunk_indices_are_contiguous_from_start_index(self):
        chunks = chunk_text(
            "\n\n".join(_words(60) for _ in range(4)),
            chunk_tokens=80,
            overlap_tokens=10,
            start_index=7,
        )
        assert [c.chunk_index for c in chunks] == list(range(7, 7 + len(chunks)))

    def test_overlap_repeats_text_across_the_seam(self):
        chunks = chunk_text(_words(200), chunk_tokens=100, overlap_tokens=25)
        assert len(chunks) > 1
        assert set(chunks[1].text.split()[:3]) & set(chunks[0].text.split())

    def test_zero_overlap_produces_no_repetition(self):
        chunks = chunk_text(_words(200), chunk_tokens=100, overlap_tokens=0)
        assert len(chunks) > 1
        assert not set(chunks[1].text.split()) & set(chunks[0].text.split())

    def test_oversized_paragraph_splits_on_sentences(self):
        text = " ".join(f"This is sentence number {i} with filler." for i in range(30))
        chunks = chunk_text(text, chunk_tokens=60, overlap_tokens=10)
        assert len(chunks) > 1
        assert all(c.token_count <= 60 for c in chunks)
        assert all(c.text.rstrip().endswith(".") for c in chunks)

    def test_unpunctuated_blob_terminates_and_stays_in_budget(self):
        chunks = chunk_text("x" * 4000, chunk_tokens=40, overlap_tokens=10)
        assert len(chunks) > 1
        assert all(c.token_count <= 40 for c in chunks)

    def test_page_number_is_carried_onto_every_chunk(self):
        chunks = chunk_text(_words(300), chunk_tokens=80, overlap_tokens=10, page_number=4)
        assert chunks
        assert all(c.page_number == 4 for c in chunks)

    @pytest.mark.parametrize("text", ["", "   ", "\n\n  \n"])
    def test_empty_input_produces_no_chunks(self, text: str):
        assert chunk_text(text, chunk_tokens=100, overlap_tokens=10) == []

    def test_overlap_at_or_above_budget_is_refused(self):
        with pytest.raises(ValueError, match="smaller than"):
            chunk_text(_words(100), chunk_tokens=50, overlap_tokens=50)

    def test_token_count_is_reported_per_chunk(self):
        chunks = chunk_text(_words(200), chunk_tokens=100, overlap_tokens=10)
        assert all(c.token_count == count_tokens(c.text) for c in chunks)


def _block(kind: str, text: str, **kw) -> SimpleNamespace:
    return SimpleNamespace(
        kind=kind,
        text=text,
        page_number=kw.get("page_number"),
        heading_path=kw.get("heading_path"),
        bbox=kw.get("bbox"),
        figure_key=kw.get("figure_key"),
        image_media_type=kw.get("image_media_type", "image/png"),
    )


class TestChunkBlocks:
    def test_a_table_that_fits_is_exactly_one_chunk(self):
        table = "| Drug | Dose |\n|---|---|\n| Metformin | 500 mg |"
        chunks = chunk_blocks([_block("table", table, page_number=3)])
        assert len(chunks) == 1
        assert chunks[0].chunk_type == "table"
        assert chunks[0].text == table
        assert chunks[0].page_number == 3

    def test_an_oversized_table_repeats_its_header_in_every_piece(self):
        header = "| Drug | Dose | Renal note |"
        separator = "|---|---|---|"
        rows = [
            f"| Drug{i:03d} | {200 + i} mg | Contraindicated below CrCl 30 |" for i in range(120)
        ]
        block = _block("table", "\n".join([header, separator, *rows]), page_number=4)

        chunks = chunk_blocks([block])

        assert len(chunks) > 1, "a 120-row table should not fit in one chunk"
        for chunk in chunks:
            lines = chunk.text.splitlines()
            assert lines[0] == header
            assert lines[1] == separator
            assert chunk.chunk_type == "table"
            assert chunk.page_number == 4
        emitted = [line for c in chunks for line in c.text.splitlines()[2:]]
        assert emitted == rows

    def test_a_table_whose_header_alone_exceeds_the_budget_is_kept_whole(self):
        header = "| " + " | ".join(f"Column{i}" for i in range(200)) + " |"
        separator = "|" + "---|" * 200
        block = _block("table", "\n".join([header, separator, "| a |", "| b |"]))
        chunks = chunk_blocks([block])
        assert len(chunks) == 1

    def test_an_image_block_becomes_one_image_caption_chunk(self):
        description = "A bar chart titled Q3 Revenue by Region. EMEA 4.2, APAC 2.1."
        chunks = chunk_blocks(
            [_block("image", description, page_number=7, heading_path="Report > Financials")]
        )
        assert len(chunks) == 1
        assert chunks[0].chunk_type == "image_caption"
        assert chunks[0].page_number == 7
        assert chunks[0].contextual_header == "Report > Financials"

    def test_indices_are_continuous_across_blocks_of_every_kind(self):
        blocks = [
            _block("text", _words(400), page_number=1),
            _block("table", "| a | b |\n|---|---|\n| 1 | 2 |", page_number=1),
            _block("image", "A photograph of a factory floor.", page_number=2),
            _block("text", _words(400), page_number=2),
        ]
        chunks = chunk_blocks(blocks)
        assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
        assert {c.chunk_type for c in chunks} == {"text", "table", "image_caption"}

    def test_blocks_with_no_text_are_dropped(self):
        chunks = chunk_blocks([_block("text", "   \n\n  "), _block("table", "")])
        assert chunks == []


class TestEmbeddingText:
    def test_the_heading_path_is_prepended_for_the_vector_only(self):
        chunks = chunk_blocks(
            [_block("text", "Reduce the dose by half.", heading_path="Formulary > Renal")]
        )
        chunk = chunks[0]
        assert chunk.text == "Reduce the dose by half."
        assert chunk.embedding_text() == "Formulary > Renal\n\nReduce the dose by half."

    def test_a_heading_already_opening_the_body_is_not_repeated(self):
        chunks = chunk_blocks(
            [
                _block(
                    "text",
                    "Renal impairment\n\nAdjust the dose.",
                    heading_path="Formulary > Renal impairment",
                )
            ]
        )
        assert chunks[0].embedding_text() == "Formulary\n\nRenal impairment\n\nAdjust the dose."

    def test_no_heading_path_means_the_text_is_embedded_unchanged(self):
        chunks = chunk_blocks([_block("text", "Standalone paragraph.")])
        assert chunks[0].embedding_text() == "Standalone paragraph."


class TestReciprocalRankFusion:
    def _id(self, n: int) -> UUID:
        return UUID(int=n)

    def test_a_chunk_in_both_lists_outranks_one_in_either(self):
        a, b, c = self._id(1), self._id(2), self._id(3)
        fused = reciprocal_rank_fusion([a, b], [c, b], k=60)
        assert fused[0].chunk_id == b
        assert fused[0].in_both

    def test_ranks_are_recorded_per_half(self):
        a, b = self._id(1), self._id(2)
        fused = reciprocal_rank_fusion([a, b], [b])
        by_id = {hit.chunk_id: hit for hit in fused}
        assert by_id[a].dense_rank == 1
        assert by_id[a].lexical_rank is None
        assert by_id[b].dense_rank == 2
        assert by_id[b].lexical_rank == 1

    def test_one_empty_list_degrades_to_the_other_order(self):
        ids = [self._id(i) for i in range(1, 5)]
        fused = reciprocal_rank_fusion(ids, [])
        assert [hit.chunk_id for hit in fused] == ids

    def test_both_empty_is_empty(self):
        assert reciprocal_rank_fusion([], []) == []

    def test_limit_truncates_after_sorting(self):
        ids = [self._id(i) for i in range(1, 11)]
        fused = reciprocal_rank_fusion(ids, [], limit=3)
        assert [hit.chunk_id for hit in fused] == ids[:3]

    def test_duplicates_within_a_list_are_counted_once(self):
        a = self._id(1)
        once = reciprocal_rank_fusion([a], [])
        twice = reciprocal_rank_fusion([a, a], [])
        assert once[0].score == pytest.approx(twice[0].score)

    def test_ordering_is_deterministic_for_tied_scores(self):
        a, b = self._id(1), self._id(2)
        first = [hit.chunk_id for hit in reciprocal_rank_fusion([a], [b])]
        second = [hit.chunk_id for hit in reciprocal_rank_fusion([a], [b])]
        assert first == second == [a, b]
