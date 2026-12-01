"""Tests for the quality scorer."""

from mcp_forge.ir import ParamSpec, ToolAnnotations, ToolSecuritySpec, ToolSpec, ValidationRule
from mcp_forge.scorer import Scorer


class TestToolScoring:
    def test_well_formed_tool_scores_high(self, sample_tool):
        scorer = Scorer()
        ts = scorer.score_tool(sample_tool)
        assert ts.total >= 80, f"Well-formed tool scored {ts.total}: {ts.issues}"
        assert ts.grade in ("A", "B")

    def test_bare_tool_scores_low(self, minimal_tool):
        scorer = Scorer()
        ts = scorer.score_tool(minimal_tool)
        assert ts.total < 50, f"Bare tool scored {ts.total}"
        assert ts.grade in ("D", "F")
        assert len(ts.issues) > 0

    def test_description_length_criterion(self):
        short = ToolSpec(name="t", description="Short.")
        scorer = Scorer()
        ts = scorer.score_tool(short)
        assert ts.breakdown["description_length"] == 0.0

        long_desc = " ".join(["word"] * 50)
        long_tool = ToolSpec(name="t", description=long_desc)
        ts2 = scorer.score_tool(long_tool)
        assert ts2.breakdown["description_length"] == 15.0

    def test_trigger_phrase_criterion(self):
        with_trigger = ToolSpec(name="t", description="Use this tool when you need data.")
        without = ToolSpec(name="t", description="Gets data from the database.")
        scorer = Scorer()
        assert scorer.score_tool(with_trigger).breakdown["trigger_phrase"] == 15.0
        assert scorer.score_tool(without).breakdown["trigger_phrase"] == 0.0

    def test_param_docs_criterion(self):
        documented = ToolSpec(
            name="t",
            params=[ParamSpec(name="q", type="str", description="The query")],
        )
        undocumented = ToolSpec(
            name="t",
            params=[ParamSpec(name="q", type="str")],
        )
        scorer = Scorer()
        assert scorer.score_tool(documented).breakdown["param_docs"] == 15.0
        assert scorer.score_tool(undocumented).breakdown["param_docs"] == 0.0

    def test_no_params_gets_full_marks(self):
        no_params = ToolSpec(name="t")
        scorer = Scorer()
        assert scorer.score_tool(no_params).breakdown["param_docs"] == 15.0

    def test_annotations_criterion(self):
        full = ToolSpec(
            name="t",
            annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
        )
        partial = ToolSpec(
            name="t",
            annotations=ToolAnnotations(read_only_hint=True),
        )
        none = ToolSpec(name="t")
        scorer = Scorer()
        assert scorer.score_tool(full).breakdown["annotations"] == 10.0
        assert scorer.score_tool(partial).breakdown["annotations"] == 5.0
        assert scorer.score_tool(none).breakdown["annotations"] == 0.0

    def test_error_guidance_criterion(self):
        with_guidance = ToolSpec(name="t", error_guidance={"not_found": "Try searching."})
        without = ToolSpec(name="t")
        scorer = Scorer()
        assert scorer.score_tool(with_guidance).breakdown["error_guidance"] == 15.0
        assert scorer.score_tool(without).breakdown["error_guidance"] == 0.0

    def test_security_criterion(self):
        secure = ToolSpec(
            name="t",
            security=ToolSecuritySpec(
                parameterized_queries=True,
                input_validation=[ValidationRule(param="limit", rule="max", value=100)],
            ),
        )
        scorer = Scorer()
        assert scorer.score_tool(secure).breakdown["security"] == 15.0


class TestScoreReport:
    def test_overall_average(self, sample_tool, minimal_tool):
        from mcp_forge.ir import ServerSpec

        spec = ServerSpec(name="test", tools=[sample_tool, minimal_tool])
        scorer = Scorer()
        report = scorer.score(spec)
        assert report.overall == (report.tool_scores[0].total + report.tool_scores[1].total) / 2

    def test_threshold(self, sample_tool):
        from mcp_forge.ir import ServerSpec

        spec = ServerSpec(name="test", tools=[sample_tool])
        scorer = Scorer(threshold=60)
        report = scorer.score(spec)
        assert report.passed is True

    def test_summary_format(self, sample_tool):
        from mcp_forge.ir import ServerSpec

        spec = ServerSpec(name="test", tools=[sample_tool])
        report = Scorer().score(spec)
        assert "1 tools" in report.summary
        assert "avg score" in report.summary

    def test_empty_spec(self):
        from mcp_forge.ir import ServerSpec

        spec = ServerSpec(name="test")
        report = Scorer().score(spec)
        assert report.overall == 0.0
        assert report.summary == "No tools to score"
