# kitty watcher for the drop-down terminal, loaded by kitty/quick-access-terminal.conf.
#
# Slides it up behind the bar when it closes. Hyprland can't animate this itself: kitty
# drops its picture before it hides, which leaves nothing to animate. So move the panel
# up first, by its top margin, which Hyprland does animate, then hide it.
#
# Opens it on the monitor in use. On Wayland kitty can't move a panel to another monitor
# (its --move-to-active-monitor does nothing there), so when it's about to show on the wrong
# one, this makes a new panel on the right one and moves the tabs over. What runs in them
# carries on. If that fails it just opens where it was.
#
# Also hides kitty's own background, which would fill in the rounded corners of the
# image from dropkitty-bg.sh. The image has the opacity from dropkitty's settings.
import json
import os
import subprocess

import kitty.boss
import kitty.fast_data_types as fdt
from kitty.types import LayerShellConfig

DURATION = 0.55  # seconds, how long Hyprland takes to move it (layersIn in hyprland.lua)
BAR = 48  # extra logical pixels, to clear the bar
IMAGE = os.path.expanduser("~/.cache/dropkitty/background.png")

_hide_or_show = fdt.toggle_os_window_visibility
_apply_options = kitty.boss.apply_options_update
_sliding = {}  # os window id -> (timer, its normal settings)
_hidden = set()
_monitor = {}  # os window id -> monitor it's on


def _focused():
    out = subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, timeout=1).stdout
    return next((m["name"] for m in json.loads(out) if m["focused"]), None)


def _stop(wid):
    timer, normal = _sliding.pop(wid)
    fdt.remove_timer(timer)
    return normal


def _slide_up(wid):
    normal = fdt.layer_shell_config_for_os_window(wid)
    size = fdt.get_os_window_size(wid)
    if not normal or not size or normal["edge"] != fdt.GLFW_EDGE_TOP:
        return False
    distance = size["height"] + BAR
    top = normal["requested_top_margin"] - distance
    fdt.set_layer_shell_config(wid, LayerShellConfig(**{**normal, "requested_top_margin": top}))

    def hide(_timer=None):
        _stop(wid)
        _hide_or_show(wid, False)
        fdt.set_layer_shell_config(wid, LayerShellConfig(**normal))

    _sliding[wid] = (fdt.add_timer(hide, DURATION, False), normal)
    return True


def _move(wid):
    """Moves the closed panel to the focused monitor. True if a new one was opened there."""
    boss, target = fdt.get_boss(), _focused()
    if not target or _monitor.get(wid) == target:
        return False
    old = boss.os_window_map.get(wid)
    config = _sliding[wid][1] if wid in _sliding else fdt.layer_shell_config_for_os_window(wid)
    if not old or not config:
        return False
    if wid in _sliding:  # reopened on the other monitor while still closing here
        _stop(wid)
        _hide_or_show(wid, False)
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
    clear_background()
    return True


def toggle(wid, visible=None, *args, **kwargs):
    if visible is None:
        visible = wid in _hidden
    if visible:
        was_hidden = wid in _hidden
        _hidden.discard(wid)
        if was_hidden:
            try:
                if _move(wid):
                    return True
            except Exception as e:
                print("dropkitty-panel:", e)
        if wid in _sliding:  # reopened halfway up
            fdt.set_layer_shell_config(wid, LayerShellConfig(**_stop(wid)))
    elif wid not in _hidden:
        _hidden.add(wid)
        try:
            if _slide_up(wid):
                return True
        except Exception as e:
            print("dropkitty-panel:", e)
    else:
        return True
    return _hide_or_show(wid, visible, *args, **kwargs)


def clear_background():
    if os.path.exists(IMAGE):
        for wid in fdt.get_boss().os_window_map:
            fdt.change_background_opacity(wid, 0.0)


def apply_options():  # a config reload, such as a theme change, resets the opacity
    _apply_options()
    clear_background()


def on_resize(boss, window, data):  # also runs when a window opens
    clear_background()


def on_load(boss, data):  # runs for every new shell, so only the first counts
    if hasattr(fdt, "dropkitty_panel"):
        return
    fdt.dropkitty_panel = True
    kitty.boss.apply_options_update = apply_options
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return
    fdt.toggle_os_window_visibility = toggle
    try:
        name = _focused()
        for wid in boss.os_window_map:
            _monitor[wid] = name
    except Exception as e:
        print("dropkitty-panel:", e)
