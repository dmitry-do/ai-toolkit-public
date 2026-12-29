#!/bin/zsh
# Write a LaunchDaemon plist that sets iogpu.wired_limit_mb, vm.global_user_wire_limit and
# vm.user_wire_limit at every boot, and print the sudo commands that install it. The two user-wire
# limits (bytes) move with the GPU cap: macOS caps what one process may wire at about 85% of RAM
# (116.8 GB on 128 GB), and sushi's streamed packs (DeepSeek-V4.1) slow down or hang the Mac
# under that lower cap. This script never runs sudo itself: the user runs the printed lines
# (in Claude Code: type `! ` before each one).
#   gpu_limit.sh MB [OUT_DIR]      e.g. gpu_limit.sh 30720   (36 GB Mac: RAM minus 6 GiB)
# The plist goes to OUT_DIR (default: current folder) as com.local.iogpu-wired-limit.plist.
# Undo: sudo launchctl bootout system/com.local.iogpu-wired-limit; sudo rm the plist;
#       sudo sysctl iogpu.wired_limit_mb=0 (0 = macOS default); restart for the default wire limits.
emulate -L zsh
MB="$1"; OUT="${2:-.}"
[[ "$MB" == <-> ]] || { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 2 }
ram_mb=$(( $(sysctl -n hw.memsize) / 1048576 ))
(( MB < ram_mb - 4096 )) || { echo "gpu_limit: $MB MB leaves under 4 GiB of $ram_mb MB for macOS; refusing" >&2; exit 1 }
WIRE=$(( MB * 1048576 ))
P="$OUT/com.local.iogpu-wired-limit.plist"
cat > "$P" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.local.iogpu-wired-limit</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/sbin/sysctl</string>
        <string>iogpu.wired_limit_mb=$MB</string>
        <string>vm.global_user_wire_limit=$WIRE</string>
        <string>vm.user_wire_limit=$WIRE</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
EOF
plutil -lint "$P" >/dev/null || { echo "gpu_limit: plist failed plutil -lint" >&2; exit 1 }
cat <<EOF
Wrote ${P:A}. Run these (each asks for your password):

  sudo sysctl iogpu.wired_limit_mb=$MB vm.global_user_wire_limit=$WIRE vm.user_wire_limit=$WIRE
  sudo install -m 644 -o root -g wheel ${(q)P:A} /Library/LaunchDaemons/
  sudo launchctl bootout system/com.local.iogpu-wired-limit 2>/dev/null; sudo launchctl bootstrap system /Library/LaunchDaemons/com.local.iogpu-wired-limit.plist

The first line applies the limits now; the other two make them survive a reboot (the bootout
removes an older copy of the daemon, if one is loaded).
Check: sysctl iogpu.wired_limit_mb vm.global_user_wire_limit vm.user_wire_limit
       (should print $MB, $WIRE and $WIRE)
EOF
