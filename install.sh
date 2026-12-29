#!/usr/bin/env bash
# Launcher for tools/installer/install.py (macOS / Linux).
# Arguments are passed through.

set -euo pipefail

# Resolve repository root
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
installer_dir="$repo_root/tools/installer"
installer_script="$installer_dir/install.py"

# Check uv installation
if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' is not installed. See https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 2
fi

# Check installer script
if [[ ! -f "$installer_script" ]]; then
  echo "Error: Installer script not found: $installer_script" >&2
  exit 3
fi

# Run installer
exec uv run --project "$installer_dir" "$installer_script" "$@"
