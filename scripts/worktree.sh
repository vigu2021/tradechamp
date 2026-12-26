#!/usr/bin/env bash
# Makes and removes a builder's worktree: an extra folder of this repo, with its own branch, databases and ports.
#
#   scripts/worktree.sh new <issue>-<slug> [spec file]
#   scripts/worktree.sh remove <w2|w3|w4>
#
# The folder is a numbered slot, and everything else follows from the number: w2 has the databases tradechamp_w2 and
# tradechamp_w2_test, Valkey database 2, the web app on port 3002 and the API on 8002. The tests check it (WORKTREE_SLOTS
# in backend/tests/support/helpers.py), and .claude/launch.json has the ports, so a new slot goes in all three.
set -euo pipefail

SLOTS=(2 3 4)
BIG_PICTURE_SPEC="docs/specs/2026-12-18-tradechamp-v1.md"

# The main folder, even when this runs from a worktree's copy of the script.
MAIN_FOLDER="$(dirname "$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --path-format=absolute --git-common-dir)")"
WORKTREES_FOLDER="$MAIN_FOLDER/.claude/worktrees"

# These would win over the new worktree's backend/.env, and send its migrations to another database.
unset DATABASE_URL VALKEY_URL PGHOSTADDR database_url valkey_url

main() {
  local command="${1:-}" argument_count="$#"

  # One run at a time: a removal still cleaning up would wipe the slot a new worktree had just taken.
  mkdir -p "$WORKTREES_FOLDER"
  exec {lock}<"$WORKTREES_FOLDER"
  flock "$lock"

  if [[ "$command" == "new" && ("$argument_count" -eq 2 || "$argument_count" -eq 3) ]]; then
    new_worktree "$2" "${3:-}"
  elif [[ "$command" == "remove" && "$argument_count" -eq 2 ]]; then
    remove_worktree "$2"
  else
    fail "Usage: scripts/worktree.sh new <issue>-<slug> [spec file] | remove <w2|w3|w4>"
  fi
}

new_worktree() {
  local branch="$1" spec_file="$2" slot folder start_commit
  [[ "$branch" =~ ^[0-9]+-[a-z0-9-]+$ ]] || fail "The branch must look like 42-short-slug; got '$branch'"
  if [[ -n "$spec_file" ]]; then
    [[ -f "$spec_file" ]] || fail "No spec file at $spec_file"
    spec_file="$(realpath "$spec_file")"
  fi
  cd "$MAIN_FOLDER"
  ! git show-ref --quiet "refs/heads/$branch" || fail "The branch $branch already exists"

  step "Fetching master"
  git fetch --quiet origin master
  start_commit="$(git rev-parse origin/master)"

  slot="$(claim_slot)"
  folder="$WORKTREES_FOLDER/w$slot"
  trap 'echo "Stopped half way. Undo it with: scripts/worktree.sh remove '"w$slot && git update-ref -d refs/heads/$branch $start_commit"'" >&2' EXIT

  step "Creating the worktree $folder"
  git worktree add --quiet --no-track -b "$branch" "$folder" "$start_commit"

  step "Creating its databases and emptying its Valkey"
  docker compose exec -T postgres createdb --username tradechamp "tradechamp_w$slot"
  docker compose exec -T postgres createdb --username tradechamp "tradechamp_w${slot}_test"
  # A removal that stopped half way can leave logins behind, and they would match users of the new database.
  empty_valkey "$slot"

  step "Writing its settings and copying the specs"
  write_settings "$slot" "$folder"
  mkdir -p "$folder/docs/specs"
  cp "$BIG_PICTURE_SPEC" ${spec_file:+"$spec_file"} "$folder/docs/specs/"

  step "Installing the backend and running its migrations"
  (cd "$folder/backend" && uv sync --quiet --locked && uv run alembic upgrade head)

  step "Installing the web app"
  (cd "$folder/web" && bun install --frozen-lockfile)

  trap - EXIT
  step "Ready: $folder, on the branch $branch"
  echo "Web app: http://w$slot.localhost:300$slot (start backend-w$slot and web-w$slot from a session in that folder)"
}

remove_worktree() {
  local name="$1" slot folder
  slot="$(slot_of "$name")"
  folder="$WORKTREES_FOLDER/$name"
  cd "$MAIN_FOLDER"
  refuse_while_the_app_runs "$slot"

  if [[ -e "$folder/.git" ]]; then
    refuse_to_lose_specs "$folder"
    # Git refuses if anything is uncommitted, and then nothing below runs.
    git worktree remove "$folder"
  elif [[ -d "$folder" ]]; then
    rmdir "$folder"
  fi
  # Forgets a worktree whose folder was deleted by hand; git would refuse to reuse its place.
  git worktree prune

  step "Deleting its databases and Valkey data"
  docker compose exec -T postgres dropdb --if-exists --username tradechamp "tradechamp_w$slot"
  docker compose exec -T postgres dropdb --if-exists --username tradechamp "tradechamp_w${slot}_test"
  empty_valkey "$slot"

  step "Removed $name. Its branch is still there"
}

claim_slot() {
  local slot
  for slot in "${SLOTS[@]}"; do
    if mkdir "$WORKTREES_FOLDER/w$slot" 2>/dev/null; then
      echo "$slot"
      return
    fi
  done
  fail "Every slot is taken (${SLOTS[*]/#/w}). Remove one with: scripts/worktree.sh remove <name>"
}

# Prints the slot number of a worktree's name, and refuses any name but a slot's.
slot_of() {
  local name="$1" slot
  for slot in "${SLOTS[@]}"; do
    if [[ "$name" == "w$slot" ]]; then
      echo "$slot"
      return
    fi
  done
  fail "The worktree must be one of: ${SLOTS[*]/#/w}; got '$name'"
}

empty_valkey() {
  local slot="$1"
  docker compose exec -T valkey valkey-cli -n "$slot" flushdb
  docker compose exec -T valkey-test valkey-cli -n "$slot" flushdb
}

# Starts from .env.example, never the main folder's .env, which may hold real secrets.
write_settings() {
  local slot="$1" folder="$2" changed_lines
  sed \
    -e "s|^WEB_ORIGIN=.*|WEB_ORIGIN=http://w$slot.localhost:300$slot|" \
    -e "/^DATABASE_URL=/s|/tradechamp\$|/tradechamp_w$slot|" \
    -e "/^VALKEY_URL=/s|/0\$|/$slot|" \
    -e "/^TEST_DATABASE_URL=/s|/tradechamp_test\$|/tradechamp_w${slot}_test|" \
    -e "/^TEST_VALKEY_URL=/s|/0\$|/$slot|" \
    "$folder/backend/.env.example" >"$folder/backend/.env"

  # A line that no longer matches would leave this worktree on the main folder's data.
  changed_lines="$(comm -13 <(sort "$folder/backend/.env.example") <(sort "$folder/backend/.env") | wc -l)"
  [[ "$changed_lines" -eq 5 ]] || fail "backend/.env.example has changed: update write_settings in scripts/worktree.sh"

  echo "BACKEND_URL=http://127.0.0.1:800$slot" >"$folder/web/.env.development.local"
}

# A running dev server keeps writing files, which leaves the folder half deleted.
refuse_while_the_app_runs() {
  local slot="$1" port
  for port in "300$slot" "800$slot"; do
    if (: <"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
      fail "Something still runs on port $port: stop w$slot's app first"
    fi
  done
}

# Specs and plans are gitignored, so git would delete them without a word.
refuse_to_lose_specs() {
  local folder="$1" file unsaved=""
  while IFS= read -r file; do
    cmp --silent "$folder/$file" "$MAIN_FOLDER/$file" || unsaved+="  $file"$'\n'
  done < <(cd "$folder" && find docs/specs docs/plans -type f 2>/dev/null)
  [[ -z "$unsaved" ]] || fail "Copy these to the main folder or delete them first; they differ from its copies:"$'\n'"$unsaved"
}

step() {
  echo "==> $1"
}

fail() {
  echo "$1" >&2
  exit 1
}

main "$@"
