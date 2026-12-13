#!/bin/sh
# The translation comparison's model runs, start to finish, unattended:
# gemma4 31B, gemma4 26B-A4B and gemma3 27B translate the gold set one at a
# time, each only when the Mac has room for it; then the analysis; then the
# blind review page is started through the ajans board.
#
# Started from the board as `./ctl cevir`. It may wait for hours: a 31B model
# at Q4 with num_ctx 8192 holds about 20 GB, and on 2026-12-13 one loaded at
# its full context (32 GB) pushed the Mac into swap while other projects' heavy
# work queued. So a model starts only when
#   - at least MIN_FREE % of memory is free (kern.memorystatus_level; swap
#     "used" stays high long after the pressure ends, so it is no signal), and
#   - nothing waits for the heavy-run gate, unless it is night (01:00-07:00),
#   - and no other model is loaded in ollama.
# Each run is resumable (translate skips pages already written), so stopping
# this from the board and starting it again loses at most one page.
set -u
MIN_FREE=45
root="$(cd "$(dirname "$0")/../.." && pwd)"
main="$(cd "$root" && cd "$(git rev-parse --git-common-dir)/.." && pwd)"
cd "$root" || exit 1
bin="$root/tmp/ceviri/bin/translate"
heavy="$HOME/dev/mmdemirbas/ajans/scripts/heavy-run"

say() { echo "$(date '+%F %H:%M') $*"; }

room() {
	while :; do
		why=""
		free=$(sysctl -n kern.memorystatus_level)
		[ "$free" -lt "$MIN_FREE" ] && why="$why memory-free=$free%"
		waiting=$(cd "$HOME/dev/mmdemirbas/ajans" 2>/dev/null && ./ctl slots 2>/dev/null | sed -n 's/^Waiting (\([0-9]*\)).*/\1/p')
		hour=$(date +%H | sed 's/^0//')
		if [ "${waiting:-0}" != 0 ] && { [ "$hour" -lt 1 ] || [ "$hour" -ge 7 ]; }; then
			why="$why gate-waiting=$waiting"
		fi
		[ "$(ollama ps | wc -l)" -gt 1 ] && why="$why model-loaded"
		[ -z "$why" ] && return 0
		say "no room:$why; next look in 20 min"
		sleep 1200
	done
}

mkdir -p "$(dirname "$bin")"
go build -o "$bin" ./eval/ceviri/translate || exit 1

for spec in "gemma4:31b-it-q4_K_M gemma4-31b" "gemma4:26b-a4b-it-q4_K_M gemma4-26b" "gemma3:27b gemma3-27b"; do
	set -- $spec
	model=$1 dir="$main/arsiv/ceviri/runs/$2"
	if [ -f "$dir/run.json" ] && [ "$(ls "$dir" | grep -c '\.json$')" -ge 11 ]; then
		say "$model: all pages done, skipped"
		continue
	fi
	room
	say "$model: start (memory free $(sysctl -n kern.memorystatus_level)%)"
	"$heavy" --class background --weight 2 --label "mutercim ceviri $model" -- \
		"$bin" -model "$model" "$main/arsiv/altin-set/final" "$dir" || { say "$model: failed"; exit 1; }
	say "$model: done; loaded now: $(ollama ps | tail -n +2 | awk '{print $1}' | tr '\n' ' ')"
done

uv run eval/ceviri/analyze.py "$main/arsiv" | tee "$main/arsiv/ceviri/analyze.txt"

# The review page draws its blind letters on first load, so it starts only now
# that all three models' pages exist.
id=$(curl -sf http://127.0.0.1:7317/api/projects | python3 -c '
import json, sys
d = json.load(sys.stdin)
ps = d.get("projects", d) if isinstance(d, dict) else d
print(next((p["id"] for p in ps if p.get("name") == "mutercim"), ""))')
if [ -n "$id" ]; then
	curl -sf -X POST http://127.0.0.1:7317/api/processes -H 'content-type: application/json' \
		-d "{\"projectId\":\"$id\",\"name\":\"ceviri\"}" >/dev/null && say "review page started on the board (5471)"
else
	say "board not reachable: start the ceviri service from the board"
fi
