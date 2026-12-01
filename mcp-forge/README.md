# mcp-forge

> Generate production-ready MCP servers from PostgreSQL schemas.

The [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) is an open standard for connecting LLMs to external data and tools. Hand-writing MCP servers for an existing database is repetitive: every table needs introspection, every query needs parameterization, every tool needs a well-written description so the model knows when to call it.

`mcp-forge` automates the whole pipeline. Point it at a live PostgreSQL database and it introspects the schema, generates task-level tools (not just CRUD), runs them through a 6-pass optimizer (consolidation, description enhancement, semantic ID enrichment, response-format handling, security hardening), and emits a standalone single-file `server.py` plus a generated test suite.

Every generated tool is graded by a 7-criterion quality scorer (description length, trigger phrases, parameter docs, annotations, error guidance, security rules, response formats) and rejected if it falls below a configurable threshold. The project itself is covered by **94 tests** running in under a second, including end-to-end integration tests against a live PostgreSQL instance.

## Quick start

```bash
uv tool install mcp-forge
# or: pip install mcp-forge

mcp-forge generate "dbname=mydb#public" -o ./my-mcp-server -n my-server
```

Source format: `dsn#schema` (schema defaults to `public`).

Other commands:

```bash
mcp-forge inspect "dbname=mydb#public"           # show what would be generated
mcp-forge validate ./some-server/server.py       # lint an existing MCP server
```

## Features

- Generates a standalone MCP server (`server.py` + `pyproject.toml` + tests) from a live PostgreSQL schema
- Task-level tool design (search, details, list-with-filters), not naive per-table CRUD
- 6-pass optimizer pipeline that rewrites descriptions, adds security rules, and enforces response-format conventions
- 7-criterion quality scorer (0-100, A-F grades) gates every emitted tool
- Standalone lint mode (`mcp-forge validate`) for auditing hand-written servers
- 94 tests including end-to-end pipeline coverage against live PostgreSQL

## Architecture

```
Source -> Analyzer -> IR (ServerSpec) -> Optimizer -> Scorer -> Generator -> [server.py + tests/]
```

- **Analyzer** introspects the source (currently PostgreSQL via `psycopg` v3) and emits a typed intermediate representation.
- **Optimizer** rewrites the IR through six passes: consolidate redundant tools, enhance descriptions, enrich semantic IDs, add response-format enums, harden security, and score.
- **Scorer** grades each tool against seven criteria and emits warnings below threshold.
- **Generator** renders Jinja2 templates into a single-file MCP server with no shared-library dependencies.

## Tech stack

- Python 3.12+
- [Typer](https://typer.tiangolo.com/) (CLI)
- [Jinja2](https://jinja.palletsprojects.com/) (templates)
- [psycopg](https://www.psycopg.org/psycopg3/) v3 (PostgreSQL)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (`mcp[cli]>=1.26`)
- [Pydantic](https://docs.pydantic.dev/) v2 (IR)

## Development

```bash
uv sync
uv run pytest tests/ -v                     # all 94 tests
uv run pytest tests/ -m "not integration"   # unit only (no DB)
uv run ruff check src/ tests/
```

## License

MIT
