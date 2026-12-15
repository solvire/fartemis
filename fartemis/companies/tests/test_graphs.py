"""Functional tests for the company sentiment graph builder.

The builder wires a LangGraph workflow. Building it only needs a Runnable LLM
and a prompt template, so the LLM provider is stubbed to keep the test
hermetic. The tests assert the compiled graph's node and edge wiring.
"""

from unittest.mock import patch

from langchain_core.runnables import RunnableLambda

import pytest

import fartemis.companies.graphs as graphs

EXPECTED_NODES = {
    "generate_queries",
    "search_tavily",
    "process_references",
    "analyze_sentiment",
}


def _fake_llm(*args, **kwargs):
    return RunnableLambda(lambda _input: "[]")


@pytest.fixture
def compiled_graph():
    with patch.object(graphs, "ChatOpenAI", _fake_llm):
        return graphs.create_company_sentiment_graph()


def test_returns_a_compiled_graph(compiled_graph):
    assert hasattr(compiled_graph, "invoke")
    assert hasattr(compiled_graph, "stream")
    assert compiled_graph.get_name() == "LangGraph"


def test_graph_registers_the_expected_nodes(compiled_graph):
    nodes = set(compiled_graph.get_graph().nodes)
    assert EXPECTED_NODES.issubset(nodes)


def test_graph_wiring_chains_the_nodes_in_order(compiled_graph):
    edges = {
        (edge.source, edge.target) for edge in compiled_graph.get_graph().edges
    }
    assert ("__start__", "generate_queries") in edges
    assert ("generate_queries", "search_tavily") in edges
    assert ("search_tavily", "process_references") in edges
    assert ("process_references", "analyze_sentiment") in edges
    assert ("analyze_sentiment", "__end__") in edges


def test_entry_point_is_query_generation(compiled_graph):
    graph = compiled_graph.get_graph()
    outgoing = {edge.target for edge in graph.edges if edge.source == "__start__"}
    assert outgoing == {"generate_queries"}
