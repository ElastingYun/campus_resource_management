#!/usr/bin/env bash
# Run only as the constrained builder. No service management or Git credentials.
set -euo pipefail
[[ "$(id -un)" == d06build && "$1" =~ ^[0-9a-f]{40}$ ]]
export HOME="$PWD" PATH=/opt/d06build-tools/bin:/usr/bin:/bin
export GIT_TERMINAL_PROMPT=0 GIT_CONFIG_NOSYSTEM=1
git init --quiet source
cd source
git -c http.version=HTTP/1.1 fetch --depth=1 --no-tags --quiet \
  https://github.com/ElastingYun/campus_resource_management.git refs/heads/main
[[ "$(git rev-parse FETCH_HEAD)" == "$1" ]]
git checkout --quiet --detach FETCH_HEAD
mkdir -p ../candidate/frontend
git archive "$1" backend database infra | tar -xf - -C ../candidate
cd frontend
npm ci --no-audit --no-fund --ignore-scripts --fetch-retries=2 --fetch-timeout=35000
VITE_CAMPUS_LOCAL_SYSTEM=1 npm run build
cp -R dist ../../candidate/frontend/
