"""A small made-up library, and a stand-in for embeddinggemma-2 that knows a few subjects."""
from datetime import datetime

from agent.library.store import Library
from agent.models import ReadResult
from tests.helpers import Scripted

SHOTS = [  # id, topic, summary, author, category, day in December 2026, text in the image
    ("hash", "Consistent hashing", "Each key belongs to the next server on a ring.", "Asha Example", "System Design", 24, "hash ring 9:41"),
    ("nodes", "Consistent hashing", "Many points for each server even out the load.", "Dev Example", "System Design", 25, "virtual nodes"),
    ("rag", "Retrieval-augmented generation", "Find the closest chunks for the model.", "Ravi Example", "AI/ML", 25, "Pinecone vector store"),
    ("star", "STAR interview answers", "Situation, task, action, result.", "Kabir Example", "Career", 23, "Practise aloud"),
    ("joke", "", "A joke about to-do lists.", "Nina Example", "Not study", 22, "मुझे टोकन दो"),
]
SUBJECTS = [("server", "load balancing"), ("chunk", "documents"), ("interview", "job"), ("joke", "funny")]


def fill(library: Library) -> Library:
    for name, topic, summary, author, genre, day, text in SHOTS:
        library.add(ReadResult(name, genre != "Not study", genre, topic, summary, author, 1.0),
                    datetime(2026, 12, day, 10), text, b"jpeg " + name.encode())
    return library


def vector_of(text: str) -> list[float]:
    return [1.0 if any(word in text.casefold() for word in words) else 0.01 for words in SUBJECTS]


class Sarvam(Scripted):
    """Plays the chat replies in order, and embeds by subject."""

    def __init__(self, *turns, embed_error=None):
        super().__init__(*turns)
        self.embedded, self.embed_error = [], embed_error

    def embed(self, model, texts):
        assert model == "embeddinggemma-2"
        if self.embed_error:
            raise self.embed_error
        self.embedded += texts
        return [vector_of(text) for text in texts]
