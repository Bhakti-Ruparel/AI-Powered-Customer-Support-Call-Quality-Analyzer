"""
chatbot.py  —  LLM-powered RAG chatbot for Call Center Analytics.

Architecture
------------
1. On startup, build a structured "stats context" from the CSV (quality labels,
   avg scores, compliance rates, skill queues, etc.) — this is always injected.
2. A FAISS vector index over call transcripts handles semantic retrieval.
3. The LLM is Mistral-7B-Instruct via HuggingFace Inference API (cloud, no GPU needed).
4. Embeddings are local: sentence-transformers/all-MiniLM-L6-v2.

Setup
-----
1. pip install langchain-core langchain-community langchain-huggingface
        langchain-text-splitters faiss-cpu sentence-transformers huggingface-hub
2. Set env var:  HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxx
   Or create a .env file in call-center-analytics/ with that line.
"""

import os
from pathlib import Path

# Suppress TF noise
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

from dotenv import load_dotenv
load_dotenv()  # loads .env from cwd

HF_TOKEN           = os.getenv("HF_TOKEN", "")
HF_EMBEDDING_MODEL = os.getenv("HF_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
HF_LLM_REPO        = os.getenv("HF_LLM_REPO", "meta-llama/Meta-Llama-3-8B-Instruct")
INDEX_PATH         = os.path.join(os.path.dirname(__file__), "faiss_index")

RAW_CSV = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "raw",
    "call_center_labelled_2500.csv"
)

# ── Lazy imports ──────────────────────────────────────────────────────────────

def _check_deps():
    import importlib.util
    missing = []
    pkg_map = {
        "langchain_core":          "langchain-core",
        "langchain_community":     "langchain-community",
        "langchain_huggingface":   "langchain-huggingface",
        "langchain_text_splitters":"langchain-text-splitters",
        "faiss":                   "faiss-cpu",
        "sentence_transformers":   "sentence-transformers",
        "huggingface_hub":         "huggingface-hub",
    }
    for pkg, install_name in pkg_map.items():
        if importlib.util.find_spec(pkg) is None:
            missing.append(install_name)
    if missing:
        raise ImportError(
            f"Missing packages: {missing}\n"
            f"Run: pip install {' '.join(missing)}"
        )
    if not HF_TOKEN:
        raise ValueError(
            "HF_TOKEN not set. Add it to your .env file:\n  HF_TOKEN=hf_xxxx"
        )


# ── Stats context builder ─────────────────────────────────────────────────────

def _build_stats_context() -> str:
    """Build a structured text summary of the dataset for injection into every prompt."""
    import pandas as pd
    try:
        df = pd.read_csv(RAW_CSV, low_memory=False)
        total = len(df)
        lines = [f"Dataset summary ({total:,} calls total):"]

        if "quality_label" in df.columns:
            for label in ["GOOD", "PARTIAL", "BAD"]:
                n = int((df["quality_label"] == label).sum())
                lines.append(f"  - {label} calls: {n:,} ({n/total:.1%})")

        if "quality_score" in df.columns:
            df["quality_score"] = pd.to_numeric(df["quality_score"], errors="coerce")
            lines.append(f"  - Avg quality score: {df['quality_score'].mean():.1f}/100")

        if "totalDurationSeconds" in df.columns:
            df["totalDurationSeconds"] = pd.to_numeric(df["totalDurationSeconds"], errors="coerce")
            lines.append(f"  - Avg call duration: {df['totalDurationSeconds'].mean()/60:.1f} min")

        if "holdSeconds" in df.columns:
            df["holdSeconds"] = pd.to_numeric(df["holdSeconds"], errors="coerce")
            n_hold = int((df["holdSeconds"] > 0).sum())
            lines.append(f"  - Calls with hold: {n_hold:,} ({n_hold/total:.1%})")

        for col, name in [("c1_greeting_pass", "Greeting (C1)"),
                           ("c2_authentication_pass", "Authentication (C2)"),
                           ("c3_offer_assistance_pass", "Offer Assistance (C3)")]:
            if col in df.columns:
                rate = df[col].map(lambda x: str(x).lower() == "true").mean()
                lines.append(f"  - {name} pass rate: {rate:.1%}")

        if "skillName" in df.columns and "quality_score" in df.columns:
            skill_scores = df.groupby("skillName")["quality_score"].mean().round(1)
            lines.append("  - Avg score by skill queue:")
            for k, v in skill_scores.items():
                lines.append(f"      {k.split('.')[0]}: {v}")

        return "\n".join(lines)
    except Exception as e:
        return f"(Stats unavailable: {e})"

# ── Embeddings & FAISS ────────────────────────────────────────────────────────

def _get_embeddings():
    from langchain_huggingface import HuggingFaceEmbeddings
    return HuggingFaceEmbeddings(
        model_name=HF_EMBEDDING_MODEL,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )


def _load_documents() -> list:
    import pandas as pd
    from langchain_core.documents import Document

    df = pd.read_csv(RAW_CSV, low_memory=False)
    docs = []
    for _, row in df.iterrows():
        text = str(row.get("full_conversation", "")).strip()
        if not text or text == "nan":
            continue
        docs.append(Document(
            page_content=text[:1000],   # cap per-doc length
            metadata={
                "contact_id":    str(row.get("contactId", "")),
                "quality_label": str(row.get("quality_label", "")),
                "skill_name":    str(row.get("skillName", "")),
            },
        ))
    print(f"[chatbot] Loaded {len(docs)} transcript documents")
    return docs


def build_index() -> None:
    """Chunk transcripts, embed, and save FAISS index. Run once."""
    _check_deps()
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    from langchain_community.vectorstores import FAISS

    docs     = _load_documents()
    splitter = RecursiveCharacterTextSplitter(chunk_size=400, chunk_overlap=40)
    chunks   = splitter.split_documents(docs)
    print(f"[chatbot] {len(chunks)} chunks — building FAISS index...")

    embeddings  = _get_embeddings()
    vectorstore = FAISS.from_documents(chunks, embeddings)
    vectorstore.save_local(INDEX_PATH)
    print(f"[chatbot] Index saved → {INDEX_PATH}")


# ── LLM via HuggingFace Inference API ────────────────────────────────────────

class _ZephyrLLM:
    """Thin wrapper around huggingface_hub.InferenceClient for chat models."""

    def __init__(self):
        from huggingface_hub import InferenceClient
        self.client = InferenceClient(model=HF_LLM_REPO, token=HF_TOKEN)

    def invoke(self, prompt: str) -> str:
        messages = [
            {"role": "system", "content": "You are CallIQ, a helpful call center analytics assistant. Answer concisely using the provided statistics."},
            {"role": "user",   "content": prompt},
        ]
        response = self.client.chat_completion(
            messages=messages,
            max_tokens=512,
            temperature=0.2,
        )
        return response.choices[0].message.content.strip()

    def __or__(self, other):
        """Support LCEL pipe: llm | parser"""
        from langchain_core.runnables import RunnableLambda
        llm_invoke = self.invoke
        def _pipe(x):
            text = llm_invoke(x) if isinstance(x, str) else llm_invoke(str(x))
            return other.invoke(text) if hasattr(other, "invoke") else other(text)
        return RunnableLambda(_pipe)

# ── RAG chain ─────────────────────────────────────────────────────────────────

PROMPT_TEMPLATE = """\
You are CallIQ, an AI assistant for a call center analytics platform.
You have access to a dataset of {total_calls} calls with quality scores, compliance data, and transcripts.

Dataset Statistics:
{stats}

Relevant transcript excerpts:
{context}

Answer the following question clearly and concisely using the statistics above. If the answer is directly in the stats, use those exact numbers. Do not make up data.

Question: {question}
Answer:"""


def load_chain():
    """Load FAISS index + LLM and return a callable RAG chain."""
    _check_deps()
    from langchain_community.vectorstores import FAISS
    from langchain_core.runnables import RunnableLambda
    import pandas as pd

    if not Path(INDEX_PATH).exists():
        print("[chatbot] FAISS index not found — building now...")
        build_index()

    embeddings  = _get_embeddings()
    vectorstore = FAISS.load_local(
        INDEX_PATH, embeddings, allow_dangerous_deserialization=True
    )
    retriever = vectorstore.as_retriever(search_kwargs={"k": 3})
    llm       = _ZephyrLLM()

    stats_context = _build_stats_context()
    try:
        total_calls = len(pd.read_csv(RAW_CSV))
    except Exception:
        total_calls = "unknown"

    def run(question: str) -> str:
        docs = retriever.invoke(question)
        context = "\n---\n".join(
            f"[{d.metadata.get('quality_label','')} | {d.metadata.get('skill_name','')}]\n{d.page_content}"
            for d in docs
        )
        prompt = PROMPT_TEMPLATE.format(
            stats=stats_context,
            total_calls=total_calls,
            context=context,
            question=question,
        )
        return llm.invoke(prompt)

    return RunnableLambda(run)


def ask(question: str, chain=None) -> str:
    if chain is None:
        chain = load_chain()
    return chain.invoke(question).strip()


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Loading RAG chain (this may take a moment for embeddings)...")
    chain = load_chain()
    print(f"CallIQ RAG Chatbot  |  LLM: {HF_LLM_REPO}")
    print("Type 'exit' to quit.\n")
    while True:
        q = input("You: ").strip()
        if q.lower() in ("exit", "quit"):
            break
        if q:
            print(f"Bot: {ask(q, chain)}\n")
