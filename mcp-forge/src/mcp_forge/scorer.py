"""Quality scorer for MCP tool specifications.

Scores tools 0-100 based on 7 criteria derived from Anthropic's tool design principles.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, computed_field

from mcp_forge.ir import ServerSpec, ToolSpec

TRIGGER_PHRASES = [
    "use this tool",
    "use this when",
    "use this to",
    "when you need",
    "helpful for",
    "helpful when",
]


class ToolScore(BaseModel):
    """Quality score for a single tool."""

    name: str
    total: float = 0.0
    breakdown: dict[str, float] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)

    @computed_field
    @property
    def grade(self) -> str:
        if self.total >= 90:
            return "A"
        if self.total >= 75:
            return "B"
        if self.total >= 60:
            return "C"
        if self.total >= 40:
            return "D"
        return "F"


class ScoreReport(BaseModel):
    """Quality report for all tools in a server."""

    tool_scores: list[ToolScore] = Field(default_factory=list)
    threshold: int = 60

    @computed_field
    @property
    def overall(self) -> float:
        if not self.tool_scores:
            return 0.0
        return sum(s.total for s in self.tool_scores) / len(self.tool_scores)

    @computed_field
    @property
    def passed(self) -> bool:
        return self.overall >= self.threshold

    @computed_field
    @property
    def summary(self) -> str:
        if not self.tool_scores:
            return "No tools to score"
        grades = [s.grade for s in self.tool_scores]
        return (
            f"{len(self.tool_scores)} tools, avg score {self.overall:.0f} "
            f"({grades.count('A')}A {grades.count('B')}B {grades.count('C')}C "
            f"{grades.count('D')}D {grades.count('F')}F)"
        )


class Scorer:
    """Score MCP tool specifications against Anthropic quality standards."""

    def __init__(self, threshold: int = 60):
        self.threshold = threshold

    def score(self, spec: ServerSpec) -> ScoreReport:
        tool_scores = [self.score_tool(t) for t in spec.tools]
        return ScoreReport(tool_scores=tool_scores, threshold=self.threshold)

    def score_tool(self, tool: ToolSpec) -> ToolScore:
        breakdown: dict[str, float] = {}
        issues: list[str] = []

        # 1. Description word count (15 pts)
        word_count = len(tool.description.split())
        if word_count >= 50:
            breakdown["description_length"] = 15.0
        elif word_count >= 30:
            breakdown["description_length"] = 10.0
        elif word_count >= 15:
            breakdown["description_length"] = 5.0
        else:
            breakdown["description_length"] = 0.0
            issues.append(f"Description is only {word_count} words (need 50+)")

        # 2. Trigger phrase (15 pts)
        desc_lower = tool.description.lower()
        has_trigger = any(phrase in desc_lower for phrase in TRIGGER_PHRASES)
        if has_trigger:
            breakdown["trigger_phrase"] = 15.0
        else:
            breakdown["trigger_phrase"] = 0.0
            issues.append('Description lacks trigger phrase ("Use this tool when...")')

        # 3. Parameter documentation (15 pts)
        if not tool.params:
            breakdown["param_docs"] = 15.0  # No params = nothing to document
        else:
            documented = sum(1 for p in tool.params if p.description)
            ratio = documented / len(tool.params)
            breakdown["param_docs"] = round(15.0 * ratio, 1)
            if ratio < 1.0:
                undoc = [p.name for p in tool.params if not p.description]
                issues.append(f"Undocumented params: {', '.join(undoc)}")

        # 4. Annotations set (10 pts)
        ann_score = 0.0
        if tool.annotations.read_only_hint is not None:
            ann_score += 5.0
        if tool.annotations.idempotent_hint is not None:
            ann_score += 5.0
        breakdown["annotations"] = ann_score
        if ann_score < 10.0:
            issues.append("Missing annotations (read_only_hint, idempotent_hint)")

        # 5. Error guidance (15 pts)
        if tool.error_guidance:
            breakdown["error_guidance"] = 15.0
        else:
            breakdown["error_guidance"] = 0.0
            issues.append("No error guidance defined")

        # 6. Security rules (15 pts)
        sec_score = 0.0
        if tool.security.parameterized_queries:
            sec_score += 10.0
        if tool.security.input_validation:
            sec_score += 5.0
        breakdown["security"] = sec_score
        if sec_score < 15.0:
            issues.append("Missing input validation rules")

        # 7. Response format (15 pts)
        if tool.response_format_support:
            has_rf_param = any(p.name == "response_format" for p in tool.params)
            breakdown["response_format"] = 15.0 if has_rf_param else 10.0
        else:
            # Not all tools need response_format — give partial credit
            breakdown["response_format"] = 8.0

        total = sum(breakdown.values())
        return ToolScore(name=tool.name, total=round(total, 1), breakdown=breakdown, issues=issues)
