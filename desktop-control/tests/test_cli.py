"""The server module loads and offers every tool the README lists."""

import desktop_control.server as server

TOOLS = [
    "screenshot",
    "screenshot_region",
    "screenshot_window",
    "click",
    "double_click",
    "mouse_move",
    "drag",
    "scroll",
    "type_text",
    "key",
    "list_windows",
    "focus_window",
    "get_active_window",
    "list_workspaces",
    "switch_workspace",
    "move_window_to_workspace",
    "hyprctl_dispatch",
    "monitors",
    "launch",
]


def test_every_documented_tool_exists():
    for name in TOOLS:
        assert callable(getattr(server, name, None)), name
