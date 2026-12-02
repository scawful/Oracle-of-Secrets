# Sourced by Build/Run and the shell build. Explicit tool overrides remain supported.
oos_find_z3ed() {
  local locator_dir
  locator_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)" || return 1
  python3 "$locator_dir/../Tools/oracle_render.py" which
}
