"""Validator — lint existing MCP servers against Anthropic tool design principles."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, computed_field


class Check(BaseModel):
    """A single validation check result."""

    name: str
    status: str  # "pass" | "warn" | "fail"
    message: str


class ValidationReport(BaseModel):
    """Validation results for an MCP server."""

    checks: list[Check]

    @computed_field
    @property
    def passed(self) -> bool:
        return not any(c.status == "fail" for c in self.checks)

    @computed_field
    @property
    def score(self) -> int:
        if not self.checks:
            return 100
        passed = sum(1 for c in self.checks if c.status == "pass")
        return int(100 * passed / len(self.checks))


class Validator:
    """Validate MCP server source code against best practices."""

    def validate(self, path: Path) -> ValidationReport:
        source = path.read_text()
        checks = [
            self._check_fastmcp_import(source),
            self._check_stderr_logging(source),
            self._check_no_print(source),
            self._check_return_str(source),
            self._check_description_quality(source),
            self._check_parameterized_queries(source),
            self._check_transport(source),
        ]
        return ValidationReport(checks=checks)

    def _check_fastmcp_import(self, source: str) -> Check:
        if "from mcp.server.fastmcp import FastMCP" in source:
            return Check(name="FastMCP import", status="pass", message="Uses correct FastMCP import")
        if "from fastmcp import FastMCP" in source:
            return Check(
                name="FastMCP import",
                status="warn",
                message="Uses standalone fastmcp package (prefer mcp.server.fastmcp)",
            )
        return Check(name="FastMCP import", status="fail", message="Missing FastMCP import")

    def _check_stderr_logging(self, source: str) -> Check:
        if "sys.stderr" in source or "stream=sys.stderr" in source:
            return Check(name="Logging to stderr", status="pass", message="Logging correctly configured to stderr")
        if "logging.basicConfig" in source:
            return Check(name="Logging to stderr", status="warn", message="Logging configured but may not use stderr")
        return Check(name="Logging to stderr", status="fail", message="No logging to stderr (stdout = JSON-RPC)")

    def _check_no_print(self, source: str) -> Check:
        lines = source.split("\n")
        print_lines = []
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("print(") and not stripped.startswith("#"):
                print_lines.append(i)
        if print_lines:
            return Check(
                name="No print()",
                status="fail",
                message=f"print() found at lines {print_lines[:3]} — use logger instead (stdout = JSON-RPC)",
            )
        return Check(name="No print()", status="pass", message="No bare print() calls")

    def _check_return_str(self, source: str) -> Check:
        tool_funcs = re.findall(r"@mcp\.tool\(\)\s*\ndef\s+\w+\([^)]*\)\s*->\s*(\w+):", source)
        if not tool_funcs:
            return Check(name="Return type", status="warn", message="No @mcp.tool() functions found")
        non_str = [t for t in tool_funcs if t != "str"]
        if non_str:
            return Check(
                name="Return type",
                status="fail",
                message=f"Tools should return str, found: {', '.join(non_str)}",
            )
        return Check(name="Return type", status="pass", message=f"All {len(tool_funcs)} tools return str")

    def _check_description_quality(self, source: str) -> Check:
        # Extract docstrings from @mcp.tool() functions
        pattern = r'@mcp\.tool\(\)\s*\ndef\s+(\w+)\([^)]*\)[^:]*:\s*"""(.*?)"""'
        matches = re.findall(pattern, source, re.DOTALL)
        if not matches:
            return Check(name="Description quality", status="warn", message="No tool docstrings found")

        short = []
        for name, doc in matches:
            words = doc.split()
            if len(words) < 20:
                short.append(name)

        if short:
            return Check(
                name="Description quality",
                status="warn",
                message=f"Short descriptions (<20 words): {', '.join(short)}",
            )
        return Check(
            name="Description quality", status="pass", message=f"All {len(matches)} tool descriptions are adequate"
        )

    def _check_parameterized_queries(self, source: str) -> Check:
        # Check for f-string SQL patterns regardless of imports
        fstring_sql = re.findall(r'f"[^"]*(?:SELECT|INSERT|UPDATE|DELETE)[^"]*\{', source, re.IGNORECASE)
        fstring_sql += re.findall(r"f'[^']*(?:SELECT|INSERT|UPDATE|DELETE)[^']*\{", source, re.IGNORECASE)
        if fstring_sql:
            return Check(
                name="Parameterized queries",
                status="fail",
                message="f-string SQL detected — use parameterized queries (%s) to prevent injection",
            )

        if "%s" in source or "%(name)s" in source:
            return Check(name="Parameterized queries", status="pass", message="Uses parameterized queries")

        return Check(
            name="Parameterized queries",
            status="warn",
            message="Database code found but no parameterized queries detected",
        )

    def _check_transport(self, source: str) -> Check:
        if 'transport="stdio"' in source or "transport='stdio'" in source:
            return Check(name="Transport", status="pass", message="stdio transport configured")
        if "transport=" in source:
            return Check(name="Transport", status="pass", message="Transport explicitly configured")
        return Check(name="Transport", status="warn", message="No explicit transport configuration found")
