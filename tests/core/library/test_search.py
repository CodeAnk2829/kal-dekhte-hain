from dataclasses import replace
from datetime import date

import pytest

from agent.library.search import Wanted, search, split_words
from agent.library.store import Library, document
from tests.core.library.samples import fill, vector_of


@pytest.fixture
def shots(tmp_path):
    library = fill(Library(tmp_path / "library.db"))
    library.set_vectors({s.result.image_id: (document(s.result), vector_of(document(s.result))) for s in library.all()})
    return library.all()


def names(shots, wanted, vector=None):
    return [match.shot.result.image_id for match in search(shots, wanted, vector)[0]]


def test_by_meaning_finds_a_post_that_never_uses_the_word(shots):
    assert set(names(shots, Wanted("load balancing"), vector_of("load balancing"))[:2]) == {"hash", "nodes"}


def test_by_word_looks_at_the_description_the_author_and_the_picture(shots):
    assert names(shots, Wanted(words=["Pinecone"])) == ["rag"]
    assert names(shots, Wanted(words=["kabir"])) == ["star"]
    assert names(shots, Wanted(words=["Kubernetes"])) == []


def test_a_longer_form_of_a_word_counts_but_a_short_beginning_does_not(shots):
    assert set(names(shots, Wanted(words=["hash"]))) == {"hash", "nodes"}
    assert names(shots, Wanted(words=["sta"])) == []


def test_a_match_in_both_ways_comes_first(shots):
    found = search(shots, Wanted("load balancing", ["virtual"]), vector_of("load balancing"))[0]
    assert found[0].shot.result.image_id == "nodes" and found[0].words == ["virtual"]


def test_a_word_in_the_description_beats_one_only_in_the_picture(shots):
    shots = [replace(shot, text="interview tips below") if shot.result.image_id == "rag" else shot for shot in shots]
    assert names(shots, Wanted(words=["interview"])) == ["star", "rag"]


def test_dates_include_both_days(shots):
    day = date(2026, 12, 25)
    assert set(names(shots, Wanted(since=day, until=day))) == {"nodes", "rag"}
    assert names(shots, Wanted(since=date(2027, 1, 1))) == []


def test_a_category_alone_lists_the_newest_first(shots):
    assert names(shots, Wanted(genre="System Design")) == ["nodes", "hash"]


def test_a_wrongly_guessed_category_does_not_hide_anything(shots):
    assert names(shots, Wanted(words=["pinecone"], genre="Data")) == ["rag"]
    found = names(shots, Wanted(words=["pinecone"], genre="Career"))
    assert set(found) == {"rag", "star"}


def test_a_category_moves_its_screenshots_up(shots):
    vector = vector_of("load balancing, documents")
    assert names(shots, Wanted("x"), vector)[0] != "rag"
    assert names(shots, Wanted("x", genre="AI/ML"), vector)[0] == "rag"


def test_weak_matches_by_meaning_are_left_out(shots):
    vector = vector_of("load balancing")
    assert set(names(shots, Wanted("load balancing"), vector)) == {"hash", "nodes"}
    day = date(2026, 12, 25)  # the dates have chosen already, so nothing more is left out
    assert set(names(shots, Wanted("load balancing", since=day, until=day), vector)) == {"nodes", "rag"}


def test_at_most_ten_but_the_count_covers_all(shots):
    many = [replace(shots[0], result=replace(shots[0].result, image_id=str(n))) for n in range(25)]
    found, fitting = search(many, Wanted())
    assert len(found) == 10 and fitting == 25


def test_a_screenshot_without_a_vector_can_still_be_found_by_word(shots):
    shots = [replace(shot, vector=None) for shot in shots]
    assert names(shots, Wanted("rings", ["ring"]), vector_of("server")) == ["hash"]


def test_words_in_hindi_stay_whole():
    assert split_words("मुझे टोकन, दो! C++ & RAG-based") == ["मुझे", "टोकन", "दो", "c", "rag", "based"]
    assert split_words("क्\u200dष") == ["क्ष"]


def test_hindi_text_in_a_picture_is_searched(shots):
    assert names(shots, Wanted(words=["टोकन"])) == ["joke"]
