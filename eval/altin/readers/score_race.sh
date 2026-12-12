#!/bin/bash
# Score every reader of the 2026-12-12 reading race, per book and over all pages.
#
#   eval/altin/readers/score_race.sh [ARSIV]      (default arsiv/altin-set)
#
# Writes ARSIV/scores/race-2026-12-12/<reader>-{anfas,riyaz,all}.json and the
# score.py tables to <reader>.txt beside them. A reader is a directory of
# <page>.txt files; its name (the part before '=') is what score.py checks
# against each reference's sources, so a reader that built a page is flagged.
set -euo pipefail
A=${1:-arsiv/altin-set}
S=$A/scores/race-2026-12-12
mkdir -p "$S"
anfas=(anfas1-011 anfas1-200 anfas1-305 anfas1-389 anfas2-400 anfas2-569)
riyaz=(riyaz-116 riyaz-121 riyaz-130 riyaz-139)
readers=(
	"glyph=$A/sources/glyph"
	"claude=$A/sources/claude"
	"gemini=$A/readers/gemini"
	"paddleocr-vl-1.8=$A/readers/paddleocr-vl-1.8"
	"qari-v0.3=$A/readers/qari-v0.3"
	"qari-v0.3-notags=$A/readers/qari-v0.3-notags"
)
here=$(dirname "$0")
for entry in "${readers[@]}"; do
	name=${entry%%=*}
	dir=${entry#*=}
	[ -d "$dir" ] || { echo "skip $name: no $dir"; continue; }
	{
		for book in anfas riyaz all; do
			case $book in
				anfas) pages=("${anfas[@]}") ;;
				riyaz) pages=("${riyaz[@]}") ;;
				all) pages=("${anfas[@]}" "${riyaz[@]}") ;;
			esac
			echo "== $name $book"
			uv run -q "$here/../score.py" "$A" "$dir" --reader-name "$name" --pages "${pages[@]}" \
				--json "$S/$name-$book.json"
		done
	} >"$S/$name.txt"
	echo "$name: $S/$name.txt"
done
