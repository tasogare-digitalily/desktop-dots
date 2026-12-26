#!/usr/bin/env bash
# Switches kouryuudou's login screen from GDM to noctalia-greeter, with this folder's
# look and fonts. Needs the greetd and noctalia-greeter packages. Takes effect at the
# next restart; the running session is left alone. Safe to run again.
#
# To go back, from a console (Ctrl+Alt+F3) if need be:
#   sudo systemctl disable greetd && sudo systemctl enable gdm && sudo reboot
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" = 0 ] || exec sudo bash "$here/install.sh"

[ -x /usr/bin/noctalia-greeter-session ] || { echo "Install greetd and noctalia-greeter first."; exit 1; }
getent passwd greeter >/dev/null || { echo "There's no greeter user; is greetd installed?"; exit 1; }
font="$here/../../.local/share/fonts/CozetteJP.ttf"
[ -f "$font" ] || { echo "Missing $font"; exit 1; }

# greetd starts the greeter, with Japanese dates and the fonts here
mkdir -p /etc/greetd
conf=/etc/greetd/config.toml
if [ -e "$conf" ] && [ ! -e "$conf.previous" ]; then cp -a "$conf" "$conf.previous"; fi
cat > "$conf" <<'CONF'
[terminal]
vt = 1

[default_session]
command = "env LC_TIME=ja_JP.UTF-8 FONTCONFIG_FILE=/etc/greetd/fonts.conf /usr/bin/noctalia-greeter-session"
user = "greeter"
CONF
chmod 644 "$conf"
install -m 644 "$here/fonts.conf" /etc/greetd/fonts.conf
install -D -m 644 "$font" /usr/local/share/fonts/CozetteJP.ttf
fc-cache /usr/local/share/fonts

# the greeter's own settings
systemd-tmpfiles --create noctalia-greeter.conf || true
/usr/bin/noctalia-greeter-apply-appearance --setup-system
live=/var/lib/noctalia-greeter/greeter.toml
if [ -e "$live" ]; then cp -a "$live" "$live.previous"; fi
install -o greeter -g "$(id -gn greeter)" -m 644 "$here/greeter.toml" "$live"

# unlock the keyring at login, as GDM does. The leading - skips it if the module is missing.
pam=/etc/pam.d/greetd
if [ ! -e "$pam" ] && [ -e /usr/lib/pam.d/greetd ]; then cp /usr/lib/pam.d/greetd "$pam"; fi
if [ -e "$pam" ] && ! grep -q pam_gnome_keyring "$pam"; then
  cp -a "$pam" "$pam.previous"
  printf '%s\n' '-auth      optional   pam_gnome_keyring.so' '-session   optional   pam_gnome_keyring.so auto_start' >> "$pam"
fi

# greetd starts sessions on the bare console, where Hyprland's messages would flash up
dir=/usr/local/share/wayland-sessions
mkdir -p "$dir"
sed 's|^Exec=.*|Exec=/usr/bin/systemd-cat --identifier=hyprland /usr/bin/start-hyprland|' \
  /usr/share/wayland-sessions/hyprland.desktop > "$dir/hyprland.desktop"
chmod 644 "$dir/hyprland.desktop"

# swap the login screens for the next start
systemctl disable gdm
if ! systemctl enable greetd; then
  systemctl enable gdm
  echo "Couldn't enable greetd, so GDM is still the login screen."; exit 1
fi
echo "Done. Restart to see it."
