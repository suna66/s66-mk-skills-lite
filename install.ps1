# Launcher for tools/installer/install.py (Windows PowerShell).
# Arguments are passed through.

$ErrorActionPreference = 'Stop'

# Check uv installation
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    [Console]::Error.WriteLine(
        "Error: 'uv' is not installed. See https://docs.astral.sh/uv/getting-started/installation/"
    )
    exit 2
}

# Resolve installer directory
$installerDir = Join-Path $PSScriptRoot 'tools\installer'
$installerScript = Join-Path $installerDir 'install.py'

# Check installer script
if (-not (Test-Path -LiteralPath $installerScript -PathType Leaf)) {
    [Console]::Error.WriteLine(
        "Error: Installer script not found: $installerScript"
    )
    exit 3
}

# Run installer
uv run --project $installerDir $installerScript @args

# Propagate exit code
exit $LASTEXITCODE
