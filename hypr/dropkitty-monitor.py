# kitty watcher for the drop-down terminal, loaded by kitty/quick-access-terminal.conf.
#
# Opens it on the monitor in use. On Wayland kitty can't move a panel to another monitor
# (its --move-to-active-monitor does nothing there), so when it's about to show on the wrong
# one, this makes a new panel on the right one and moves the tabs over. What runs in them
# carries on. If that fails it just opens where it was.
import json
import subprocess

import kitty.fast_data_types as fdt
from kitty.types import LayerShellConfig

_toggle = fdt.toggle_os_window_visibility
_monitor = {}  # os window id -> monitor it's on


def _focused():
    out = subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, timeout=1).stdout
    return next((m["name"] for m in json.loads(out) if m["focused"]), None)


def _move(wid):
    """Moves the hidden panel to the focused monitor. True if a new one was opened there."""
    boss, target = fdt.get_boss(), _focused()
    if not target or _monitor.get(wid) == target:
        return False
    old, config = boss.os_window_map.get(wid), fdt.layer_shell_config_for_os_window(wid)
    if not old or not config:
        return False
    tabs, active = list(old.tabs), old.active_tab
    new = boss.add_os_panel(LayerShellConfig(**{**config, "output_name": target}), old.wm_class, old.wm_name)
    _monitor[new] = target
    for tab in tabs:
        moved = boss._move_tab_to(tab, new)
        if tab is active:
            active = moved
    if active:
        active.make_active()
    _monitor.pop(wid, None)
    return True


def toggle(wid, visible=None, *args, **kwargs):
    hidden = wid in _hidden
    if visible is None:
        visible = hidden
    if visible and hidden:
        _hidden.discard(wid)
        try:
            if _move(wid):
                return True
        except Exception as e:
            print("dropkitty-monitor:", e)
    elif not visible:
        _hidden.add(wid)
    return _toggle(wid, visible, *args, **kwargs)


_hidden = set()


def on_load(boss, data):  # runs for every new shell, so only the first counts
    if hasattr(fdt, "dropkitty_monitor"):
        return
    fdt.dropkitty_monitor = True
    fdt.toggle_os_window_visibility = toggle
    try:
        name = _focused()
        for wid in boss.os_window_map:
            _monitor[wid] = name
    except Exception as e:
        print("dropkitty-monitor:", e)
