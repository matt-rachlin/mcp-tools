# desktop-control

An MCP server that lets an agent see and drive a Hyprland desktop: take screenshots, move and click the mouse, type, press keys, and manage windows and workspaces.

It is a thin layer over tools already on a Hyprland system. It gives whatever connects to it full control of your session, so run it only for an agent you trust, on a machine you own.

## Tools

| Group | Tools |
|---|---|
| Screenshots | `screenshot` (optionally one monitor), `screenshot_region`, `screenshot_window` |
| Mouse | `click`, `double_click`, `mouse_move`, `drag`, `scroll` |
| Keyboard | `type_text`, `key` (for example `ctrl+s`, `alt+F4`) |
| Windows | `list_windows`, `focus_window`, `get_active_window`, `move_window_to_workspace` |
| Workspaces and monitors | `list_workspaces`, `switch_workspace`, `monitors` |
| Other | `launch` (start an application), `hyprctl_dispatch` (any Hyprland dispatcher) |

## Requirements

- Hyprland, with `hyprctl` on `PATH`
- `ydotool` for the mouse and `wtype` for the keyboard
- `grim` for screenshots
- Python 3.13 or later and uv

## Install and run

```bash
git clone https://github.com/matt-rachlin/mcp-tools
cd mcp-tools/desktop-control
uv sync
uv run desktop-control
```

The server speaks MCP over stdio. To use it from Claude Code:

```bash
claude mcp add desktop-control -- uv run --directory /path/to/desktop-control desktop-control
```

## Development

```bash
just test
just lint
```

## Licence

MIT. See [LICENSE](LICENSE).
