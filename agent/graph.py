from langgraph.graph import END, StateGraph

from nodes.extractor import extract_node, parse_fields_node
from nodes.indexer import indexing_node
from nodes.monitor import monitor_node, route_duplicate
from nodes.reporter import reporting_node
from nodes.translator import translate_node
from nodes.validator import business_validation_node, data_validation_node
from state import State


def build_graph(checkpointer):
    graph = StateGraph(State)

    graph.add_node("check_duplicate", monitor_node)
    graph.add_node("extract", extract_node)
    graph.add_node("parse_fields", parse_fields_node)
    graph.add_node("translate", translate_node)
    graph.add_node("validate_data", data_validation_node)
    graph.add_node("validate_business", business_validation_node)
    graph.add_node("report", reporting_node)
    graph.add_node("index", indexing_node)
    graph.add_conditional_edges("check_duplicate", route_duplicate, {"skip": END, "extract": "extract"})
    graph.add_edge("extract", "translate")
    graph.add_edge("translate", "parse_fields")
    graph.add_edge("parse_fields", "validate_data")
    graph.add_edge("validate_data", "validate_business")
    graph.add_edge("validate_business", "report")
    graph.add_edge("report", "index")
    graph.add_edge("index", END)

    graph.set_entry_point("check_duplicate")

    return graph.compile(checkpointer=checkpointer)


def display_graph(app):
    print(app.get_graph().draw_ascii())
