"""Tests for the DatabaseAnalyzer — requires live PostgreSQL with research schema."""

import pytest

from mcp_forge.analyzers.database import DatabaseAnalyzer
from mcp_forge.ir import ServerSpec


@pytest.fixture
def analyzer():
    return DatabaseAnalyzer(dsn="dbname=m", schema="research", server_name="research-test")


@pytest.mark.integration
class TestIntrospection:
    def test_analyze_returns_server_spec(self, analyzer):
        spec = analyzer.analyze()
        assert isinstance(spec, ServerSpec)
        assert spec.name == "research-test"
        assert spec.source_type == "database"
        assert spec.db_config is not None
        assert spec.db_config.schema_name == "research"

    def test_tools_generated(self, analyzer):
        spec = analyzer.analyze()
        assert len(spec.tools) > 0
        assert len(spec.tools) <= 20
        tool_names = [t.name for t in spec.tools]
        # Should have search tools for FTS tables
        assert any(n.startswith("search_") for n in tool_names)
        # Should have detail tools
        assert any("details" in n for n in tool_names)

    def test_fts_tables_detected(self, analyzer):
        spec = analyzer.analyze()
        search_tools = [t for t in spec.tools if t.name.startswith("search_")]
        # research schema has FTS on findings, hypotheses, questions, refs, journal
        fts_tables = {t.source_table for t in search_tools}
        assert "findings" in fts_tables
        assert "questions" in fts_tables

    def test_tool_descriptions_nonempty(self, analyzer):
        spec = analyzer.analyze()
        for tool in spec.tools:
            assert tool.description, f"{tool.name} has empty description"
            assert len(tool.description.split()) >= 20, f"{tool.name} description too short"

    def test_tool_implementations_present(self, analyzer):
        spec = analyzer.analyze()
        for tool in spec.tools:
            assert tool.implementation, f"{tool.name} has no implementation"
            assert "query_db" in tool.implementation or "sql" in tool.implementation.lower(), (
                f"{tool.name} implementation doesn't use parameterized queries"
            )

    def test_annotations_set(self, analyzer):
        spec = analyzer.analyze()
        for tool in spec.tools:
            assert tool.annotations.read_only_hint is True, f"{tool.name} missing read_only_hint"

    def test_security_parameterized(self, analyzer):
        spec = analyzer.analyze()
        for tool in spec.tools:
            assert tool.security.parameterized_queries is True, f"{tool.name} not using parameterized queries"

    def test_consolidation_groups(self, analyzer):
        spec = analyzer.analyze()
        for tool in spec.tools:
            assert tool.consolidation_group, f"{tool.name} missing consolidation_group"


@pytest.mark.integration
class TestFTSParsing:
    def test_parse_findings_fts(self):
        indexdef = (
            "CREATE INDEX idx_findings_fts ON research.findings "
            "USING gin (to_tsvector('english'::regconfig, ((title || ' '::text) || content)))"
        )
        analyzer = DatabaseAnalyzer(dsn="dbname=m", schema="research")
        fts = analyzer._parse_fts_index(indexdef, "idx_findings_fts")
        assert fts is not None
        assert fts.config == "english"
        assert "title" in fts.columns
        assert "content" in fts.columns

    def test_parse_questions_fts(self):
        indexdef = (
            "CREATE INDEX idx_questions_fts ON research.questions "
            "USING gin (to_tsvector('english'::regconfig, "
            "((question || ' '::text) || COALESCE(answer, ''::text))))"
        )
        analyzer = DatabaseAnalyzer(dsn="dbname=m", schema="research")
        fts = analyzer._parse_fts_index(indexdef, "idx_questions_fts")
        assert fts is not None
        assert "question" in fts.columns
        assert "answer" in fts.columns


class TestSingularize:
    def test_regular_plural(self):
        assert DatabaseAnalyzer._singularize("findings") == "finding"

    def test_ies_plural(self):
        assert DatabaseAnalyzer._singularize("categories") == "category"

    def test_already_singular(self):
        assert DatabaseAnalyzer._singularize("status") == "status"

    def test_ses_plural(self):
        assert DatabaseAnalyzer._singularize("addresses") == "address"


class TestToolPrioritization:
    def test_respects_max_tools(self):
        analyzer = DatabaseAnalyzer(dsn="dbname=m", schema="research", max_tools=5)
        # Create a bunch of tools
        from mcp_forge.ir import ToolSpec

        tools = [ToolSpec(name=f"tool_{i}") for i in range(30)]
        result = analyzer._prioritize_tools(tools)
        assert len(result) == 5

    def test_search_tools_prioritized(self):
        from mcp_forge.ir import ToolSpec

        analyzer = DatabaseAnalyzer(dsn="dbname=m", schema="research", max_tools=2)
        tools = [
            ToolSpec(name="list_stuff"),
            ToolSpec(name="search_findings", response_format_support=True),
            ToolSpec(name="get_thing_details"),
        ]
        result = analyzer._prioritize_tools(tools)
        assert result[0].name == "search_findings"
