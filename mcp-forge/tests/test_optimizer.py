"""Tests for the optimizer pipeline."""

from mcp_forge.ir import ParamSpec, ServerSpec, ToolSecuritySpec, ToolSpec, ValidationRule
from mcp_forge.optimizer import Optimizer


def _make_spec(tools: list[ToolSpec]) -> ServerSpec:
    return ServerSpec(name="test", tools=tools)


class TestConsolidate:
    def test_removes_by_id_when_details_exists(self):
        tools = [
            ToolSpec(name="get_finding_by_id", consolidation_group="findings"),
            ToolSpec(name="get_finding_details", consolidation_group="findings"),
        ]
        opt = Optimizer(passes=["consolidate"])
        result = opt.optimize(_make_spec(tools))
        names = [t.name for t in result.tools]
        assert "get_finding_details" in names
        assert "get_finding_by_id" not in names

    def test_preserves_independent_tools(self):
        tools = [
            ToolSpec(name="search_findings", consolidation_group="findings"),
            ToolSpec(name="search_questions", consolidation_group="questions"),
        ]
        opt = Optimizer(passes=["consolidate"])
        result = opt.optimize(_make_spec(tools))
        assert len(result.tools) == 2


class TestEnhanceDescriptions:
    def test_adds_trigger_phrase(self):
        tools = [
            ToolSpec(
                name="search_findings",
                description="Searches findings in the database by keyword.",
                source_table="findings",
            )
        ]
        opt = Optimizer(passes=["enhance_descriptions"])
        result = opt.optimize(_make_spec(tools))
        desc = result.tools[0].description.lower()
        assert "use this tool when" in desc or "when you need" in desc

    def test_preserves_existing_trigger(self):
        original = "Use this tool when you need to search findings. More details here about how it works."
        tools = [ToolSpec(name="search_findings", description=original)]
        opt = Optimizer(passes=["enhance_descriptions"])
        result = opt.optimize(_make_spec(tools))
        assert result.tools[0].description.startswith("Use this tool when")

    def test_pads_short_descriptions(self):
        tools = [
            ToolSpec(
                name="search_findings",
                description="Use this tool when searching findings.",
                source_table="findings",
                params=[ParamSpec(name="query", type="str", description="Search terms")],
                error_guidance={"no_results": "Try again"},
                security=ToolSecuritySpec(
                    input_validation=[
                        ValidationRule(param="limit", rule="max", value=100),
                    ]
                ),
            )
        ]
        opt = Optimizer(passes=["enhance_descriptions"])
        result = opt.optimize(_make_spec(tools))
        words = result.tools[0].description.split()
        assert len(words) >= 15  # Should have been padded


class TestSemanticIds:
    def test_enriches_bare_id_description(self):
        tools = [
            ToolSpec(
                name="get_finding_details",
                source_table="findings",
                params=[ParamSpec(name="id", type="int")],
            )
        ]
        opt = Optimizer(passes=["semantic_ids"])
        result = opt.optimize(_make_spec(tools))
        # Should NOT rename (implementation references 'id')
        assert result.tools[0].params[0].name == "id"
        # Should enrich description
        assert "finding" in result.tools[0].params[0].description

    def test_adds_cross_reference(self):
        tools = [
            ToolSpec(
                name="get_finding_details",
                source_table="findings",
                params=[ParamSpec(name="id", type="int", description="The finding ID")],
            )
        ]
        opt = Optimizer(passes=["semantic_ids"])
        result = opt.optimize(_make_spec(tools))
        assert "search_findings" in result.tools[0].params[0].description


class TestResponseFormat:
    def test_adds_response_format_param(self):
        tools = [
            ToolSpec(
                name="search_findings",
                response_format_support=True,
                params=[ParamSpec(name="query", type="str")],
            )
        ]
        opt = Optimizer(passes=["response_format"])
        result = opt.optimize(_make_spec(tools))
        param_names = [p.name for p in result.tools[0].params]
        assert "response_format" in param_names

    def test_skips_if_already_present(self):
        tools = [
            ToolSpec(
                name="search_findings",
                response_format_support=True,
                params=[
                    ParamSpec(name="query", type="str"),
                    ParamSpec(name="response_format", type="str", enum=["concise", "detailed"]),
                ],
            )
        ]
        opt = Optimizer(passes=["response_format"])
        result = opt.optimize(_make_spec(tools))
        rf_params = [p for p in result.tools[0].params if p.name == "response_format"]
        assert len(rf_params) == 1

    def test_skips_non_variable_tools(self):
        tools = [
            ToolSpec(
                name="get_finding_details",
                response_format_support=False,
                params=[ParamSpec(name="id", type="int")],
            )
        ]
        opt = Optimizer(passes=["response_format"])
        result = opt.optimize(_make_spec(tools))
        param_names = [p.name for p in result.tools[0].params]
        assert "response_format" not in param_names


class TestSecurityHarden:
    def test_adds_limit_validation(self):
        tools = [
            ToolSpec(
                name="search_findings",
                params=[ParamSpec(name="limit", type="int", default=20)],
            )
        ]
        opt = Optimizer(passes=["security_harden"])
        result = opt.optimize(_make_spec(tools))
        rules = result.tools[0].security.input_validation
        assert any(r.param == "limit" and r.rule == "max" for r in rules)

    def test_adds_error_guidance(self):
        tools = [ToolSpec(name="search_findings")]
        opt = Optimizer(passes=["security_harden"])
        result = opt.optimize(_make_spec(tools))
        assert "no_results" in result.tools[0].error_guidance

    def test_preserves_existing_guidance(self):
        tools = [
            ToolSpec(
                name="search_findings",
                error_guidance={"custom": "Custom message"},
            )
        ]
        opt = Optimizer(passes=["security_harden"])
        result = opt.optimize(_make_spec(tools))
        assert "custom" in result.tools[0].error_guidance
        assert "no_results" not in result.tools[0].error_guidance


class TestFullPipeline:
    def test_all_passes_run(self, sample_tool, sample_server):
        opt = Optimizer()
        result = opt.optimize(sample_server)
        assert isinstance(result, ServerSpec)
        assert len(result.tools) == 1
        # Should have response_format param added
        param_names = [p.name for p in result.tools[0].params]
        assert "response_format" in param_names

    def test_does_not_mutate_input(self, sample_server):
        original_tools = len(sample_server.tools)
        original_params = len(sample_server.tools[0].params)
        opt = Optimizer()
        opt.optimize(sample_server)
        assert len(sample_server.tools) == original_tools
        assert len(sample_server.tools[0].params) == original_params
