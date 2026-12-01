"""Desktop Control MCP Server — Hyprland desktop automation."""

import json
import os
import subprocess
import tempfile
import time

from mcp.server.fastmcp import FastMCP, Image

mcp = FastMCP("Desktop Control")


def _run(cmd: list[str], timeout: int = 10) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _run_check(cmd: list[str], timeout: int = 10) -> str:
    result = _run(cmd, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"Command failed: {' '.join(cmd)}")
    return result.stdout.strip()


def _hyprctl_json(args: list[str]) -> list | dict:
    return json.loads(_run_check(["hyprctl", *args, "-j"]))


# ── Screenshots ──────────────────────────────────────────────────────────────


@mcp.tool()
def screenshot(monitor: str = "") -> Image:
    """Capture a screenshot. Optionally specify monitor name (e.g. 'DP-1')."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        path = f.name
    try:
        cmd = ["grim"]
        if monitor:
            cmd += ["-o", monitor]
        cmd.append(path)
        _run_check(cmd)
        with open(path, "rb") as f:
            data = f.read()
        return Image(data=data, format="png")
    finally:
        os.unlink(path)


@mcp.tool()
def screenshot_region(x: int, y: int, width: int, height: int) -> Image:
    """Capture a screenshot of a specific screen region (absolute coords)."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        path = f.name
    try:
        _run_check(["grim", "-g", f"{x},{y} {width}x{height}", path])
        with open(path, "rb") as f:
            data = f.read()
        return Image(data=data, format="png")
    finally:
        os.unlink(path)


@mcp.tool()
def screenshot_window(address: str = "") -> Image:
    """Capture a screenshot of a specific window by address, or the active window if omitted."""
    if not address:
        win = _hyprctl_json(["activewindow"])
        address = win["address"]
    # hyprshot-style: get window geometry and screenshot that region
    clients = _hyprctl_json(["clients"])
    target = None
    for c in clients:
        if c["address"] == address:
            target = c
            break
    if not target:
        raise RuntimeError(f"Window {address} not found")
    at = target["at"]
    size = target["size"]
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        path = f.name
    try:
        _run_check(["grim", "-g", f"{at[0]},{at[1]} {size[0]}x{size[1]}", path])
        with open(path, "rb") as f:
            data = f.read()
        return Image(data=data, format="png")
    finally:
        os.unlink(path)


# ── Mouse ────────────────────────────────────────────────────────────────────


@mcp.tool()
def click(x: int, y: int, button: str = "left") -> str:
    """Click at absolute screen coordinates. button: 'left', 'right', or 'middle'."""
    btn_map = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}
    btn = btn_map.get(button, "0xC0")
    # ydotool uses absolute positioning with mousemove, then click
    _run_check(["ydotool", "mousemove", "--absolute", "-x", str(x), "-y", str(y)])
    time.sleep(0.05)
    _run_check(["ydotool", "click", btn])
    return f"Clicked {button} at ({x}, {y})"


@mcp.tool()
def double_click(x: int, y: int) -> str:
    """Double-click (left) at absolute screen coordinates."""
    _run_check(["ydotool", "mousemove", "--absolute", "-x", str(x), "-y", str(y)])
    time.sleep(0.05)
    _run_check(["ydotool", "click", "--repeat", "2", "--next-delay", "80", "0xC0"])
    return f"Double-clicked at ({x}, {y})"


@mcp.tool()
def mouse_move(x: int, y: int) -> str:
    """Move mouse to absolute screen coordinates without clicking."""
    _run_check(["ydotool", "mousemove", "--absolute", "-x", str(x), "-y", str(y)])
    return f"Moved to ({x}, {y})"


@mcp.tool()
def drag(start_x: int, start_y: int, end_x: int, end_y: int) -> str:
    """Click and drag from start to end coordinates."""
    _run_check(["ydotool", "mousemove", "--absolute", "-x", str(start_x), "-y", str(start_y)])
    time.sleep(0.05)
    # mousedown left
    _run_check(["ydotool", "click", "0x40"])
    time.sleep(0.05)
    _run_check(["ydotool", "mousemove", "--absolute", "-x", str(end_x), "-y", str(end_y)])
    time.sleep(0.05)
    # mouseup left
    _run_check(["ydotool", "click", "0x80"])
    return f"Dragged ({start_x},{start_y}) -> ({end_x},{end_y})"


@mcp.tool()
def scroll(x: int, y: int, direction: str = "down", clicks: int = 3) -> str:
    """Scroll at coordinates. direction: 'up' or 'down'. clicks: scroll steps."""
    _run_check(["ydotool", "mousemove", "--absolute", "-x", str(x), "-y", str(y)])
    time.sleep(0.05)
    amount = str(clicks) if direction == "down" else str(-clicks)
    # ydotool mousemove with wheel
    _run_check(["ydotool", "mousemove", "--wheel", "-x", "0", "-y", amount])
    return f"Scrolled {direction} {clicks}x at ({x}, {y})"


# ── Keyboard ─────────────────────────────────────────────────────────────────


@mcp.tool()
def type_text(text: str) -> str:
    """Type a string of text. Works in any focused input field."""
    _run_check(["wtype", "--", text])
    return f"Typed: {text[:80]}{'...' if len(text) > 80 else ''}"


@mcp.tool()
def key(keys: str) -> str:
    """Press key combo. E.g. 'Return', 'ctrl+s', 'alt+F4'. Space-separated for sequence."""
    # wtype uses -M for modifier down, -m for modifier up, -k for key press
    parts = keys.split()
    for combo in parts:
        tokens = combo.split("+")
        if len(tokens) == 1:
            _run_check(["wtype", "-k", tokens[0]])
        else:
            # modifiers + key
            cmd = ["wtype"]
            for mod in tokens[:-1]:
                cmd += ["-M", mod]
            cmd += ["-k", tokens[-1]]
            for mod in reversed(tokens[:-1]):
                cmd += ["-m", mod]
            _run_check(cmd)
    return f"Pressed: {keys}"


# ── Window Management (Hyprland) ─────────────────────────────────────────────


@mcp.tool()
def list_windows() -> str:
    """List all open windows with their title, class, workspace, position, and size."""
    clients = _hyprctl_json(["clients"])
    lines = []
    for c in clients:
        lines.append(
            f'[{c["address"]}] {c["class"]}: "{c["title"]}" '
            f"ws={c['workspace']['id']} at=({c['at'][0]},{c['at'][1]}) "
            f"size=({c['size'][0]}x{c['size'][1]}) focused={c.get('focusHistoryID', -1) == 0}"
        )
    return "\n".join(lines) or "No windows"


@mcp.tool()
def focus_window(class_name: str = "", title: str = "", address: str = "") -> str:
    """Focus a window by class name, title substring, or address."""
    if address:
        _run_check(["hyprctl", "dispatch", "focuswindow", f"address:{address}"])
        return f"Focused window {address}"
    if class_name:
        _run_check(["hyprctl", "dispatch", "focuswindow", class_name])
        return f"Focused window class={class_name}"
    if title:
        _run_check(["hyprctl", "dispatch", "focuswindow", f"title:{title}"])
        return f"Focused window title={title}"
    raise RuntimeError("Provide class_name, title, or address")


@mcp.tool()
def get_active_window() -> str:
    """Get details of the currently focused window."""
    win = _hyprctl_json(["activewindow"])
    return (
        f'address={win["address"]} class={win["class"]} title="{win["title"]}" '
        f"ws={win['workspace']['id']} at=({win['at'][0]},{win['at'][1]}) "
        f"size=({win['size'][0]}x{win['size'][1]})"
    )


@mcp.tool()
def list_workspaces() -> str:
    """List all Hyprland workspaces."""
    wss = _hyprctl_json(["workspaces"])
    lines = []
    for ws in sorted(wss, key=lambda w: w["id"]):
        lines.append(
            f'ws {ws["id"]}: "{ws["name"]}" windows={ws["windows"]} monitor={ws["monitor"]}'
        )
    return "\n".join(lines)


@mcp.tool()
def switch_workspace(workspace: int) -> str:
    """Switch to a workspace by number (1-10)."""
    _run_check(["hyprctl", "dispatch", "workspace", str(workspace)])
    return f"Switched to workspace {workspace}"


@mcp.tool()
def move_window_to_workspace(workspace: int, address: str = "") -> str:
    """Move a window to a workspace. Moves active window if no address given."""
    if address:
        cmd = f"{workspace},address:{address}"
        _run_check(["hyprctl", "dispatch", "movetoworkspacesilent", cmd])
    else:
        _run_check(["hyprctl", "dispatch", "movetoworkspacesilent", str(workspace)])
    return f"Moved window to workspace {workspace}"


@mcp.tool()
def hyprctl_dispatch(command: str) -> str:
    """Run a hyprctl dispatch command. E.g. 'togglefloating', 'fullscreen 1'."""
    result = _run_check(["hyprctl", "dispatch", *command.split()])
    return result or "OK"


@mcp.tool()
def monitors() -> str:
    """List all monitors with resolution, position, and active workspace."""
    mons = _hyprctl_json(["monitors"])
    lines = []
    for m in mons:
        lines.append(
            f"{m['name']}: {m['width']}x{m['height']} at ({m['x']},{m['y']}) "
            f"scale={m['scale']} activeWs={m['activeWorkspace']['id']}"
        )
    return "\n".join(lines)


@mcp.tool()
def launch(command: str) -> str:
    """Launch an application via hyprctl dispatch exec."""
    _run_check(["hyprctl", "dispatch", "exec", command])
    return f"Launched: {command}"


def main():
    mcp.run()
