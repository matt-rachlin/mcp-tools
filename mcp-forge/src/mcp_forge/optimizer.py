"""Optimizer pipeline — transforms a ServerSpec to follow Anthropic tool design principles.

Runs 6 passes:
1. Consolidate — merge redundant tools
2. Enhance descriptions — ensure 50+ words with trigger phrases
3. Semantic IDs — improve parameter naming and references
4. Response format — add response_format param to variable-length tools
5. Security harden — add validation rules and error guidance
6. Score — evaluate quality (read-only pass, logs warnings)
"""

from __future__ import annotations

import logging

from mcp_forge.ir import ParamSpec, ServerSpec, ToolSpec, ValidationRule
from mcp_forge.scorer import Scorer

logger = logging.getLogger(__name__)

TRIGGER_PHRASES = ["use this tool when", "use this when", "use this to", "when you need"]


class Optimizer:
    """Apply Anthropic tool design principles to a ServerSpec."""

    def __init__(self, passes: list[str] | None = None):
        self.passes = passes or [
            "consolidate",
            "enhance_descriptions",
            "semantic_ids",
            "response_format",
            "security_harden",
            "score",
        ]

    def optimize(self, spec: ServerSpec) -> ServerSpec:
        spec = spec.model_copy(deep=True)
        for pass_name in self.passes:
            method = getattr(self, f"_pass_{pass_name}", None)
            if method:
                spec = method(spec)
        return spec

    def _pass_consolidate(self, spec: ServerSpec) -> ServerSpec:
        """Merge redundant tools within the same consolidation group."""
        seen_groups: dict[str, list[ToolSpec]] = {}
        for tool in spec.tools:
            group = tool.consolidation_group or tool.name
            seen_groups.setdefault(group, []).append(tool)

        merged: list[ToolSpec] = []
        for group_tools in seen_groups.values():
            # If there's a get_X_by_id AND get_X_details, drop the by_id
            names = {t.name for t in group_tools}
            for tool in group_tools:
                if tool.name.endswith("_by_id") and any(n.endswith("_details") for n in names):
                    continue
                merged.append(tool)

        spec.tools = merged
        return spec

    def _pass_enhance_descriptions(self, spec: ServerSpec) -> ServerSpec:
        """Ensure all descriptions are 50+ words with trigger phrases."""
        for tool in spec.tools:
            words = tool.description.split()
            desc_lower = tool.description.lower()

            # Add trigger phrase if missing
            has_trigger = any(p in desc_lower for p in TRIGGER_PHRASES)
            if not has_trigger and tool.description:
                entity = tool.source_table or tool.consolidation_group or "records"
                trigger = f"Use this tool when you need to work with {entity}. "
                tool.description = trigger + tool.description

            # Pad short descriptions
            words = tool.description.split()
            if len(words) < 50:
                padding_parts = []
                if tool.params:
                    param_names = ", ".join(p.name for p in tool.params)
                    padding_parts.append(f"Accepts parameters: {param_names}.")
                if tool.error_guidance:
                    padding_parts.append("Returns helpful error messages when no results are found.")
                if tool.security.input_validation:
                    padding_parts.append("Input values are validated before processing.")
                if padding_parts and len(words) < 50:
                    tool.description += " " + " ".join(padding_parts)

        return spec

    def _pass_semantic_ids(self, spec: ServerSpec) -> ServerSpec:
        """Improve parameter descriptions to reference semantic names instead of raw IDs.

        Note: We do NOT rename params because the implementation body references them by name.
        """
        for tool in spec.tools:
            for param in tool.params:
                # Enrich descriptions for ID params
                if param.name == "id" and tool.source_table:
                    singular = tool.source_table.rstrip("s")
                    if not param.description:
                        param.description = f"The unique identifier of the {singular}"

                # Add cross-references to search tools (if description stays short)
                if param.name.endswith("_id") or param.name == "id":
                    table = tool.source_table or ""
                    if table:
                        suffix = f" (find IDs using search_{table})"
                        max_len = 110 - len(param.name) - 2
                        if f"search_{table}" not in param.description and len(param.description + suffix) < max_len:
                            param.description += suffix

        return spec

    def _pass_response_format(self, spec: ServerSpec) -> ServerSpec:
        """Add response_format parameter to tools with variable-length output."""
        for tool in spec.tools:
            if not tool.response_format_support:
                continue
            has_rf = any(p.name == "response_format" for p in tool.params)
            if has_rf:
                continue
            tool.params.append(
                ParamSpec(
                    name="response_format",
                    type="str",
                    description='Output format: "concise" returns key fields only, "detailed" returns all fields',
                    required=False,
                    default="concise",
                    enum=["concise", "detailed"],
                )
            )

        return spec

    def _pass_security_harden(self, spec: ServerSpec) -> ServerSpec:
        """Add validation rules and error guidance."""
        for tool in spec.tools:
            # Add limit validation if not present
            for param in tool.params:
                if param.name == "limit":
                    has_max = any(r.param == "limit" and r.rule == "max" for r in tool.security.input_validation)
                    if not has_max:
                        tool.security.input_validation.append(
                            ValidationRule(
                                param="limit",
                                rule="max",
                                value=100,
                                error_message="Limit cannot exceed 100. Try narrowing your search query instead.",
                            )
                        )

            # Add generic error guidance if empty
            if not tool.error_guidance:
                if tool.name.startswith("search_"):
                    tool.error_guidance["no_results"] = (
                        "No results matched your query. Try broader or different search terms."
                    )
                elif tool.name.startswith("get_"):
                    tool.error_guidance["not_found"] = "Record not found. Verify the ID is correct."

        return spec

    def _pass_score(self, spec: ServerSpec) -> ServerSpec:
        """Score all tools and log warnings. Does not modify the spec."""
        report = Scorer().score(spec)
        for ts in report.tool_scores:
            if ts.total < 60:
                logger.warning("Tool %s scored %s (%s): %s", ts.name, ts.total, ts.grade, "; ".join(ts.issues))
            else:
                logger.info("Tool %s scored %s (%s)", ts.name, ts.total, ts.grade)
        logger.info("Overall score: %.0f — %s", report.overall, report.summary)
        return spec
