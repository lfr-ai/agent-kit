#!/usr/bin/env bash
# Bare python may resolve on Windows to a pyenv-win shim slower than the hook
# timeout or to the Microsoft Store alias that exits 9009, so skip both.
py=$(type -aP python3 python 2>/dev/null | grep -v -i -e pyenv-win -e /WindowsApps/ | head -n 1)
if [ ! -x "$py" ]; then
    printf '%s\n' 'Hook blocked: no usable Python interpreter found.' >&2
    exit 2
fi
"$py" "${0%/*}/git_guard.py"
status=$?
case $status in
    126|127)
        printf '%s\n' 'Hook blocked: Python could not start.' >&2
        exit 2 ;;
esac
exit "$status"
