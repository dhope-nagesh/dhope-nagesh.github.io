---
layout: post
title: "Building RAG Pipelines Visually with LangFlow"
date: 2026-03-03
tags: [AI, LangFlow]
read_time: 10
excerpt: "Building and iterating on RAG pipelines visually with LangFlow, from document ingestion in pgvector to conversational Q&A."
---

In my [previous post on RAG with LangChain and PostgreSQL](/blog/getting-started-with-rag-langchain-postgresql/), I built a RAG pipeline entirely in Python. Writing everything in code gives you full control, but tuning chunk sizes, prompts, and `k` values gets tedious when every tweak means editing a script and re-running it. [LangFlow](https://www.langflow.org) lets you wire those same components up visually, inspect intermediate outputs at each node, and export the flow once it works.

## What is LangFlow?

LangFlow is an open-source visual editor for LLM workflows. Each building block (loader, text splitter, embedding model, vector store, retriever, prompt, LLM) is a node you connect on a canvas. Under the hood it runs [LangChain](https://www.langchain.com), so the mental model carries straight over from code:

- **Faster iteration:** Wire up and tweak a RAG pipeline in minutes without restarting a Python process.
- **Node-level inspection:** See the exact chunks and scores flowing out of each step.
- **Versionable JSON flows:** Export flows to JSON, commit them to Git, or share them with teammates.
- **Built-in API:** Every flow gets a REST endpoint automatically, and you can export Python when you need custom logic.

## Installing LangFlow

```bash
pip install langflow
```

Launch the server:

```bash
langflow run
```

This starts the UI at `http://localhost:7860`. You'll see a blank canvas ready for building.

For a Docker-based setup (recommended for teams):

```bash
docker run -d -p 7860:7860 langflowai/langflow:latest
```

## Building a Document Q&A Pipeline

Let's build the same RAG pipeline from the previous post — document ingestion, vector storage, and Q&A — on LangFlow's canvas.

### Step 1: Document Ingestion Flow

Create a new flow and drag these components onto the canvas:

1. **File Loader** — Accepts uploaded documents (PDF, Markdown, TXT)
2. **Recursive Character Text Splitter** — Splits documents into chunks
3. **OpenAI Embeddings** — Generates vector embeddings for each chunk
4. **pgvector** (or Chroma/FAISS for quick testing) — Stores the embeddings

Wire them in sequence: `File Loader → Text Splitter → Vector Store` with the embeddings component connected to the vector store's embedding input.

Configure the Text Splitter:

```
Chunk Size: 1000
Chunk Overlap: 200
Separators: ["\n\n", "\n", ". ", " "]
```

Configure pgvector connection:

```
Connection String: postgresql://user:pass@localhost:5432/ragdb
Collection Name: langflow_docs
```

Click **Run** to ingest your documents. LangFlow reports how many chunks were created and stored.

### Step 2: Query and Retrieval Flow

Now build the conversational pipeline:

1. **Chat Input** — Accepts user questions
2. **pgvector Retriever** — Fetches relevant chunks
3. **Prompt** — Combines retrieved context with the question
4. **OpenAI Chat Model** — Generates the answer
5. **Chat Output** — Displays the response

The prompt template node should contain:

```
Use the following context to answer the question.
If you don't know the answer based on the context, say so.

Context:
{context}

Question: {question}

Answer:
```

Wire it up: `Chat Input → Retriever → Prompt → LLM → Chat Output`

You now have a working Q&A flow. Open the chat panel on the right to test a few queries right away.

## LangFlow's Playground

The **Playground** is where visual tooling actually saves time during RAG tuning:

- Click any node after a run to inspect what entered and left it.
- Check which document chunks the retriever pulled and what their similarity scores were.
- Change chunk size, swap models, or adjust `k` and re-run immediately without restarting anything.
- Test multi-turn follow-up questions with conversation history attached.

## Adding Advanced RAG Patterns

### Conversational Memory

To support follow-up questions, add a **Chat Memory** component:

1. Drag a **Message History** node onto the canvas
2. Connect it to the Prompt node
3. Update the prompt to include `{history}` variable

Now the LLM can resolve references like "tell me more about that" using conversation history.

### Conditional Routing

LangFlow supports conditional logic through **Router** nodes. A common pattern:

1. **Intent Classifier** — Determines if the question needs retrieval or is general chat
2. **Router** — Sends retrieval questions to the RAG pipeline, general questions directly to the LLM

This avoids unnecessary vector lookups for greetings or off-topic messages.

### Multi-Source Retrieval

If you have separate knowledge bases (for example, product docs and support FAQs), drop multiple retriever nodes onto the canvas, wire them into a **Merge** node, and pass the combined context into your prompt. In code that takes noticeably more plumbing; on the canvas it is two extra nodes.

## Exporting to Production

LangFlow flows can be deployed in a few ways:

### Built-in API

Every flow gets an automatic API endpoint. From the flow editor, click **API** to get the curl command:

```bash
curl -X POST "http://localhost:7860/api/v1/run/<flow-id>" \
  -H "Content-Type: application/json" \
  -d '{"input_value": "How do I configure replication?", "output_type": "chat"}'
```

### Python Integration

Use the [LangFlow SDK](https://docs.langflow.org/deployment-api) to call flows from your application:

```python
from langflow.load import run_flow_from_json

result = run_flow_from_json(
    flow="my_rag_flow.json",
    input_value="How do I configure replication?",
    fallback_to_env_vars=True,
)
print(result[0].outputs[0].results["message"].text)
```

### Docker Deployment

For production, run LangFlow behind a reverse proxy with persistent storage:

```yaml
version: "3.8"
services:
  langflow:
    image: langflowai/langflow:latest
    ports:
      - "7860:7860"
    environment:
      - LANGFLOW_DATABASE_URL=postgresql://user:pass@db:5432/langflow
      - OPENAI_API_KEY=${OPENAI_API_KEY}
    volumes:
      - langflow_data:/app/langflow

  db:
    image: pgvector/pgvector:pg16
    environment:
      - POSTGRES_DB=langflow
      - POSTGRES_USER=user
      - POSTGRES_PASSWORD=pass
    volumes:
      - pg_data:/var/lib/postgresql/data

volumes:
  langflow_data:
  pg_data:
```

## LangFlow vs Writing Code

When should you use LangFlow vs raw LangChain code?

| Aspect | LangFlow | LangChain Code |
|--------|----------|----------------|
| **Prototyping speed** | Fast (visual drag-and-drop) | Slower edit/run/debug loop |
| **Debugging** | Visual node inspection | Print statements / debugger |
| **Team collaboration** | Share JSON flows; non-devs can inspect | Requires Python knowledge |
| **Customization** | Limited to available components | Full control in Python |
| **Production control** | Good for standard patterns | Full control over execution |
| **CI/CD integration** | Flows as JSON artifacts | Standard code pipelines |

In practice, LangFlow works best for quickly validating chunking, prompts, and retrieval quality before you decide whether to ship the flow as-is or move custom logic into Python.

## Best Practices

1. **Commit exported JSON flows to Git.** They diff cleanly and make changes reviewable.
2. **Keep secrets in environment variables** using `{env.OPENAI_API_KEY}` syntax in configuration fields (see the [global variables docs](https://docs.langflow.org/configuration-global-variables)).
3. **Validate retrieval in the Playground first** before exposing the flow's API endpoint.
4. **Watch per-run token counts** in LangFlow so large `k` values or long prompts don't quietly inflate API bills.
5. **Start with the minimal chain** (`Loader → Splitter → VectorStore → Retriever → LLM`) and only add memory, routing, or re-ranking once the baseline retrieves the right documents.
