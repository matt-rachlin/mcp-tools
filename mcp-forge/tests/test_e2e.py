"""End-to-end tests: generate from research.* schema, validate, and verify."""

import subprocess

import pytest

from mcp_forge.analyzers.database import DatabaseAnalyzer
from mcp_forge.generator.base import Generator
from mcp_forge.optimizer import Optimizer
from mcp_forge.scorer import Scorer
from mcp_forge.validator import Validator


@pytest.mark.integration
@pytest.mark.slow
class TestE2EDatabase:
    """Full pipeline: analyze → optimize → score → generate → validate → ruff."""

    def test_full_pipeline(self, tmp_path):
        # 1. Analyze
        spec = DatabaseAnalyzer(dsn="dbname=m", schema="research").analyze()
        assert len(spec.tools) > 0
        assert len(spec.tools) <= 20

        # 2. Optimize
        spec = Optimizer().optimize(spec)

        # 3. Score
        report = Scorer(threshold=60).score(spec)
        assert report.passed, f"Score {report.overall:.0f} below 60: {report.summary}"
        assert report.overall >= 60

        # 4. Generate
        output = tmp_path / "research-server"
        Generator(spec, output).generate()

        assert (output / "server.py").exists()
        assert (output / "pyproject.toml").exists()
        assert (output / "tests" / "test_server.py").exists()

        # 5. Validate generated code
        validation = Validator().validate(output / "server.py")
        assert validation.passed, f"Validation failed: {[c for c in validation.checks if c.status == 'fail']}"

        # 6. Ruff check
        result = subprocess.run(
            ["ruff", "check", str(output / "server.py"), "--select", "E,F,W"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"ruff check failed:\n{result.stdout}"

    def test_generated_server_has_correct_content(self, tmp_path):
        spec = DatabaseAnalyzer(dsn="dbname=m", schema="research").analyze()
        spec = Optimizer().optimize(spec)

        output = tmp_path / "server"
        Generator(spec, output).generate()
        content = (output / "server.py").read_text()

        # Check key patterns
        assert "from mcp.server.fastmcp import FastMCP" in content
        assert "stream=sys.stderr" in content
        assert 'transport="stdio"' in content
        assert "query_db" in content
        assert "%s" in content  # parameterized queries
        assert "print(" not in content.replace("# print", "")  # no bare prints

        # Check tool functions exist
        assert "def search_findings(" in content
        assert "def get_finding_details(" in content

    def test_tool_quality_scores(self, tmp_path):
        spec = DatabaseAnalyzer(dsn="dbname=m", schema="research").analyze()
        spec = Optimizer().optimize(spec)
        report = Scorer().score(spec)

        # All tools should score at least C
        for ts in report.tool_scores:
            assert ts.total >= 60, f"{ts.name} scored {ts.total} ({ts.grade}): {ts.issues}"

        # Average should be B or better
        assert report.overall >= 75, f"Average {report.overall} is below B grade"
