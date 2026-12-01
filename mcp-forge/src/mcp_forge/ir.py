"""Intermediate Representation for MCP server specifications.

Every analyzer produces a ServerSpec, every optimizer transforms it,
and the generator consumes it to produce code.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

# --- Tool-level models ---


class ParamSpec(BaseModel):
    """A parameter for an MCP tool."""

    name: str
    type: str = "str"  # Python type annotation as string
    description: str = ""
    required: bool = True
    default: Any = None
    enum: list[str] | None = None


class ValidationRule(BaseModel):
    """Input validation rule for a tool parameter."""

    param: str
    rule: str  # "min", "max", "pattern", "enum", "max_length"
    value: Any
    error_message: str = ""


class ToolSecuritySpec(BaseModel):
    """Security configuration for a tool."""

    parameterized_queries: bool = True
    input_validation: list[ValidationRule] = Field(default_factory=list)
    max_response_tokens: int = 25_000


class ToolAnnotations(BaseModel):
    """MCP tool annotations (hints for the client)."""

    title: str | None = None
    read_only_hint: bool | None = None
    destructive_hint: bool | None = None
    idempotent_hint: bool | None = None
    open_world_hint: bool | None = None


class ToolSpec(BaseModel):
    """Specification for a single MCP tool."""

    name: str
    title: str = ""
    description: str = ""
    params: list[ParamSpec] = Field(default_factory=list)
    annotations: ToolAnnotations = Field(default_factory=ToolAnnotations)
    consolidation_group: str = ""
    response_format_support: bool = False
    security: ToolSecuritySpec = Field(default_factory=ToolSecuritySpec)
    error_guidance: dict[str, str] = Field(default_factory=dict)
    implementation: str = ""  # Complete Python function body
    source_table: str | None = None


# --- Resource and Prompt models ---


class ResourceSpec(BaseModel):
    """Specification for an MCP resource."""

    uri: str
    name: str
    title: str = ""
    description: str = ""
    mime_type: str = "text/plain"


class PromptSpec(BaseModel):
    """Specification for an MCP prompt template."""

    name: str
    description: str = ""
    arguments: list[ParamSpec] = Field(default_factory=list)


# --- Server-level models ---


class DBConfig(BaseModel):
    """Database connection configuration for generated servers."""

    dsn: str
    schema_name: str = "public"


class AuthSpec(BaseModel):
    """Authentication configuration."""

    type: str = "none"  # "none" | "env_var"
    env_var: str | None = None


class ServerSpec(BaseModel):
    """Complete specification for a generated MCP server."""

    name: str
    description: str = ""
    tools: list[ToolSpec] = Field(default_factory=list)
    resources: list[ResourceSpec] = Field(default_factory=list)
    prompts: list[PromptSpec] = Field(default_factory=list)
    transport: str = "stdio"
    db_config: DBConfig | None = None
    auth: AuthSpec = Field(default_factory=AuthSpec)
    source_type: str = "database"


# --- Database introspection models (used by DatabaseAnalyzer) ---


class ColumnInfo(BaseModel):
    """Metadata for a database column."""

    name: str
    data_type: str
    udt_name: str = ""
    is_nullable: bool = True
    column_default: str | None = None
    is_primary_key: bool = False


class ForeignKeyInfo(BaseModel):
    """A foreign key relationship."""

    column: str
    foreign_table: str
    foreign_column: str


class FTSConfig(BaseModel):
    """Full-text search configuration detected from a GIN index."""

    index_name: str
    columns: list[str]
    config: str = "english"


class TableInfo(BaseModel):
    """Metadata for a database table or view."""

    name: str
    columns: list[ColumnInfo] = Field(default_factory=list)
    primary_key: str | None = None
    foreign_keys: list[ForeignKeyInfo] = Field(default_factory=list)
    fts: FTSConfig | None = None
    approx_row_count: int = 0
    is_view: bool = False
    incoming_fk_count: int = 0  # how many other tables reference this one
