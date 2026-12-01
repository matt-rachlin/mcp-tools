"""Shared test fixtures for MCP Forge."""

import pytest

from mcp_forge.ir import (
    DBConfig,
    ParamSpec,
    ServerSpec,
    ToolAnnotations,
    ToolSecuritySpec,
    ToolSpec,
    ValidationRule,
)


@pytest.fixture
def sample_tool() -> ToolSpec:
    """A well-formed tool spec that should score high."""
    return ToolSpec(
        name="search_findings",
        title="Search Research Findings",
        description=(
            "Search research findings by keyword using full-text search. "
            "Use this tool when you need to find specific research findings "
            "matching a text query. Returns finding titles, domains, and "
            "confidence levels. Supports partial matches and ranks results "
            "by relevance. Results are limited to active (non-superseded) findings."
        ),
        params=[
            ParamSpec(name="query", type="str", description="Search terms to match against finding titles and content"),
            ParamSpec(
                name="limit",
                type="int",
                description="Maximum results to return (default 20, max 100)",
                required=False,
                default=20,
            ),
        ],
        annotations=ToolAnnotations(title="Search Findings", read_only_hint=True, idempotent_hint=True),
        consolidation_group="findings",
        response_format_support=True,
        security=ToolSecuritySpec(
            parameterized_queries=True,
            input_validation=[
                ValidationRule(param="limit", rule="max", value=100, error_message="Limit cannot exceed 100"),
            ],
        ),
        error_guidance={"no_results": "No findings matched your query. Try broader search terms."},
        implementation=(
            'sql = "SELECT title FROM research.findings WHERE title ILIKE %s LIMIT %s"\n'
            'results = query_db(sql, (f"%{query}%", limit))\n'
            "if not results:\n"
            '    return "No findings matched your query."\n'
            'return "\\n".join(r["title"] for r in results)'
        ),
        source_table="findings",
    )


@pytest.fixture
def minimal_tool() -> ToolSpec:
    """A bare-minimum tool spec that should score low."""
    return ToolSpec(
        name="get_data",
        title="Get Data",
        description="Gets data from the database.",
        params=[ParamSpec(name="id", type="int")],
        implementation='return "data"',
    )


@pytest.fixture
def sample_server(sample_tool: ToolSpec) -> ServerSpec:
    """A well-formed server spec with one tool."""
    return ServerSpec(
        name="research-db",
        description="MCP server for the research database",
        tools=[sample_tool],
        db_config=DBConfig(dsn="dbname=m", schema_name="research"),
        source_type="database",
    )
