#!/usr/bin/env bash
# For a clean installation: npm ci --prefix tests
# tests/node_modules/.bin/playwright install --with-deps chromium firefox webkit
# Provide the application/studio Python dependencies in an active venv.
# The live-provider test additionally requires RESUME_VERIFY_LIVE_AI=true.
set -eu
cd "$(dirname "$0")/.."
export NODE_PATH="${NODE_PATH:+$NODE_PATH:}$PWD/tests/node_modules:$PWD/node_modules:/tmp/pwtest/node_modules"
if [[ -z ${AXE_SOURCE:-} ]]; then
    axe=$(node -p "require.resolve('axe-core/axe.min.js')" 2>/dev/null || true)
    if [[ ! -f $axe ]]; then
        for axe in "$HOME"/.npm/_npx/*/node_modules/axe-core/axe.min.js; do
            [[ -f $axe ]] && break
        done
    fi
    if [[ -f $axe ]]; then export BROWSER_AXE_SOURCE="$axe"; fi
fi

if [[ -z ${RESUME_BROWSER_PYTHON:-} ]]; then
    for python in "${VIRTUAL_ENV:-$PWD/.venv}/bin/python" /tmp/seertify-venv/bin/python "$PWD/.runtime/resume-venv/bin/python" python3; do
        if command -v "$python" >/dev/null; then
            export RESUME_BROWSER_PYTHON="$python"
            break
        fi
    done
fi

cache=${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}
# Prefer the revision Playwright was installed for. The cache may also contain
# binaries for another architecture, so check that Chrome can actually start.
if [[ -z ${PLAYWRIGHT_CHROMIUM_EXECUTABLE:-} ]]; then
    preferred=$(node -p "require('@playwright/test').chromium.executablePath()" 2>/dev/null || true)
    while IFS= read -r chrome; do
        if [[ -x $chrome ]] && "$chrome" --version >/dev/null 2>&1; then
            export PLAYWRIGHT_CHROMIUM_EXECUTABLE="$chrome"
            break
        fi
    done < <(printf '%s\n' "$preferred"; find "$cache" -path '*/chromium-*/*/chrome' -print 2>/dev/null | sort -Vr)
fi

for engine in firefox webkit; do
    variable=PLAYWRIGHT_${engine^^}_EXECUTABLE
    [[ -z ${!variable:-} ]] || continue
    executable=$(node -p "require('@playwright/test').$engine.executablePath()" 2>/dev/null || true)
    if [[ ! -x $executable ]]; then
        case $engine in
            firefox) pattern='*/firefox-*/firefox/firefox' ;;
            webkit) pattern='*/webkit-*/pw_run.sh' ;;
        esac
        executable=$(find "$cache" -path "$pattern" -print 2>/dev/null | sort -Vr | head -1)
    fi
    if [[ -x $executable ]]; then export "$variable=$executable"; fi
done

export BROWSER_ARTIFACT_ROOT
BROWSER_ARTIFACT_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/seertify-browser.XXXXXXXX")
printf 'Logs: %s\n' "$BROWSER_ARTIFACT_ROOT"
passed=0
total=0
for script in tests/browser_*.cjs; do
    name=${script##*/}
    [[ $name == browser_helpers.cjs ]] && continue
    total=$((total+1))
    log="$BROWSER_ARTIFACT_ROOT/${name%.cjs}.log"
    if timeout -k 10s "${BROWSER_SCRIPT_TIMEOUT:-15m}" node "$script" >"$log" 2>&1; then
        printf 'PASS %s\n' "$name"
        passed=$((passed+1))
    else
        status=$?
        if [[ $status == 124 ]]; then
            error="timeout after ${BROWSER_SCRIPT_TIMEOUT:-15m}"
        else
            error=$(awk '
                /^([[:alnum:]_.]+Error|[[:alnum:]_.]+Exception):/ { print; found=1; exit }
                /(^|> )Error:|^AssertionError |^browserType\.launch:|^locator\./ {
                    if (!first) { sub(/^<ref \*[0-9]+> /, ""); first=$0 }
                }
                END { if (!found && first) print first }
            ' "$log")
            [[ -n $error ]] || error=$(awk 'NF {print; exit}' "$log")
        fi
        printf 'FAIL %s — %s\n' "$name" "${error:-exit $status}"
    fi
done
printf 'PASS %d/%d\n' "$passed" "$total"
[[ $total -gt 0 && $passed -eq $total ]]
