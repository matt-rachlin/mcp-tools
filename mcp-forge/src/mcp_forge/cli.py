"""MCP Forge CLI — generate, validate, and inspect MCP servers."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(
    name="mcp-forge",
    help="Generate production-ready MCP servers from databases, Python modules, and more.",
    no_args_is_help=True,
)
console = Console(stderr=True)


def _parse_source(source: str) -> tuple[str, str]:
    """Parse 'dsn#schema' format. Returns (dsn, schema)."""
    if "#" in source:
        dsn, schema = source.rsplit("#", 1)
        return dsn, schema
    return source, "public"


@app.command()
def generate(
    source: str = typer.Argument(..., help='Source DSN, e.g. "dbname=m#research" for PostgreSQL'),
    output: Path = typer.Option(Path("./output"), "--output", "-o", help="Output directory"),
    name: str = typer.Option("", "--name", "-n", help="Server name (auto-derived if empty)"),
    max_tools: int = typer.Option(20, "--max-tools", help="Maximum tools to generate"),
    transport: str = typer.Option("stdio", "--transport", "-t", help="Transport: stdio or sse"),
    no_optimize: bool = typer.Option(False, "--no-optimize", help="Skip optimizer passes"),
    score_threshold: int = typer.Option(60, "--score-threshold", help="Minimum quality score"),
) -> None:
    """Generate an MCP server from a data source."""
    from mcp_forge.analyzers.database import DatabaseAnalyzer
    from mcp_forge.generator.base import Generator
    from mcp_forge.optimizer import Optimizer
    from mcp_forge.scorer import Scorer

    dsn, schema = _parse_source(source)
    server_name = name or f"{schema}-db"

    console.print(f"[bold]Analyzing[/bold] {dsn} schema={schema}")
    analyzer = DatabaseAnalyzer(dsn=dsn, schema=schema, server_name=server_name, max_tools=max_tools)
    spec = analyzer.analyze()
    spec.transport = transport
    console.print(f"  Found {len(spec.tools)} tools")

    if not no_optimize:
        console.print("[bold]Optimizing[/bold]")
        spec = Optimizer().optimize(spec)

    report = Scorer(threshold=score_threshold).score(spec)
    _display_score_report(report)

    if report.overall < score_threshold:
        console.print(f"[yellow]Warning: Score {report.overall:.0f} below threshold {score_threshold}[/yellow]")

    console.print(f"[bold]Generating[/bold] → {output}")
    Generator(spec, output).generate()
    console.print(f"[green]Done![/green] Generated {len(spec.tools)} tools at {output}/server.py")
    console.print(f"\nRun: [bold]uv run {output}/server.py[/bold]")
    console.print(f"Add to Claude Code: [bold]claude mcp add {server_name} -- uv run {output}/server.py[/bold]")


@app.command()
def validate(
    path: Path = typer.Argument(..., help="Path to server.py to validate"),
    min_score: int = typer.Option(60, "--min-score", help="Minimum passing score"),
) -> None:
    """Validate an MCP server against Anthropic's tool design principles."""
    from mcp_forge.validator import Validator

    if not path.exists():
        console.print(f"[red]File not found: {path}[/red]")
        raise typer.Exit(1)

    report = Validator().validate(path)
    _display_validation_report(report)

    if not report.passed:
        raise typer.Exit(1)


@app.command()
def inspect(
    source: str = typer.Argument(..., help='Source to inspect, e.g. "dbname=m#research"'),
    max_tools: int = typer.Option(20, "--max-tools", help="Maximum tools to show"),
) -> None:
    """Inspect a source and show what tools would be generated (dry run)."""
    from mcp_forge.analyzers.database import DatabaseAnalyzer
    from mcp_forge.scorer import Scorer

    dsn, schema = _parse_source(source)
    spec = DatabaseAnalyzer(dsn=dsn, schema=schema, max_tools=max_tools).analyze()

    table = Table(title=f"Tools for {schema} schema ({len(spec.tools)} tools)")
    table.add_column("Tool", style="cyan")
    table.add_column("Type", style="green")
    table.add_column("Table", style="dim")
    table.add_column("Params", style="dim")

    for tool in spec.tools:
        tool_type = tool.name.split("_")[0]
        params = ", ".join(p.name for p in tool.params)
        table.add_row(tool.name, tool_type, tool.source_table or "", params)

    console.print(table)

    report = Scorer().score(spec)
    console.print(f"\nAverage score: {report.overall:.0f}/100 — {report.summary}")


def _display_score_report(report) -> None:
    table = Table(title="Quality Scores")
    table.add_column("Tool", style="cyan")
    table.add_column("Score", justify="right")
    table.add_column("Grade", justify="center")
    table.add_column("Issues", style="dim")

    for ts in report.tool_scores:
        grade_style = "green" if ts.grade in ("A", "B") else "yellow" if ts.grade == "C" else "red"
        table.add_row(
            ts.name,
            f"{ts.total:.0f}",
            f"[{grade_style}]{ts.grade}[/{grade_style}]",
            "; ".join(ts.issues[:2]) if ts.issues else "",
        )

    console.print(table)
    console.print(f"Overall: {report.overall:.0f}/100 — {report.summary}")


def _display_validation_report(report) -> None:
    for check in report.checks:
        if check.status == "pass":
            icon = "[green]PASS[/green]"
        elif check.status == "warn":
            icon = "[yellow]WARN[/yellow]"
        else:
            icon = "[red]FAIL[/red]"
        console.print(f"  {icon} {check.name}: {check.message}")

    status = "[green]PASSED[/green]" if report.passed else "[red]FAILED[/red]"
    console.print(f"\nResult: {status} ({report.score}% checks passed)")
