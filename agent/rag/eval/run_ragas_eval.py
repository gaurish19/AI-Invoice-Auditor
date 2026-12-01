"""Offline RAGAS evaluation of the RAG pipeline."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from ragas import EvaluationDataset, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

from rag.eval.build_dataset import build_dataset
from llm import embedding_model, rag_llm
from logging_setup import get_logger
from rag.rag_nodes.rag_augmentation import augmentation_node
from rag.rag_nodes.rag_generation import generation_node
from rag.rag_nodes.rag_retrieval import retrieval_node

logger = get_logger(__name__)

RESULTS_DIR = Path(__file__).parent / "results"
METRIC_COLUMNS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")


def _run_single_pass(question: str, invoice_id: str | None) -> tuple[str, list[str]]:
    state = {"question": question, "invoice_id": invoice_id}
    state.update(retrieval_node(state))
    state.update(augmentation_node(state))
    state.update(generation_node(state))
    contexts = [context["chunk_text"] for context in (state.get("retrieved_chunks") or [])]
    return state.get("answer") or "", contexts


def run(limit: int, extra_path: str | None) -> None:
    samples = build_dataset(limit=limit, extra_path=extra_path)
    if not samples:
        print("No processed invoices with generated reports were found, and no --extra question file was given.")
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
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--extra", default=None)
    args = parser.parse_args()
    run(args.limit, args.extra)
