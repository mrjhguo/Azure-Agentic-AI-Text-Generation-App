"""
Minimal RAG (Retrieval-Augmented Generation) helper.

Flow:
1. Split documents into overlapping chunks.
2. Turn each chunk into an embedding vector (via your embeddings model).
3. At question time, embed the question and find the most similar chunks.
4. Paste those chunks into the prompt so the chat model answers from them.
"""

import numpy as np  # Vector math for similarity search


def chunk_text(text, chunk_size=800, overlap=100):
    """Split text into overlapping character chunks so context isn't cut mid-idea."""
    chunks = []
    step = chunk_size - overlap  # How far to move the window each time
    for start in range(0, len(text), step):
        chunk = text[start:start + chunk_size].strip()
        if chunk:
            chunks.append(chunk)
    return chunks


class SimpleRAG:
    """In-memory vector index. Fine for a few documents; use a vector DB for large corpora."""

    def __init__(self, client, embedding_model):
        self.client = client  # An openai.OpenAI client (same base_url/api_key as your chat calls)
        self.embedding_model = embedding_model  # Name of your *embedding* deployment, e.g. "text-embedding-3-small"
        self.chunks = []  # List of (source_name, chunk_text)
        self.vectors = None  # numpy array, one normalized row per chunk

    def _embed(self, texts, batch_size=64):
        """Embed a list of strings, in batches, returning a normalized numpy matrix."""
        all_vectors = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            resp = self.client.embeddings.create(model=self.embedding_model, input=batch)
            all_vectors.extend(item.embedding for item in resp.data)
        matrix = np.array(all_vectors, dtype=np.float32)
        # Normalize so a plain dot product equals cosine similarity
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        return matrix / np.where(norms == 0, 1, norms)

    def add_document(self, source_name, text):
        """Chunk, embed and add one document to the index."""
        new_chunks = chunk_text(text)
        if not new_chunks:
            return 0
        new_vectors = self._embed(new_chunks)
        self.chunks.extend((source_name, c) for c in new_chunks)
        self.vectors = new_vectors if self.vectors is None else np.vstack([self.vectors, new_vectors])
        return len(new_chunks)

    def retrieve(self, query, k=3):
        """Return the top-k most similar chunks as (score, source_name, chunk_text)."""
        if self.vectors is None or not self.chunks:
            return []
        query_vec = self._embed([query])[0]
        scores = self.vectors @ query_vec  # Cosine similarity against every chunk
        top = np.argsort(scores)[::-1][:k]  # Indices of the best matches, highest first
        return [(float(scores[i]), *self.chunks[i]) for i in top]

    def build_prompt(self, question, k=3):
        """Wrap the question with retrieved context. Returns (prompt, sources)."""
        results = self.retrieve(question, k)
        if not results:
            return question, []
        context = "\n\n".join(f"[{src}]\n{chunk}" for _, src, chunk in results)
        prompt = (
            "Answer the question using the context below. "
            "If the answer is not in the context, say you don't know.\n\n"
            f"Context:\n{context}\n\n"
            f"Question: {question}"
        )
        return prompt, sorted({src for _, src, _ in results})
