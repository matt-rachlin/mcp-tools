"""Generator — renders ServerSpec into a complete MCP server project."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from mcp_forge.ir import ServerSpec


class Generator:
    """Generate a complete MCP server project from a ServerSpec."""

    def __init__(self, spec: ServerSpec, output_dir: Path):
        self.spec = spec
        self.output_dir = Path(output_dir)
        template_dir = Path(__file__).parent / "templates"
        self.env = Environment(
            loader=FileSystemLoader(str(template_dir)),
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )
        self.env.filters["format_signature"] = self._format_signature
        self.env.filters["format_default"] = self._format_default
        self.env.filters["wrap_docstring"] = self._wrap_docstring

    def generate(self) -> Path:
        """Generate the complete project. Returns the output directory."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "tests").mkdir(exist_ok=True)

        self._render("server.py.j2", "server.py")
        self._render("pyproject.toml.j2", "pyproject.toml")
        self._render("test_server.py.j2", "tests/test_server.py")

        return self.output_dir

    def _render(self, template_name: str, output_name: str) -> None:
        template = self.env.get_template(template_name)
        content = template.render(
            spec=self.spec,
            forge_version="0.1.0",
        )
        (self.output_dir / output_name).write_text(content)

    @staticmethod
    def _format_signature(tool) -> str:
        """Format tool params as a Python function signature."""
        parts = []
        # Required params first, then optional
        required = [p for p in tool.params if p.required]
        optional = [p for p in tool.params if not p.required]
        for p in required:
            parts.append(f"{p.name}: {p.type}")
        for p in optional:
            default = Generator._format_default(p.default, p.type)
            parts.append(f"{p.name}: {p.type} = {default}")
        return ", ".join(parts)

    @staticmethod
    def _format_default(value, type_str: str = "str") -> str:
        """Format a default value as valid Python."""
        if value is None:
            return "None"
        if isinstance(value, str):
            return f'"{value}"'
        return str(value)

    @staticmethod
    def _wrap_docstring(text: str, width: int = 112) -> str:
        """Wrap text to fit within docstring line limits (accounting for 4-space indent + 4-space docstring)."""
        import textwrap

        return "\n    ".join(textwrap.wrap(text, width=width))
