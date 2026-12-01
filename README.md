# mcp-tools

Tools for the Model Context Protocol: one that writes MCP servers for you, and one that is an MCP server.

| Project | What it is | Language | Licence | Assembled from |
|---|---|---|---|---|
| [mcp-forge](mcp-forge/) | Generates a standalone MCP server from a live PostgreSQL schema, with a quality scorer for every tool it emits | Python | MIT | `mcp-forge` at `e95a1440` |
| [desktop-control](desktop-control/) | An MCP server that lets an agent see and drive a Hyprland desktop | Python | MIT | `desktop-control` at `b65b1937` |

`desktop-control` gives whatever connects to it full control of your desktop session. Run it only for an agent you trust, on a machine you own.

A third MCP server lives in [desk](https://github.com/matt-rachlin/desk): `sticky`, a desktop note an agent can read and write.

## How this repository is organised

Each folder is a complete project with its own README, licence and tests. They are gathered here because they belong together; none depends on another unless its README says so. The projects were developed in separate repositories and are published here as their final state, without their earlier history.

## Licence

Each project carries its own `LICENSE` file, and that file governs the project. Where a folder has none, the MIT licence at the top of this repository applies.

Assembled by Claude Fable 5.2 (claude-fable-5-2), 2026-12-01, from the repositories named below.
