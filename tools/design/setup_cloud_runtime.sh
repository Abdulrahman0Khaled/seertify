#!/usr/bin/env bash
# Optional isolated renderer; the web app retains readable text marks without it.
set -euo pipefail
project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
/usr/bin/python3 -m venv "$project_root/.runtime/wordcloud-venv"
"$project_root/.runtime/wordcloud-venv/bin/pip" install -r "$project_root/tools/design/requirements.txt"
"$project_root/.runtime/wordcloud-venv/bin/python" -c 'import nltk; nltk.download("stopwords", quiet=True, raise_on_error=True)'
