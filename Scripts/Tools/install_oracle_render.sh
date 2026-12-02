#!/usr/bin/env bash
# Install the project tools and optional local immutable render fixtures.
set -euo pipefail
scripts=$(cd "$(dirname "$0")/.." && pwd -P)
prefix="${OOS_RENDER_PREFIX:-$HOME/.local}"
channel_root="${OOS_YAZE_HOME:-$HOME/.local/yaze}"
release="$prefix/share/oracle-render/releases/$(git -C "$scripts" rev-parse HEAD)"
stage=$(mktemp -d "${TMPDIR:-/tmp}/oracle-render.XXXXXX")
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/Scripts/Tools" "$stage/Scripts/QA" "$prefix/bin" "$(dirname "$release")"
install -m 755 "$scripts/Tools/oracle_render.py" "$stage/Scripts/Tools/"
install -m 755 "$scripts/QA/qualify_render_channel.py" "$stage/Scripts/QA/"
if [[ -d "$release" ]]; then
  cmp "$stage/Scripts/Tools/oracle_render.py" "$release/Scripts/Tools/oracle_render.py"
  cmp "$stage/Scripts/QA/qualify_render_channel.py" "$release/Scripts/QA/qualify_render_channel.py"
else
  mv "$stage" "$release"
fi
python3 - "$prefix" "$release" <<'PY'
from pathlib import Path
import os, sys, tempfile
prefix, release = map(Path, sys.argv[1:])
for dest, src in [(release.parent.parent / "current", release),
                  (prefix / "bin/oracle-render", release.parent.parent / "current/Scripts/Tools/oracle_render.py")]:
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        link = Path(folder) / "link"
        link.symlink_to(src)
        os.replace(link, dest)
PY
if [[ $# -eq 1 ]]; then
  fixtures=$(python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).resolve(strict=True))' "$1")
  for channel in daily dev; do
    dest="$channel_root/$channel/verify-render"
    mkdir -p "$(dirname "$dest")"
    if [[ -e "$dest" ]] && ! grep -qF '# Managed by install_oracle_render.sh' "$dest"; then
      echo "An existing verification hook needs to be composed with Oracle checks: $dest" >&2
      exit 1
    fi
    temp=$(mktemp "$channel_root/$channel/.verify-render.XXXXXX")
    {
      echo '#!/usr/bin/env bash'
      echo '# Managed by install_oracle_render.sh'
      printf 'exec python3 %q "$1" %q\n' "$prefix/share/oracle-render/current/Scripts/QA/qualify_render_channel.py" "$fixtures"
    } > "$temp"
    chmod 755 "$temp"
    mv "$temp" "$dest"
  done
fi
