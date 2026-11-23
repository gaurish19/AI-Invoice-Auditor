"""Offline RAGAS evaluation of the RAG pipeline's retrieve -> augment ->
generate stages (rag_graph.py).

This is a complement to, not a replacement for, the source-mandated RAG
Triad reflection_node already implements with its exact >0.7 average-score /
max-3-retries rule (project_implementation.md section 2.6). That logic stays
untouched and keeps governing what the agent actually shows users; this
script is a separate, offline benchmarking tool using RAGAS's standard,
peer-reviewed metrics for deeper/batch quality measurement (e.g. for the
project write-up), run manually rather than on every query.

It deliberately runs retrieval_node/augmentation_node/generation_node once
per question (no retry loop), since RAGAS metrics are meant to score a
single retrieve+generate pass, not a pipeline that already self-corrects.

Usage (run inside the agent container, which already has network access to
Postgres/Qdrant/Bedrock):
    docker compose exec agent pip install -r eval/requirements.txt
    docker compose exec agent python -m eval.run_ragas_eval --limit 15
    docker compose exec agent python -m eval.run_ragas_eval --extra eval/custom_questions.json
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from ragas import EvaluationDataset, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

from eval.build_dataset import build_dataset
from llm import embedding_model, rag_llm
from logging_setup import get_logger
from rag_nodes.rag_augmentation import augmentation_node
from rag_nodes.rag_generation import generation_node
from rag_nodes.rag_retrieval import retrieval_node

logger = get_logger(__name__)

RESULTS_DIR = Path(__file__).parent / "results"
METRIC_COLUMNS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")


def _run_single_pass(question: str, invoice_id: str | None) -> tuple[str, list[str]]:
    """Runs the real retrieve -> augment -> generate nodes for one question,
    bypassing the reflection/retry loop so RAGAS scores a single pass."""
    state = {"question": question, "invoice_id": invoice_id}
    state.update(retrieval_node(state))
    state.update(augmentation_node(state))
    state.update(generation_node(state))
    contexts = [c["chunk_text"] for c in (state.get("retrieved_chunks") or [])]
    return state.get("answer") or "", contexts


def run(limit: int, extra_path: str | None) -> None:
    samples = build_dataset(limit=limit, extra_path=extra_path)
    if not samples:
        print(
            "No processed invoices with generated reports were found, and no --extra "
            "question file was given - nothing to evaluate. Process at least one "
            "invoice through the pipeline first, or supply --extra."
        )
        return

    print(f"Evaluating {len(samples)} question(s)...")
    rows = []
    for sample in samples:
        logger.info("Running RAG pass for: %r", sample["question"])
        answer, contexts = _run_single_pass(sample["question"], sample.get("invoice_id"))
        rows.append({
            "user_input": sample["question"],
            "retrieved_contexts": contexts or ["(no chunks retrieved)"],
            "response": answer,
            "reference": sample["reference"],
        })

    dataset = EvaluationDataset.from_list(rows)

    # Reuses this project's own Bedrock models (llm.py) as the RAGAS judge/
    # embedder, so no extra API keys/providers are needed beyond what the
    # agent already requires.
    judge_llm = LangchainLLMWrapper(rag_llm)
    judge_embeddings = LangchainEmbeddingsWrapper(embedding_model)

    metrics = [Faithfulness(), AnswerRelevancy(), ContextPrecision(), ContextRecall()]
    result = evaluate(dataset, metrics=metrics, llm=judge_llm, embeddings=judge_embeddings)

    df = result.to_pandas()
    print(df.to_string(index=False))

    print("\nAverages:")
    for metric in METRIC_COLUMNS:
        if metric in df.columns:
            print(f"  {metric}: {df[metric].mean():.3f}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = RESULTS_DIR / f"ragas_results_{stamp}.csv"
    json_path = RESULTS_DIR / f"ragas_results_{stamp}.json"
    df.to_csv(csv_path, index=False)
    json_path.write_text(json.dumps(df.to_dict(orient="records"), indent=2, default=str))
    print(f"\nSaved: {csv_path}\nSaved: {json_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a RAGAS evaluation of the RAG pipeline.")
    parser.add_argument("--limit", type=int, default=15,
                         help="Max number of already-processed invoices to auto-generate questions from.")
    parser.add_argument("--extra", default=None,
                         help="Optional path to a JSON file of hand-written "
                              "{invoice_number, question, reference} questions to add.")
    args = parser.parse_args()
    run(args.limit, args.extra)
