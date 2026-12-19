# Bare python may resolve to a pyenv-win shim slower than the hook timeout or to
# the Microsoft Store alias that exits 9009, so skip both. The hook payload on
# standard input passes through to the guard.
$py = Get-Command python.exe, python3.exe, python3, python -All -CommandType Application -ErrorAction Ignore |
    Where-Object Source -NotMatch 'pyenv-win|WindowsApps' |
    Select-Object -First 1 -ExpandProperty Source
if (-not $py) {
    [Console]::Error.WriteLine('Hook blocked: no usable Python interpreter found.')
    exit 2
}
$ErrorActionPreference = 'Stop'
try {
    & $py (Join-Path $PSScriptRoot 'git_guard.py')
} catch [System.Management.Automation.ApplicationFailedException] {
    [Console]::Error.WriteLine('Hook blocked: Python could not start.')
    exit 2
}
exit $LASTEXITCODE
