"""Tests for the code generator."""

import subprocess

import pytest

from mcp_forge.generator.base import Generator
from mcp_forge.ir import DBConfig, ParamSpec, ServerSpec, ToolAnnotations, ToolSpec


@pytest.fixture
def db_spec() -> ServerSpec:
    return ServerSpec(
        name="test-server",
        description="A test MCP server",
        tools=[
            ToolSpec(
                name="search_items",
                title="Search Items",
                description=(
                    "Search items by keyword. Use this tool when you need to find items "
                    "matching a text query. Returns item names and descriptions for each match."
                ),
                params=[
                    ParamSpec(name="query", type="str", description="Search terms"),
                    ParamSpec(name="limit", type="int", description="Max results", required=False, default=20),
                ],
                annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
                consolidation_group="items",
                implementation=(
                    'sql = "SELECT name FROM test.items WHERE name ILIKE %s LIMIT %s"\n'
                    'results = query_db(sql, (f"%{query}%", limit))\n'
                    "if not results:\n"
                    '    return "No items found."\n'
                    'return "\\n".join(r["name"] for r in results)'
                ),
            ),
            ToolSpec(
                name="list_categories",
                title="List Categories",
                description=(
                    "List all categories. Use this tool when you need to see all available categories "
                    "or look up valid values. Returns category names. No filtering needed."
                ),
                params=[],
                annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
                consolidation_group="categories",
                implementation=(
                    'sql = "SELECT name FROM test.categories ORDER BY 1"\n'
                    "results = query_db(sql)\n"
                    "if not results:\n"
                    '    return "No categories found."\n'
                    'return "\\n".join(r["name"] for r in results)'
                ),
            ),
        ],
        db_config=DBConfig(dsn="dbname=test", schema_name="test"),
    )


class TestGenerator:
    def test_generates_server_py(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        server_py = tmp_path / "server.py"
        assert server_py.exists()
        content = server_py.read_text()
        assert "from mcp.server.fastmcp import FastMCP" in content
        assert 'mcp = FastMCP("test-server")' in content

    def test_generates_pyproject(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        pyproject = tmp_path / "pyproject.toml"
        assert pyproject.exists()
        content = pyproject.read_text()
        assert 'name = "test-server"' in content
        assert "psycopg" in content

    def test_generates_tests(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        test_file = tmp_path / "tests" / "test_server.py"
        assert test_file.exists()
        content = test_file.read_text()
        assert "search_items" in content
        assert "list_categories" in content

    def test_all_tools_in_server(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        content = (tmp_path / "server.py").read_text()
        for tool in db_spec.tools:
            assert f"def {tool.name}(" in content

    def test_no_print_in_server(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        content = (tmp_path / "server.py").read_text()
        lines = content.split("\n")
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("print(") and not stripped.startswith("#"):
                pytest.fail(f"print() found at line {i}: {line}")

    def test_logging_to_stderr(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        content = (tmp_path / "server.py").read_text()
        assert "stream=sys.stderr" in content

    def test_parameterized_queries(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        content = (tmp_path / "server.py").read_text()
        assert "query_db" in content
        assert "%s" in content  # parameterized placeholders

    def test_transport_in_entrypoint(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        content = (tmp_path / "server.py").read_text()
        assert 'transport="stdio"' in content

    def test_ruff_clean(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        result = subprocess.run(
            ["ruff", "check", str(tmp_path / "server.py"), "--select", "E,F,W"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"ruff check failed:\n{result.stdout}\n{result.stderr}"

    def test_db_helpers_included(self, db_spec, tmp_path):
        Generator(db_spec, tmp_path).generate()
        content = (tmp_path / "server.py").read_text()
        assert "def get_db_connection()" in content
        assert "def query_db(" in content
        assert "dict_row" in content

    def test_no_db_helpers_without_config(self, tmp_path):
        spec = ServerSpec(
            name="no-db",
            tools=[
                ToolSpec(
                    name="hello",
                    description="Say hello. Use this tool when you want a greeting.",
                    implementation='return "Hello!"',
                ),
            ],
            db_config=None,
            source_type="python_module",
        )
        Generator(spec, tmp_path).generate()
        content = (tmp_path / "server.py").read_text()
        assert "psycopg" not in content
        assert "query_db" not in content


class TestFormatSignature:
    def test_no_params(self):
        tool = ToolSpec(name="t")
        assert Generator._format_signature(tool) == ""

    def test_required_param(self):
        tool = ToolSpec(name="t", params=[ParamSpec(name="q", type="str")])
        assert Generator._format_signature(tool) == "q: str"

    def test_optional_param(self):
        tool = ToolSpec(name="t", params=[ParamSpec(name="limit", type="int", required=False, default=20)])
        assert Generator._format_signature(tool) == "limit: int = 20"

    def test_mixed_params(self):
        tool = ToolSpec(
            name="t",
            params=[
                ParamSpec(name="q", type="str"),
                ParamSpec(name="limit", type="int", required=False, default=20),
            ],
        )
        assert Generator._format_signature(tool) == "q: str, limit: int = 20"

    def test_string_default(self):
        tool = ToolSpec(
            name="t",
            params=[ParamSpec(name="fmt", type="str", required=False, default="concise")],
        )
        assert Generator._format_signature(tool) == 'fmt: str = "concise"'
