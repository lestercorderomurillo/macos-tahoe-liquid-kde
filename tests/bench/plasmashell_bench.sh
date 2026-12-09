#!/bin/sh
# Measures plasmashell CPU time, wakeups and RSS over a window.
# Usage: tests/bench/plasmashell_bench.sh [seconds] [label]
# Run several times and keep the median: the result depends on system load.
set -eu
DUR="${1:-60}"
LABEL="${2:-idle}"
PID="$(pgrep -u "$(id -u)" -x plasmashell | head -n1 || true)"
[ -n "$PID" ] || { echo "plasmashell not running" >&2; exit 1; }
HZ="$(getconf CLK_TCK)"
ticks() { awk '{print $14+$15}' "/proc/$PID/stat"; }
rss() { awk '/^VmRSS/{print $2}' "/proc/$PID/status"; }
ctx() { awk '/^voluntary_ctxt_switches/{v=$2}/^nonvoluntary_ctxt_switches/{n=$2}END{print v+n}' "/proc/$PID/status"; }
t0="$(ticks)"; c0="$(ctx)"; r0="$(rss)"
sleep "$DUR"
t1="$(ticks)"; c1="$(ctx)"; r1="$(rss)"
awk -v l="$LABEL" -v d="$DUR" -v t="$((t1 - t0))" -v hz="$HZ" -v c="$((c1 - c0))" -v r0="$r0" -v r1="$r1" \
  'BEGIN{printf "%s\tdur=%ss\tcpu=%.2f%%\tcpu_s=%.2f\twakeups/s=%.0f\trss_start=%.0fMiB\trss_end=%.0fMiB\n", l, d, 100*t/hz/d, t/hz, c/d, r0/1024, r1/1024}'
