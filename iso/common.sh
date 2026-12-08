#!/usr/bin/env bash
# Shared helpers for the ISO test scripts. Source this from scripts in iso/.
#
# The project writes finished ISOs to <repo>/iso/out; older builds put them in
# iso/out next to these scripts. Accept either, newest first, and honour the
# same SESSION_SRC_DIR / ISO_OUT_DIR overrides that build.sh uses.

find_latest_iso() {
    local iso_dir=$1
    local src_dir=${SESSION_SRC_DIR:-$(cd -- "$iso_dir/.." && pwd)}
    local out_dir=${ISO_OUT_DIR:-$src_dir/iso/out}
    # sed (not head) so find does not get SIGPIPE under `set -o pipefail`.
    find "$out_dir" "$iso_dir/out" -maxdepth 1 -name '*.iso' \
        -printf '%T@ %p\n' 2>/dev/null | sort -rn | sed -n '1s/^[^ ]* //p'
}
