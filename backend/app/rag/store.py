"""Save the gym rules chunks in ChromaDB, and search them by meaning.

An embedding is a list of 384 numbers that stands for the meaning of a text.
Texts with a similar meaning get similar numbers, so "Can I pause my plan?" finds
the rule about freezing, even though the rule never says "pause my plan".

ChromaDB makes the embeddings for us, with its built-in model: all-MiniLM-L6-v2.

1. save_chunks   chunks -> embeddings -> ChromaDB
2. search_rules  question -> embedding -> the chunks with the closest meaning
"""

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import settings
from app.rag.chunk import Chunk

def save_chunks(chunks: list[Chunk]) -> None:
    """Store the chunks of a new rules PDF. They replace the old rules."""
    collection = get_collection()
    new_ids = [str(number) for number in range(len(chunks))]  # "0", "1", "2", ...

    # Upsert = add, or overwrite if the id is already there.
    collection.upsert(
        ids=new_ids,
        documents=[chunk.text for chunk in chunks],
        metadatas=[{"section": chunk.section, "page": chunk.page} for chunk in chunks],
    )

    # If the old PDF had more chunks than the new one, remove the ones that are left over.
    leftover_ids = [old_id for old_id in collection.get()["ids"] if old_id not in new_ids]
    if leftover_ids:
        collection.delete(ids=leftover_ids)

def get_collection() -> chromadb.Collection:
    """Open the place where the rules are stored (like a table). Made on first use."""
    client = chromadb.PersistentClient(
        path=settings.chroma_path,
        settings=chromadb.Settings(anonymized_telemetry=False),  # send no usage statistics
    )
    # "cosine" is the usual way to compare the meaning of two texts.
    return client.get_or_create_collection(
        "gym_rules",
        embedding_function=DefaultEmbeddingFunction(),  # all-MiniLM-L6-v2: turns text into 384 numbers
        configuration={"hnsw": {"space": "cosine"}},
    )

def search_rules(question: str, how_many: int = 5) -> list[dict]:
    """The chunks that match the question best, best one first. Empty if there are no rules yet.

    We return 5 because the right chunk is not always the first one, but it is almost always in the top 5.
    """
    found = get_collection().query(query_texts=[question], n_results=how_many)
    return [
        {
            "text": text,
            "section": info["section"],
            "page": info["page"],
            "score": round(1 - distance, 2),  # closer to 1 = closer in meaning
        }
        # [0] = the results of our first (and only) question
        for text, info, distance in zip(found["documents"][0], found["metadatas"][0], found["distances"][0])
    ]
