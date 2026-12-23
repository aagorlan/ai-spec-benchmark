#!/bin/sh
set -eu
mkdir -p "$HOME" "$CODEX_HOME"
test "$(id -u)" != 0
test ! -e /var/run/docker.sock
test ! -e /workspace
test ! -e "$CODEX_HOME/auth.json"
test -z "${GH_TOKEN:-}${GITHUB_TOKEN:-}${OPENAI_API_KEY:-}"
python -I -c 'import socket; assert {x[1] for x in socket.if_nameindex()} == {"lo"}'
git init -q -b main
git config user.name aagorlan
git config user.email 100895849+aagorlan@users.noreply.github.com
cat > TASK.md
test -s TASK.md
case "$1" in
  brief|text) ;;
  openspec)
    openspec init . --tools codex --force
    test -d openspec
    test -f "$HOME/.agents/skills/openspec-propose/SKILL.md"
    ;;
  speckit)
    specify init --here --force --non-interactive --integration codex --integration-options=--skills --script sh
    test -d .specify
    test -f .agents/skills/speckit-implement/SKILL.md
    ;;
  *) exit 2 ;;
esac
git add -f .
git commit -qm 'Условия задачи'
test -z "$(git remote)"
test "$(git rev-list --all --count)" = 1
git status --porcelain
sha256sum TASK.md
