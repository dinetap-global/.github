#!/usr/bin/env bash
# Puts our changes into a checkout of OpenRabbit, the current folder. Fails when one doesn't apply to its commit.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

cp "$here/dinetap.ts" src/dinetap.ts
git apply "$here/openrabbit.patch"
# An import may stand anywhere in a module, and the end is the one place that needs none of OpenRabbit's own lines.
echo "import { countsOf, issuesOf, partFailures, positionOf, postIssues } from './dinetap.js';" >> src/reviewer.ts
