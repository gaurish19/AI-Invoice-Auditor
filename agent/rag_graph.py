from langgraph.graph import END, StateGraph

from rag_nodes.rag_augmentation import augmentation_node
from rag_nodes.rag_generation import generation_node
from rag_nodes.rag_retrieval import retrieval_node
from rag_nodes.rag_reflection import reflection_node, route_reflection
from state import RAGState


def build_rag_graph(checkpointer):
    graph = StateGraph(RAGState)

    graph.add_node("retrieve", retrieval_node)
    graph.add_node("augment", augmentation_node)
    graph.add_node("generate", generation_node)
    graph.add_node("reflect", reflection_node)

    graph.add_edge("retrieve", "augment")
    graph.add_edge("augment", "generate")
    graph.add_edge("generate", "reflect")

    graph.add_conditional_edges(
        "reflect",
        route_reflection,
        {"retry": "retrieve", "done": END},
    )

    graph.set_entry_point("retrieve")

    # Reuses the same PostgresSaver checkpointer as the ingestion graph.
    # Callers provide a "rag_chat:"-prefixed thread_id per chat session.
    return graph.compile(checkpointer=checkpointer)