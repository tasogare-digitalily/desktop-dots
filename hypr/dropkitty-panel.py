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
# Rounds its bottom corners. Neither Hyprland nor kitty can do that to a panel, so this draws
# a background image with round corners, in the theme's colour and with dropkitty's opacity,
# and hides kitty's own background, which would fill them in. It's redrawn when the theme or
# the size changes.
import json
import os
import struct
import subprocess
import zlib

import kitty.boss
import kitty.fast_data_types as fdt
from kitty.types import LayerShellConfig

DURATION = 0.55  # seconds, how long Hyprland takes to move it (layersIn in hyprland.lua)
BAR = 48  # extra logical pixels, to clear the bar
RADIUS = 16  # logical pixels
IMAGE = os.path.expanduser("~/.cache/dropkitty/background.png")

_hide_or_show = fdt.toggle_os_window_visibility
_apply_options = kitty.boss.apply_options_update
_sliding = {}  # os window id -> (timer, its normal settings)
_hidden = set()
_monitor = {}  # os window id -> monitor it's on
_drawn = {}  # os window id -> what its background was drawn with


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
    _drawn.pop(wid, None)
    draw_backgrounds()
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


def _image(width, height, radius, rgb, alpha):
    """A PNG of one colour with round bottom corners."""
    color = bytes(rgb)
    rows = [b"\0" + (color + bytes([alpha])) * width] * (height - radius)
    for y in range(radius):
        # how much of each pixel in the corner is inside the circle
        inside = [min(1, max(0, radius + 0.5 - ((radius - x - 0.5) ** 2 + (y + 0.5) ** 2) ** 0.5)) for x in range(radius)]
        left = [color + bytes([round(alpha * i)]) for i in inside]
        rows.append(b"\0" + b"".join(left) + (color + bytes([alpha])) * (width - 2 * radius) + b"".join(reversed(left)))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows), 1)) + chunk(b"IEND", b"")


def draw_backgrounds(again=False):
    boss, opts = fdt.get_boss(), fdt.get_options()
    color = opts.background
    for wid in boss.os_window_map:
        try:
            size = fdt.get_os_window_size(wid)
            width, height = size["framebuffer_width"], size["framebuffer_height"]
            look = (width, height, (color.red, color.green, color.blue), round(opts.background_opacity * 255))
            radius = round(RADIUS * width / size["width"])
            if width < 2 * radius or height < radius:
                continue
            if again or _drawn.get(wid) != look:
                png = _image(width, height, radius, look[2], look[3])
                with open(IMAGE + ".tmp", "wb") as f:  # what it starts with next time
                    f.write(png)
                os.replace(IMAGE + ".tmp", IMAGE)
                boss.set_background_image(IMAGE, (wid,), False, "scaled", png)
                _drawn[wid] = look
            fdt.change_background_opacity(wid, 0.0)
        except Exception as e:
            print("dropkitty-panel:", e)


def apply_options():  # a config reload, such as a theme change, resets the opacity
    _apply_options()
    draw_backgrounds(True)


def on_resize(boss, window, data):  # also runs when a window opens
    draw_backgrounds()


def on_load(boss, data):  # runs for every new shell, so only the first counts
    if hasattr(fdt, "dropkitty_panel"):
        return
    fdt.dropkitty_panel = True
    os.makedirs(os.path.dirname(IMAGE), exist_ok=True)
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
