#!/bin/bash
# Pack data/interim/creators (raw sweep folders left out, except niconico search_raw that extra_clean.py needs) into
# <out>/part00.bin.. (4 MB each, under the artifact read_file limit) for a private backup artifact.
# Restore: cat part*.bin > c.tar.xz && tar -xJf c.tar.xz -C data/interim
set -e
OUT=${1:?usage: backup.sh <out dir>}
mkdir -p "$OUT"
cd "$(dirname "$0")/../../data/interim"
find "$OUT" -maxdepth 1 -name 'part*.bin' -delete
{ find creators -path 'creators/extra/*_raw' -prune -o -type f -print; echo creators/extra/niconico_raw/search_raw.jsonl; } |
  tar -cJf "$OUT/creators.tar.xz" -T -
cd "$OUT" && split -b 4000000 -d -a 2 creators.tar.xz part && for f in part??; do mv "$f" "$f.bin"; done
ls part*.bin | wc -l; sha256sum creators.tar.xz | cut -c1-16
