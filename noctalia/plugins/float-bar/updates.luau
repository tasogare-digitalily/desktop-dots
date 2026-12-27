--!nonstrict
-- Updates waiting. The arch-updater plugin does the checking; this copies the package list its check leaves behind.
-- It needs the copy because the original is in /tmp, where a cleanup can delete it between checks.
local px = require("./pixels.luau")
local DB = "/tmp/checkup-db-"
local COUNT = [[
export LC_ALL=C
count() { grep -v '\[ignored\]' | grep -c .; }
list="]] .. DB .. [[$(id -u)"; copy="${XDG_CACHE_HOME:-$HOME/.cache}/float-bar/packages"
# prints the count, or fails if a list is missing or broken, which pacman would count as no updates
pacman_count() {
  log=$(mktemp); found=$(timeout 10 pacman -Qu --dbpath "$1" 2>"$log" </dev/null); code=$?
  grep -qE 'does not exist|could not|failed to' "$log" && code=124; rm -f "$log"
  [ "$code" -lt 2 ] || return 1
  printf '%s\n' "$found" | count || true # no updates isn't a failure
}
mkdir -p "${copy%/*}"; exec 9>"$copy.lock"; flock -w 45 9 # each monitor's bar runs this, so take turns
if [ -d "$list/sync" ]; then
  for _ in $(seq 30); do [ -e "$list/db.lck" ] || break; sleep 1; done # a check is still running
  new="$copy.$$"; mkdir -p "$new" && ln -s /var/lib/pacman/local "$new/local"
  if cp -r "$list/sync" "$new/" 2>/dev/null && pacman_count "$new" >/dev/null; then rm -rf "$copy"; mv -T "$new" "$copy" 2>/dev/null; fi
  rm -rf "$new"
fi
n=$(pacman_count "$copy") && echo "pacman=$n"
exec 9>&-
if command -v yay >/dev/null; then
  err=$(mktemp); out=$(yay -Qua 2>"$err") || [ ! -s "$err" ] && echo "aur=$(printf '%s\n' "$out" | count)"; rm -f "$err"
fi
if command -v flatpak >/dev/null; then
  out=$(flatpak remote-ls --updates --columns=application 2>/dev/null) && echo "flatpak=$(printf '%s\n' "$out" | count)"
fi
[ -d "/usr/lib/modules/$(uname -r)" ] && echo reboot=0 || echo reboot=1]]
local counts = { pacman = 0, aur = 0, flatpak = 0, reboot = 0 } -- a source that can't be reached keeps its last count
local seen, countedAt, counting = nil, 0, false
local uid = nil

local function render()
  local total = counts.pacman + counts.aur + counts.flatpak
  local color = counts.reboot == 1 and "warning" or total > 0 and "error" or "on_surface"
  px.button("package", color, total > 0 and tostring(total) or nil)
  local rows = {}
  for _, source in { { "Pacman", counts.pacman }, { "AUR", counts.aur }, { "Flatpak", counts.flatpak } } do
    if source[2] > 0 then table.insert(rows, { source[1], tostring(source[2]) }) end
  end
  if counts.reboot == 1 then table.insert(rows, { "Kernel", "restart to finish updating" }) end
  barWidget.setTooltip(#rows > 0 and rows or "Up to date")
end

local function count()
  if counting then return false end
  counting, countedAt = true, os.time()
  counting = noctalia.runAsync(COUNT, function(r)
    counting = false
    for key, n in r.stdout:gmatch("(%a+)=(%d+)") do counts[key] = tonumber(n) end
    render()
  end, 90000)
  return counting
end

-- changes when a check finds a new list, or a package or Flatpak is installed, updated or removed
local function stamp()
  local list = noctalia.fileInfo(DB .. uid .. "/sync")
  local installed = noctalia.fileInfo("/var/lib/pacman/local")
  local parts = { list and list.mtime or 0, installed and installed.mtime or 0 }
  for _, dir in { "/var/lib/flatpak", noctalia.expandPath("~/.local/share/flatpak") } do
    local changed = noctalia.fileInfo(dir .. "/.changed")
    table.insert(parts, changed and changed.mtime or 0)
  end
  return table.concat(parts, " ")
end

function update()
  noctalia.setUpdateInterval(uid and 15000 or 200)
  if not uid then return end
  local now = stamp()
  if now ~= seen or os.time() - countedAt >= 3600 then
    if count() then seen = now end
  end
end

function onRightClick()
  noctalia.runAsync({ "noctalia", "msg", "plugin", "yuuto/arch-updater:service", "all", "check" })
  count()
end

noctalia.runAsync({ "id", "-u" }, function(r) uid = r.stdout:match("%d+") end)
render()
