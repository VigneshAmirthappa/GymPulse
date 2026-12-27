"""Save the gym rules chunks in ChromaDB, and search them by meaning.

An embedding is a list of numbers that stands for the meaning of a text.
Texts with a similar meaning get similar numbers, so "Can I pause my plan?" finds
the rule about freezing, even though the rule never says "pause my plan".

OpenAI makes the embeddings, with the model text-embedding-3-small (1,536 numbers for each text).
It found the right rule more often than the free models we tried, above all in questions with typos.

1. save_chunks   chunks -> embeddings -> ChromaDB
2. search_rules  question -> embedding -> the chunks with the closest meaning
"""

from datetime import UTC, datetime
from threading import Lock

import chromadb
from langchain_openai import OpenAIEmbeddings
from langsmith import traceable
from openai import OpenAIError

from app.config import settings
from app.rag.chunk import Chunk

# ChromaDB crashes if two requests open it for the first time at the same moment, so they take turns.
open_one_at_a_time = Lock()


class AINotAvailable(Exception):
    """The AI has no key, cannot be reached, or sent a reply we cannot use."""


def make_embeddings(texts: list[str]) -> list[list[float]]:
    """Turn each text into the numbers that stand for its meaning."""
    if not settings.llm_api_key:
        raise AINotAvailable("The AI is not set up yet: add LLM_API_KEY to the .env file")
    model = OpenAIEmbeddings(
        model=settings.embedding_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=30,  # seconds
        check_embedding_ctx_length=False,  # our texts are short, so no need to check their length
    )
    try:
        return model.embed_documents(texts)
    except OpenAIError as error:
        raise AINotAvailable("The AI could not read the text. Check the LLM settings, or try again") from error


def save_chunks(chunks: list[Chunk], file_name: str = "") -> None:
    """Store the chunks of a new rules PDF. They replace the old rules."""
    # Kept with every chunk, so the Settings page can show which PDF is in use
    file_info = {"file_name": file_name, "uploaded_at": datetime.now(UTC).isoformat()} if file_name else {}

    # First the embeddings: if the AI is not available, we stop here and the old rules stay.
    embeddings = make_embeddings([chunk.text for chunk in chunks])

    collection = get_collection()
    new_ids = [str(number) for number in range(len(chunks))]  # "0", "1", "2", ...

    # Upsert = add, or overwrite if the id is already there.
    collection.upsert(
        ids=new_ids,
        embeddings=embeddings,
        documents=[chunk.text for chunk in chunks],
        metadatas=[{"section": chunk.section, "page": chunk.page, **file_info} for chunk in chunks],
    )

    # If the old PDF had more chunks than the new one, remove the ones that are left over.
    leftover_ids = [old_id for old_id in collection.get()["ids"] if old_id not in new_ids]
    if leftover_ids:
        collection.delete(ids=leftover_ids)


def saved_file() -> dict | None:
    """The name and upload time of the rules PDF in use. None if there are no rules.
    Rules saved before we kept the name have neither."""
    found = get_collection().get(limit=1, include=["metadatas"])["metadatas"]
    if not found:
        return None
    return {"file_name": found[0].get("file_name"), "uploaded_at": found[0].get("uploaded_at")}


def delete_rules() -> bool:
    """Delete all the rules. False if there were none."""
    collection = get_collection()
    ids = collection.get(include=[])["ids"]
    if ids:
        collection.delete(ids=ids)
    return bool(ids)


def get_collection() -> chromadb.Collection:
    """Open the place where the rules are stored (like a table). Made on first use."""
    with open_one_at_a_time:
        client = chromadb.PersistentClient(
            path=settings.chroma_path,
            settings=chromadb.Settings(anonymized_telemetry=False),  # send no usage statistics
        )
    return client.get_or_create_collection(
        # The numbers of two models cannot be mixed, so each model has its own collection.
        f"gym_rules_{settings.embedding_model}",
        embedding_function=None,  # we make the embeddings ourselves, in make_embeddings
        # "cosine" is the usual way to compare the meaning of two texts.
        configuration={"hnsw": {"space": "cosine"}},
    )


@traceable  # show the search as its own step in LangSmith
def search_rules(question: str, top_k: int = 5) -> list[dict]:
    """The chunks that match the question best, best one first. Empty if there are no rules yet.

    We return 5 because the right chunk is not always the first one, but it is almost always in the top 5.
    """
    collection = get_collection()
    if collection.count() == 0:
        return []
    found = collection.query(query_embeddings=make_embeddings([question]), n_results=top_k)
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
