# MCP Forge — Project Context

## What This Is

CLI tool that generates production-ready MCP servers from databases. Introspects PostgreSQL schemas, generates task-level tools following Anthropic's design principles, scores quality 0-100, and outputs standalone server code.

## Status

**v0.1.0 (MVP)** — DatabaseAnalyzer working. 94 tests, 0.56s.

Generates 20 tools from `research.*` schema scoring 91/100 avg (7A, 13B). Live-tested via MCP stdio protocol.

## Architecture

```
Source → Analyzer → IR (ServerSpec) → Optimizer → Scorer → Generator → [server.py + tests/]
```

## Source Layout

```
src/mcp_forge/
  ir.py                    # IR: ToolSpec, ServerSpec, TableInfo, ParamSpec, etc.
  cli.py                   # typer CLI: generate, validate, inspect
  optimizer.py             # 6-pass pipeline (consolidate, descriptions, semantic IDs, response_format, security, score)
  scorer.py                # 7-criteria quality scoring (0-100, A-F grades)
  validator.py             # Lint existing servers (7 checks)
  analyzers/
    base.py                # BaseAnalyzer ABC
    database.py            # PostgreSQL introspection → task-level tools
  generator/
    base.py                # Jinja2 renderer
    templates/
      server.py.j2         # Generated MCP server
      pyproject.toml.j2    # Generated project config
      test_server.py.j2    # Generated test suite
tests/
  conftest.py              # Shared fixtures (sample_tool, sample_server)
  test_ir.py               # 16 tests
  test_database_analyzer.py # 16 tests (integration: needs live DB)
  test_optimizer.py        # 13 tests
  test_scorer.py           # 13 tests
  test_generator.py        # 16 tests
  test_cli.py              # 8 tests
  test_validator.py        # 7 tests
  test_e2e.py              # 3 tests (integration: full pipeline)
```

## CLI Usage

```bash
mcp-forge generate "dbname=m#research" -o ./output -n research-server
mcp-forge validate ./some-server/server.py
mcp-forge inspect "dbname=m#research"
```

Source format: `dsn#schema` (schema defaults to `public`).

## Key Design Decisions

- **SDK**: `mcp[cli]>=1.26.0` — `from mcp.server.fastmcp import FastMCP`
- **CLI**: typer (not click)
- **Generated servers**: standalone single-file `server.py`, no shared lib deps
- **DB driver**: psycopg v3 with `dict_row` (not v2)
- **Implementation strings**: analyzer generates complete Python function bodies, template emits them via `indent(4, first=true)`
- **FTS detection**: regex on `pg_indexes` GIN index definitions, columns prefixed with `t.` for JOIN safety
- **FK joins**: `_guess_name_col()` introspects actual foreign table columns (not hardcoded)
- **Param naming**: optimizer does NOT rename params (implementation body references them by name)

## Optimizer Pipeline (6 passes)

1. **Consolidate** — drop `*_by_id` when `*_details` exists in same group
2. **Enhance descriptions** — add trigger phrases, pad to 50+ words
3. **Semantic IDs** — enrich ID param descriptions with cross-references
4. **Response format** — add `response_format` enum to variable-length tools
5. **Security harden** — add limit validation (max 100), error guidance
6. **Score** — run scorer, log warnings per tool

## Scorer (7 criteria, 100 pts)

| Criterion | Points |
|-----------|--------|
| Description length ≥50 words | 15 |
| Trigger phrase present | 15 |
| All params documented | 15 |
| Annotations set | 10 |
| Error guidance | 15 |
| Security rules | 15 |
| Response format support | 15 |

Grades: A (90+), B (75-89), C (60-74), D (40-59), F (<40). Threshold: 60.

## Test DB

PostgreSQL `m` database, schema `research`: 13 tables, 2 views, 42 indexes (5 GIN FTS). 189 findings, 319 evidence links.

## Running Tests

```bash
cd projects/ai/mcp-forge
uv run pytest tests/ -v                    # all 94 tests
uv run pytest tests/ -m "not integration"  # unit only (no DB needed)
just forge-test                            # workspace recipe
just forge-e2e                             # full E2E
```

## Next Steps (Phase 2)

- [ ] OpenAPIAnalyzer
- [ ] CLIAnalyzer (click/typer/argparse)
- [ ] `--enhance` flag (LLM-powered description rewriting)
- [ ] `forge install` (updates `.mcp.json`)
- [ ] SQLite support in DatabaseAnalyzer
- [ ] PythonModuleAnalyzer
