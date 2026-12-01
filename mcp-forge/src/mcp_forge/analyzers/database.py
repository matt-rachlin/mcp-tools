"""PostgreSQL database analyzer — introspects schema and generates MCP tool specs."""

from __future__ import annotations

import re
from collections import defaultdict

import psycopg
from psycopg.rows import dict_row

from mcp_forge.analyzers.base import BaseAnalyzer
from mcp_forge.ir import (
    ColumnInfo,
    DBConfig,
    ForeignKeyInfo,
    FTSConfig,
    ParamSpec,
    ServerSpec,
    TableInfo,
    ToolAnnotations,
    ToolSecuritySpec,
    ToolSpec,
    ValidationRule,
)

# SQL type → Python type mapping
_TYPE_MAP = {
    "integer": "int",
    "bigint": "int",
    "smallint": "int",
    "serial": "int",
    "bigserial": "int",
    "numeric": "float",
    "real": "float",
    "double precision": "float",
    "boolean": "bool",
    "text": "str",
    "character varying": "str",
    "varchar": "str",
    "char": "str",
    "uuid": "str",
    "date": "str",
    "timestamp without time zone": "str",
    "timestamp with time zone": "str",
    "jsonb": "str",
    "json": "str",
    "ARRAY": "str",
}


class DatabaseAnalyzer(BaseAnalyzer):
    """Analyze a PostgreSQL database schema and generate MCP tool specifications."""

    def __init__(
        self,
        dsn: str,
        schema: str = "public",
        server_name: str | None = None,
        max_tools: int = 20,
    ):
        self.dsn = dsn
        self.schema = schema
        self.server_name = server_name or f"{schema}-db"
        self.max_tools = max_tools

    def analyze(self) -> ServerSpec:
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            tables = self._introspect_tables(conn)

        self._all_tables = {t.name: t for t in tables}
        tools: list[ToolSpec] = []
        for table in tables:
            classification = self._classify_table(table, tables)
            tools.extend(self._generate_tools_for_table(table, classification))

        tools = self._prioritize_tools(tools)

        return ServerSpec(
            name=self.server_name,
            description=f"MCP server for the {self.schema} database schema",
            tools=tools,
            db_config=DBConfig(dsn=self.dsn, schema_name=self.schema),
            source_type="database",
        )

    def _introspect_tables(self, conn: psycopg.Connection) -> list[TableInfo]:
        tables_raw = self._query(
            conn,
            """
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = %(schema)s
            ORDER BY table_name
        """,
        )

        columns_raw = self._query(
            conn,
            """
            SELECT table_name, column_name, data_type, udt_name, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = %(schema)s
            ORDER BY table_name, ordinal_position
        """,
        )

        pks_raw = self._query(
            conn,
            """
            SELECT tc.table_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
            WHERE tc.constraint_type = 'PRIMARY KEY'
                AND tc.table_schema = %(schema)s
        """,
        )

        fks_raw = self._query(
            conn,
            """
            SELECT tc.table_name, kcu.column_name,
                   ccu.table_name AS foreign_table, ccu.column_name AS foreign_column
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
                ON ccu.constraint_name = tc.constraint_name
                AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
                AND tc.table_schema = %(schema)s
        """,
        )

        fts_raw = self._query(
            conn,
            """
            SELECT tablename, indexname, indexdef
            FROM pg_indexes
            WHERE schemaname = %(schema)s
                AND indexdef LIKE '%%gin%%to_tsvector%%'
        """,
        )

        row_counts_raw = self._query(
            conn,
            """
            SELECT c.relname, c.reltuples::bigint AS approx_count
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %(schema)s AND c.relkind IN ('r', 'v')
        """,
        )

        # Index lookups
        pk_map: dict[str, str] = {r["table_name"]: r["column_name"] for r in pks_raw}

        fk_map: dict[str, list[ForeignKeyInfo]] = defaultdict(list)
        for r in fks_raw:
            fk_map[r["table_name"]].append(
                ForeignKeyInfo(
                    column=r["column_name"], foreign_table=r["foreign_table"], foreign_column=r["foreign_column"]
                )
            )

        # Count incoming FKs per table
        incoming_fk_counts: dict[str, int] = defaultdict(int)
        for r in fks_raw:
            incoming_fk_counts[r["foreign_table"]] += 1

        fts_map: dict[str, FTSConfig] = {}
        for r in fts_raw:
            fts = self._parse_fts_index(r["indexdef"], r["indexname"])
            if fts:
                fts_map[r["tablename"]] = fts

        count_map: dict[str, int] = {r["relname"]: max(0, r["approx_count"]) for r in row_counts_raw}

        col_map: dict[str, list[ColumnInfo]] = defaultdict(list)
        for r in columns_raw:
            col_map[r["table_name"]].append(
                ColumnInfo(
                    name=r["column_name"],
                    data_type=r["data_type"],
                    udt_name=r["udt_name"] or "",
                    is_nullable=r["is_nullable"] == "YES",
                    column_default=r["column_default"],
                    is_primary_key=r["column_name"] == pk_map.get(r["table_name"]),
                )
            )

        tables = []
        for r in tables_raw:
            name = r["table_name"]
            tables.append(
                TableInfo(
                    name=name,
                    columns=col_map.get(name, []),
                    primary_key=pk_map.get(name),
                    foreign_keys=fk_map.get(name, []),
                    fts=fts_map.get(name),
                    approx_row_count=count_map.get(name, 0),
                    is_view=r["table_type"] == "VIEW",
                    incoming_fk_count=incoming_fk_counts.get(name, 0),
                )
            )

        return tables

    def _parse_fts_index(self, indexdef: str, index_name: str) -> FTSConfig | None:
        """Extract FTS config and columns from a GIN index definition."""
        # Match: to_tsvector('english'::regconfig, ((col1 || ' ' || col2)))
        config_match = re.search(r"to_tsvector\('(\w+)'", indexdef)
        config = config_match.group(1) if config_match else "english"

        # Extract the expression inside the tsvector — everything after the config
        expr_match = re.search(r"to_tsvector\([^,]+,\s*(.+)\)\)", indexdef)
        if not expr_match:
            return None

        expr = expr_match.group(1)
        # Find all bare identifiers (column names) — word boundaries, not inside quotes
        # Column names are bare words not followed by ( and not 'english', '', etc.
        identifiers = re.findall(r"\b([a-z_][a-z0-9_]*)\b", expr)
        # Filter out SQL keywords and string literals
        skip = {"coalesce", "text", "regconfig"}
        columns = [c for c in identifiers if c not in skip]

        if not columns:
            return None

        return FTSConfig(index_name=index_name, columns=columns, config=config)

    def _classify_table(self, table: TableInfo, all_tables: list[TableInfo]) -> str:
        """Classify table as hub, leaf, or standalone."""
        if table.incoming_fk_count >= 3:
            return "hub"
        if table.foreign_keys and table.incoming_fk_count < 2:
            return "leaf"
        return "standalone"

    def _generate_tools_for_table(self, table: TableInfo, classification: str) -> list[ToolSpec]:
        tools: list[ToolSpec] = []
        singular = self._singularize(table.name)
        status_cols = [c for c in table.columns if c.name in ("status", "state", "priority")]

        # FTS search tool
        if table.fts:
            tools.append(self._make_search_tool(table, singular))

        # Detail lookup (tables with primary key)
        if table.primary_key and not table.is_view:
            tools.append(self._make_details_tool(table, singular))

        # Hub summary tool
        if classification == "hub" and not table.is_view:
            name_col = self._find_name_column(table)
            if name_col:
                tools.append(self._make_summary_tool(table, singular, name_col))

        # Status filter tool
        if status_cols and not table.is_view:
            tools.append(self._make_status_tool(table, singular, status_cols[0].name))

        # Small lookup tables (no other tools generated, < 200 rows)
        if not tools and table.approx_row_count < 200 and not table.is_view:
            tools.append(self._make_list_tool(table))

        return tools

    def _make_search_tool(self, table: TableInfo, singular: str) -> ToolSpec:
        fts = table.fts
        fts_cols = ", ".join(fts.columns)
        fts_expr = " || ' ' || ".join(
            f"COALESCE(t.{c}, '')" if self._is_nullable(c, table) else f"t.{c}" for c in fts.columns
        )
        display_cols = self._pick_display_columns(table)

        # Build JOINs for FK labels
        joins, fk_selects = self._build_fk_joins(table)
        fk_select_str = ", " + ", ".join(fk_selects) if fk_selects else ""

        tsvector = f"to_tsvector('{fts.config}', {fts_expr})"
        tsquery = f"plainto_tsquery('{fts.config}', %s)"
        sql = (
            f"SELECT t.*{fk_select_str}\n"
            f"FROM {self.schema}.{table.name} t\n"
            f"{joins}"
            f"WHERE {tsvector}\n"
            f"      @@ {tsquery}\n"
            f"ORDER BY ts_rank({tsvector},\n"
            f"                 {tsquery}) DESC\n"
            f"LIMIT %s"
        )

        impl = self._search_implementation(table, sql, display_cols, fk_selects)

        return ToolSpec(
            name=f"search_{table.name}",
            title=f"Search {self._title(table.name)}",
            description=(
                f"Search {table.name} by keyword using full-text search across {fts_cols}. "
                f"Use this tool when you need to find {table.name} matching a text query. "
                f"Returns {', '.join(display_cols[:3])} for each match, ranked by relevance. "
                f"Supports partial word matches via PostgreSQL full-text search. "
                f"Results are capped at the limit parameter value."
            ),
            params=[
                ParamSpec(name="query", type="str", description=f"Search terms to match against {fts_cols}"),
                ParamSpec(
                    name="limit",
                    type="int",
                    description="Maximum number of results (default 20, max 100)",
                    required=False,
                    default=20,
                ),
            ],
            annotations=ToolAnnotations(
                title=f"Search {self._title(table.name)}", read_only_hint=True, idempotent_hint=True
            ),
            consolidation_group=table.name,
            response_format_support=True,
            security=ToolSecuritySpec(
                parameterized_queries=True,
                input_validation=[
                    ValidationRule(
                        param="limit",
                        rule="max",
                        value=100,
                        error_message="Limit cannot exceed 100. Try narrowing your search query instead.",
                    ),
                ],
            ),
            error_guidance={
                "no_results": f"No {table.name} matched your query. Try broader or different search terms."
            },
            implementation=impl,
            source_table=table.name,
        )

    def _make_details_tool(self, table: TableInfo, singular: str) -> ToolSpec:
        pk = table.primary_key
        pk_type = self._python_type(table, pk)
        display_cols = [c.name for c in table.columns if c.name != pk]

        joins, fk_selects = self._build_fk_joins(table)
        fk_select_str = ", " + ", ".join(fk_selects) if fk_selects else ""

        sql = f"SELECT t.*{fk_select_str}\nFROM {self.schema}.{table.name} t\n{joins}WHERE t.{pk} = %s"

        impl = self._details_implementation(table, sql, singular, pk)

        return ToolSpec(
            name=f"get_{singular}_details",
            title=f"Get {self._title(singular)} Details",
            description=(
                f"Get full details for a specific {singular} by its {pk}. "
                f"Use this tool when you need complete information about a single {singular}. "
                f"Returns all fields including {', '.join(display_cols[:4])}. "
                f"Related records from foreign key relationships are resolved to their names. "
                f"Use search_{table.name} first to find the {pk} you need."
            ),
            params=[
                ParamSpec(name=pk, type=pk_type, description=f"The {pk} of the {singular} to retrieve"),
            ],
            annotations=ToolAnnotations(
                title=f"Get {self._title(singular)}", read_only_hint=True, idempotent_hint=True
            ),
            consolidation_group=table.name,
            security=ToolSecuritySpec(parameterized_queries=True),
            error_guidance={
                "not_found": f"No {singular} found with that {pk}. Use search_{table.name} to find valid IDs."
            },
            implementation=impl,
            source_table=table.name,
        )

    def _make_summary_tool(self, table: TableInfo, singular: str, name_col: str) -> ToolSpec:
        impl = self._summary_implementation(table, singular, name_col)

        return ToolSpec(
            name=f"summarize_{singular}",
            title=f"Summarize {self._title(singular)}",
            description=(
                f"Get a summary of a {singular} by name, including counts of related records. "
                f"Use this tool when you need an overview of a {singular} and its relationships. "
                f"Returns the {singular}'s details plus counts of records in related tables. "
                f"Partial name matches are supported (case-insensitive). "
                f"This provides a high-level view without listing all related records."
            ),
            params=[
                ParamSpec(
                    name=f"{singular}_name",
                    type="str",
                    description=f"Name of the {singular} (partial match OK, case-insensitive)",
                ),
            ],
            annotations=ToolAnnotations(title=f"Summarize {self._title(singular)}", read_only_hint=True),
            consolidation_group=table.name,
            response_format_support=True,
            security=ToolSecuritySpec(parameterized_queries=True),
            error_guidance={"not_found": f"No {singular} found with that name. Check spelling or try a partial match."},
            implementation=impl,
            source_table=table.name,
        )

    def _make_status_tool(self, table: TableInfo, singular: str, status_col: str) -> ToolSpec:
        display_cols = self._pick_display_columns(table)
        select_cols = ", ".join(display_cols)

        sql = (
            f"SELECT {select_cols}\n"
            f"        FROM {self.schema}.{table.name}\n"
            f"        WHERE {status_col} = %s\n"
            f"        ORDER BY created_at DESC NULLS LAST\n"
            f"        LIMIT %s"
        )

        impl = self._status_implementation(table, sql, status_col, display_cols)

        return ToolSpec(
            name=f"list_{table.name}_by_{status_col}",
            title=f"List {self._title(table.name)} by {self._title(status_col)}",
            description=(
                f"List {table.name} filtered by {status_col}. "
                f"Use this tool when you need to see {table.name} with a specific {status_col} value. "
                f"Returns {', '.join(display_cols[:3])} for each matching record, "
                f"ordered by creation date (newest first). "
                f"Results are capped at the limit parameter value."
            ),
            params=[
                ParamSpec(name=status_col, type="str", description=f"The {status_col} value to filter by"),
                ParamSpec(
                    name="limit",
                    type="int",
                    description="Maximum results (default 20, max 100)",
                    required=False,
                    default=20,
                ),
            ],
            annotations=ToolAnnotations(
                title=f"List {self._title(table.name)}", read_only_hint=True, idempotent_hint=True
            ),
            consolidation_group=table.name,
            security=ToolSecuritySpec(
                parameterized_queries=True,
                input_validation=[
                    ValidationRule(param="limit", rule="max", value=100, error_message="Limit cannot exceed 100."),
                ],
            ),
            implementation=impl,
            source_table=table.name,
        )

    def _make_list_tool(self, table: TableInfo) -> ToolSpec:
        display_cols = self._pick_display_columns(table)
        select_cols = ", ".join(display_cols)

        sql = f"SELECT {select_cols} FROM {self.schema}.{table.name} ORDER BY 1"
        impl = self._list_implementation(table, sql, display_cols)

        return ToolSpec(
            name=f"list_{table.name}",
            title=f"List {self._title(table.name)}",
            description=(
                f"List all {table.name} records. This is a small reference table. "
                f"Use this tool when you need to see all available {table.name} "
                f"or look up valid values. Returns {', '.join(display_cols[:3])} for each record. "
                f"The full table is returned since it contains fewer than 200 records. "
                f"No filtering is needed for this lookup table."
            ),
            params=[],
            annotations=ToolAnnotations(
                title=f"List {self._title(table.name)}", read_only_hint=True, idempotent_hint=True
            ),
            consolidation_group=table.name,
            security=ToolSecuritySpec(parameterized_queries=True),
            implementation=impl,
            source_table=table.name,
        )

    # --- Implementation body generators ---

    def _search_implementation(self, table: TableInfo, sql: str, display_cols: list[str], fk_selects: list[str]) -> str:
        format_line = self._format_result_line(table, display_cols, fk_selects)
        lines = [
            'sql = """',
            f"    {sql}",
            '"""',
            "results = query_db(sql, (query, query, limit))",
            "if not results:",
            f'    return "No {table.name} matched your query."',
            'lines = [f"Found {len(results)} result(s):\\n"]',
            "for r in results:",
            f"    lines.append({format_line})",
            'return "\\n".join(lines)',
        ]
        return "\n".join(lines)

    def _details_implementation(self, table: TableInfo, sql: str, singular: str, pk: str) -> str:
        lines = [
            'sql = """',
            f"    {sql}",
            '"""',
            f"results = query_db(sql, ({pk},))",
            "if not results:",
            f'    return "No {singular} found with {pk}={{}}" .format({pk})',
            "r = results[0]",
            "lines = []",
            "for key, val in r.items():",
            '    lines.append(f"{key}: {val}")',
            'return "\\n".join(lines)',
        ]
        return "\n".join(lines)

    def _summary_implementation(self, table: TableInfo, singular: str, name_col: str) -> str:
        param_name = f"{singular}_name"
        lines = [
            f'sql = "SELECT * FROM {self.schema}.{table.name} WHERE {name_col} ILIKE %s LIMIT 1"',
            f'results = query_db(sql, (f"%{{{param_name}}}%",))',
            "if not results:",
            f'    all_names = query_db("SELECT {name_col} FROM {self.schema}.{table.name} ORDER BY 1")',
            f'    names = ", ".join(r["{name_col}"] for r in all_names)',
            f"    return f\"No {singular} found matching '{{{param_name}}}'. Available: {{names}}\"",
            "r = results[0]",
            f"lines = [f\"=== {{r['{name_col}']}} ===\"]",
            "for key, val in r.items():",
            '    lines.append(f"  {key}: {val}")',
            'return "\\n".join(lines)',
        ]
        return "\n".join(lines)

    def _status_implementation(self, table: TableInfo, sql: str, status_col: str, display_cols: list[str]) -> str:
        format_line = self._format_result_line(table, display_cols, [])
        lines = [
            'sql = """',
            f"    {sql}",
            '"""',
            f"results = query_db(sql, ({status_col}, limit))",
            "if not results:",
            f'    return f"No {table.name} with {status_col}={{{status_col}}}"',
            f'lines = [f"{{len(results)}} {table.name} with {status_col}={{{status_col}}}:\\n"]',
            "for r in results:",
            f"    lines.append({format_line})",
            'return "\\n".join(lines)',
        ]
        return "\n".join(lines)

    def _list_implementation(self, table: TableInfo, sql: str, display_cols: list[str]) -> str:
        format_line = self._format_result_line(table, display_cols, [])
        lines = [
            f'sql = "{sql}"',
            "results = query_db(sql)",
            "if not results:",
            f'    return "No {table.name} found."',
            "lines = []",
            "for r in results:",
            f"    lines.append({format_line})",
            'return "\\n".join(lines)',
        ]
        return "\n".join(lines)

    # --- Helpers ---

    def _query(self, conn: psycopg.Connection, sql: str) -> list[dict]:
        with conn.cursor() as cur:
            cur.execute(sql, {"schema": self.schema})
            return [dict(row) for row in cur.fetchall()]

    def _build_fk_joins(self, table: TableInfo) -> tuple[str, list[str]]:
        """Build LEFT JOIN clauses for FK relationships. Returns (joins_sql, select_expressions)."""
        joins = []
        selects = []
        for i, fk in enumerate(table.foreign_keys):
            alias = f"fk{i}"
            name_col = self._guess_name_col(fk.foreign_table)
            if name_col:
                joins.append(
                    f"LEFT JOIN {self.schema}.{fk.foreign_table} {alias} "
                    f"ON t.{fk.column} = {alias}.{fk.foreign_column}\n        "
                )
                selects.append(f"{alias}.{name_col} AS {fk.foreign_table}_{name_col}")
        return "".join(joins), selects

    def _guess_name_col(self, table_name: str) -> str | None:
        """Find the best 'name' column for a foreign table."""
        if hasattr(self, "_all_tables") and table_name in self._all_tables:
            foreign_cols = {c.name for c in self._all_tables[table_name].columns}
            for candidate in ("name", "title", "label", "username"):
                if candidate in foreign_cols:
                    return candidate
            return None
        # Fallback for tables we haven't introspected
        return "name"

    def _pick_display_columns(self, table: TableInfo) -> list[str]:
        """Pick the most useful columns to display (skip blobs, internal cols)."""
        skip = {"created_at", "updated_at", "deleted_at", "search_vector", "tsvector"}
        cols = [c.name for c in table.columns if c.name not in skip and c.data_type != "tsvector"]
        return cols[:8]  # Cap at 8 display columns

    def _format_result_line(self, table: TableInfo, display_cols: list[str], fk_selects: list[str]) -> str:
        """Build an f-string for formatting a result row."""
        # Use the first 2-3 most semantic columns
        name_col = self._find_name_column(table)
        if name_col and name_col in display_cols:
            pk = table.primary_key or "id"
            return f"f\"[{{r['{pk}']}}] {{r['{name_col}']}}\""
        return 'f"{r}"'

    def _find_name_column(self, table: TableInfo) -> str | None:
        """Find the best 'name' column for a table."""
        for candidate in ("name", "title", "label", "question", "username"):
            if any(c.name == candidate for c in table.columns):
                return candidate
        return None

    def _is_nullable(self, col_name: str, table: TableInfo) -> bool:
        for c in table.columns:
            if c.name == col_name:
                return c.is_nullable
        return False

    def _python_type(self, table: TableInfo, col_name: str) -> str:
        for c in table.columns:
            if c.name == col_name:
                return _TYPE_MAP.get(c.data_type, "str")
        return "str"

    def _prioritize_tools(self, tools: list[ToolSpec]) -> list[ToolSpec]:
        """Keep top max_tools by utility score."""
        if len(tools) <= self.max_tools:
            return tools

        def score(t: ToolSpec) -> int:
            s = 0
            if t.name.startswith("search_"):
                s += 4
            if t.name.startswith("summarize_"):
                s += 3
            if t.name.startswith("get_") and t.name.endswith("_details"):
                s += 2
            if t.response_format_support:
                s += 1
            return s

        tools.sort(key=score, reverse=True)
        return tools[: self.max_tools]

    @staticmethod
    def _singularize(name: str) -> str:
        if name.endswith("ies"):
            return name[:-3] + "y"
        if name.endswith("ses"):
            return name[:-2]
        if name.endswith("xes"):
            return name[:-2]
        if name.endswith("us") or name.endswith("ss"):
            return name  # status, address — already singular-ish
        if name.endswith("s"):
            return name[:-1]
        return name

    @staticmethod
    def _title(name: str) -> str:
        return name.replace("_", " ").title()
