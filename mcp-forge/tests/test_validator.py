"""Tests for the validator."""

from pathlib import Path

from mcp_forge.validator import Validator

GOOD_SERVER = '''
import logging
import sys
from mcp.server.fastmcp import FastMCP

logging.basicConfig(level=logging.INFO, stream=sys.stderr)
mcp = FastMCP("test")

@mcp.tool()
def search_items(query: str) -> str:
    """Search for items by keyword. Use this tool when you need to find items
    matching a text query. Returns names and descriptions."""
    sql = "SELECT name FROM items WHERE name ILIKE %s"
    return "result"

if __name__ == "__main__":
    mcp.run(transport="stdio")
'''

BAD_SERVER = '''
import logging
from fastmcp import FastMCP

logging.basicConfig(level=logging.INFO)
mcp = FastMCP("test")

@mcp.tool()
def get_data(id: int) -> dict:
    """Gets data."""
    print(f"Getting {id}")
    sql = f"SELECT * FROM items WHERE id = {id}"
    return {"id": id}
'''


class TestValidator:
    def test_good_server_passes(self, tmp_path):
        p = tmp_path / "server.py"
        p.write_text(GOOD_SERVER)
        report = Validator().validate(p)
        assert report.passed
        assert report.score >= 80

    def test_bad_server_fails(self, tmp_path):
        p = tmp_path / "server.py"
        p.write_text(BAD_SERVER)
        report = Validator().validate(p)
        assert not report.passed

    def test_fastmcp_import_check(self, tmp_path):
        p = tmp_path / "server.py"
        p.write_text(GOOD_SERVER)
        report = Validator().validate(p)
        fastmcp_check = next(c for c in report.checks if c.name == "FastMCP import")
        assert fastmcp_check.status == "pass"

    def test_print_detection(self, tmp_path):
        p = tmp_path / "server.py"
        p.write_text(BAD_SERVER)
        report = Validator().validate(p)
        print_check = next(c for c in report.checks if c.name == "No print()")
        assert print_check.status == "fail"

    def test_return_type_check(self, tmp_path):
        p = tmp_path / "server.py"
        p.write_text(BAD_SERVER)
        report = Validator().validate(p)
        return_check = next(c for c in report.checks if c.name == "Return type")
        assert return_check.status == "fail"

    def test_parameterized_query_check(self, tmp_path):
        p = tmp_path / "server.py"
        p.write_text(BAD_SERVER)
        report = Validator().validate(p)
        sql_check = next(c for c in report.checks if c.name == "Parameterized queries")
        assert sql_check.status == "fail"

    def test_validates_real_server(self, tmp_path):
        """Validator passes on a known-good generated server."""
        path = tmp_path / "server.py"
        path.write_text(GOOD_SERVER)
        report = Validator().validate(path)
        assert report.passed
