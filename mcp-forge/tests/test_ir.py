"""Tests for the IR data model."""

from mcp_forge.ir import (
    ColumnInfo,
    DBConfig,
    ForeignKeyInfo,
    FTSConfig,
    ParamSpec,
    ResourceSpec,
    ServerSpec,
    TableInfo,
    ToolAnnotations,
    ToolSpec,
    ValidationRule,
)


class TestParamSpec:
    def test_defaults(self):
        p = ParamSpec(name="query")
        assert p.type == "str"
        assert p.required is True
        assert p.default is None

    def test_with_enum(self):
        p = ParamSpec(name="format", type="str", enum=["concise", "detailed"])
        assert p.enum == ["concise", "detailed"]


class TestToolSpec:
    def test_minimal(self):
        t = ToolSpec(name="get_data")
        assert t.name == "get_data"
        assert t.params == []
        assert t.security.parameterized_queries is True

    def test_roundtrip(self, sample_tool):
        data = sample_tool.model_dump()
        restored = ToolSpec.model_validate(data)
        assert restored.name == sample_tool.name
        assert len(restored.params) == len(sample_tool.params)
        assert restored.annotations.read_only_hint is True

    def test_implementation_stored(self, sample_tool):
        assert "query_db" in sample_tool.implementation


class TestToolAnnotations:
    def test_defaults_none(self):
        a = ToolAnnotations()
        assert a.read_only_hint is None
        assert a.destructive_hint is None

    def test_serialization(self):
        a = ToolAnnotations(title="Test", read_only_hint=True)
        data = a.model_dump(exclude_none=True)
        assert data == {"title": "Test", "read_only_hint": True}


class TestValidationRule:
    def test_construction(self):
        r = ValidationRule(param="limit", rule="max", value=100, error_message="Too many")
        assert r.param == "limit"
        assert r.value == 100


class TestServerSpec:
    def test_minimal(self):
        s = ServerSpec(name="test-server")
        assert s.tools == []
        assert s.transport == "stdio"
        assert s.source_type == "database"

    def test_with_db_config(self, sample_server):
        assert sample_server.db_config is not None
        assert sample_server.db_config.schema_name == "research"

    def test_roundtrip(self, sample_server):
        data = sample_server.model_dump()
        restored = ServerSpec.model_validate(data)
        assert restored.name == sample_server.name
        assert len(restored.tools) == 1
        assert restored.tools[0].name == "search_findings"


class TestTableInfo:
    def test_construction(self):
        t = TableInfo(
            name="findings",
            columns=[
                ColumnInfo(name="id", data_type="integer", is_primary_key=True),
                ColumnInfo(name="title", data_type="text"),
            ],
            primary_key="id",
            fts=FTSConfig(index_name="idx_findings_fts", columns=["title", "content"]),
            approx_row_count=189,
        )
        assert t.primary_key == "id"
        assert len(t.columns) == 2
        assert t.fts is not None
        assert t.fts.columns == ["title", "content"]

    def test_foreign_keys(self):
        t = TableInfo(
            name="findings",
            foreign_keys=[
                ForeignKeyInfo(column="domain_id", foreign_table="domains", foreign_column="id"),
            ],
        )
        assert len(t.foreign_keys) == 1
        assert t.foreign_keys[0].foreign_table == "domains"


class TestResourceSpec:
    def test_defaults(self):
        r = ResourceSpec(uri="schema://tables", name="tables", description="Table list")
        assert r.mime_type == "text/plain"


class TestDBConfig:
    def test_defaults(self):
        c = DBConfig(dsn="dbname=m")
        assert c.schema_name == "public"

    def test_custom_schema(self):
        c = DBConfig(dsn="dbname=m", schema_name="research")
        assert c.schema_name == "research"
