"""Tests for the CLI."""

from typer.testing import CliRunner

from mcp_forge.cli import _parse_source, app

runner = CliRunner()


class TestParseSource:
    def test_with_schema(self):
        dsn, schema = _parse_source("dbname=m#research")
        assert dsn == "dbname=m"
        assert schema == "research"

    def test_without_schema(self):
        dsn, schema = _parse_source("dbname=m")
        assert dsn == "dbname=m"
        assert schema == "public"

    def test_full_dsn(self):
        dsn, schema = _parse_source("postgresql://user:pass@localhost/mydb#myschema")
        assert dsn == "postgresql://user:pass@localhost/mydb"
        assert schema == "myschema"


class TestCLI:
    def test_help(self):
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "generate" in result.output
        assert "validate" in result.output
        assert "inspect" in result.output

    def test_generate_help(self):
        result = runner.invoke(app, ["generate", "--help"])
        assert result.exit_code == 0
        assert "--output" in result.output
        assert "--name" in result.output
        assert "--max-tools" in result.output

    def test_validate_help(self):
        result = runner.invoke(app, ["validate", "--help"])
        assert result.exit_code == 0
        assert "--min-score" in result.output

    def test_inspect_help(self):
        result = runner.invoke(app, ["inspect", "--help"])
        assert result.exit_code == 0
        assert "--max-tools" in result.output

    def test_validate_missing_file(self):
        result = runner.invoke(app, ["validate", "/tmp/nonexistent_server.py"])
        assert result.exit_code == 1
