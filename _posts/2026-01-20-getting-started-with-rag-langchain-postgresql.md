---
layout: post
title: "Getting Started with RAG Using LangChain and PostgreSQL"
date: 2026-01-20
tags: [AI, Python, LangChain]
read_time: 10
excerpt: "Building a Retrieval-Augmented Generation pipeline with LangChain, PostgreSQL pgvector, and OpenAI embeddings for document search."
---

If you want an LLM to answer questions over your own documentation or internal runbooks, fine-tuning is rarely the right starting point. Fine-tuning teaches style and format, not reliably up-to-date facts. Retrieval-Augmented Generation (RAG) solves this by fetching relevant snippets at query time and passing them into the prompt.

Here is how to put together a working RAG pipeline with LangChain and PostgreSQL using the `pgvector` extension.

## How RAG Works

An LLM on its own hits two walls with private data: it wasn't trained on your internal docs, and when it doesn't know something, it often invents an answer anyway. RAG narrows that gap in three steps:

1. **Ingest:** Split source documents into chunks, compute embeddings, and store them in a vector index.
2. **Retrieve:** Embed the incoming question and pull the closest matching chunks.
3. **Generate:** Hand those chunks to the LLM as context and instruct it to answer from them.

## Setting Up pgvector

Using PostgreSQL with `pgvector` lets you keep vector search inside a database you already know how to back up, monitor, and query with SQL:

```sql
CREATE EXTENSION vector;

CREATE TABLE documents (
    id SERIAL PRIMARY KEY,
    content TEXT NOT NULL,
    metadata JSONB,
    embedding vector(1536)
);

CREATE INDEX ON documents USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);
```

## Building the Ingestion Pipeline

Using LangChain, the ingestion pipeline is just a few lines:

```python
from langchain_community.document_loaders import DirectoryLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_community.vectorstores import PGVector

# 1. Load documents
loader = DirectoryLoader("./docs", glob="**/*.md")
documents = loader.load()

# 2. Split into chunks
text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=1000,
    chunk_overlap=200,
    separators=["\n\n", "\n", ". ", " ", ""]
)
chunks = text_splitter.split_documents(documents)

# 3. Store embeddings in PostgreSQL
CONNECTION_STRING = "postgresql://user:pass@localhost:5432/ragdb"

vectorstore = PGVector.from_documents(
    documents=chunks,
    embedding=OpenAIEmbeddings(model="text-embedding-3-small"),
    connection_string=CONNECTION_STRING,
    collection_name="my_docs",
)
```

### Chunking Strategy Matters

Chunk size and overlap have an outsized impact on answer quality:

- Under 200 tokens, chunks lose surrounding context and you end up retrieving disconnected fragments.
- Over 2,000 tokens, the relevant answer gets buried in unrelated text.
- 500 to 1,000 tokens with 10–20% overlap is a good default starting point.

`RecursiveCharacterTextSplitter` splits along paragraph and sentence boundaries first before falling back to character limits, which avoids slicing sentences in half.

## Building the Query Pipeline

```python
from langchain_openai import ChatOpenAI
from langchain.chains import RetrievalQA
from langchain.prompts import PromptTemplate

# Create retriever
retriever = vectorstore.as_retriever(
    search_type="similarity",
    search_kwargs={"k": 4}
)

# Custom prompt template
template = """Use the following context to answer the question.
If you don't know the answer based on the context, say so.

Context:
{context}

Question: {question}

Answer:"""

prompt = PromptTemplate(
    template=template,
    input_variables=["context", "question"]
)

# Build the chain
qa_chain = RetrievalQA.from_chain_type(
    llm=ChatOpenAI(model="gpt-4", temperature=0),
    chain_type="stuff",
    retriever=retriever,
    chain_type_kwargs={"prompt": prompt},
    return_source_documents=True,
)

# Query
result = qa_chain.invoke({"query": "How do I configure replication?"})
print(result["result"])
```

## Improving Retrieval Quality

Basic similarity search is a good start, but there are several techniques to improve quality:

### Hybrid Search

Combine vector similarity with keyword search for better recall:

```python
retriever = vectorstore.as_retriever(
    search_type="mmr",  # Maximal Marginal Relevance
    search_kwargs={
        "k": 4,
        "fetch_k": 20,  # Fetch more, then re-rank for diversity
    }
)
```

### Metadata Filtering

Use PostgreSQL's JSONB capabilities to filter before vector search:

```python
retriever = vectorstore.as_retriever(
    search_kwargs={
        "k": 4,
        "filter": {"source": "admin-guide"}
    }
)
```

### Re-ranking

Add a cross-encoder re-ranking step after initial retrieval to improve precision. This is especially useful when you retrieve a larger set (say 20 documents) and want to pick the top 4.

## Why PostgreSQL for Vector Search?

Running `pgvector` instead of spinning up a separate vector database keeps the stack simple:

1. **One database to operate:** Backups, replication, upgrades, and monitoring stay in Postgres.
2. **Atomic updates:** Documents, metadata, and embeddings live in the same transaction, so they don't drift out of sync.
3. **SQL + vector filtering:** You can join vector results against relational tables or filter by `JSONB` fields in one query.

Up to a few million vectors, `pgvector` holds up well. At larger scales or tighter latency targets, switch from `ivfflat` to an HNSW index (available since pgvector 0.5.0).

Start with the minimal pipeline above, inspect the chunks your retriever actually returns for a handful of real queries, and tune chunking or re-ranking from there. Most RAG quality bugs turn out to be retrieval bugs, not LLM bugs.
