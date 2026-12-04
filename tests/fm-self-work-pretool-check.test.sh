#!/usr/bin/env bash
# Behavior tests for the primary-session self-work guard: the tracked hook
# registration and the PreToolUse classifier that stops the firstmate primary
# from writing into projects/ or into a crewmate's worktree copy.
set -u

# shellcheck source=tests/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

CHECK="$ROOT/bin/fm-self-work-pretool-check.sh"
TMP_ROOT=$(fm_test_tmproot fm-self-work-pretool-tests)
FAKE_HOME="$TMP_ROOT/home"
PRIMARY="$TMP_ROOT/primary"
STATE="$PRIMARY/state"
OUT="$TMP_ROOT/out"
ERR="$TMP_ROOT/err"
WORKER="$FAKE_HOME/.treehouse/pool/worker-1"
SCRATCH="$TMP_ROOT/scratch"

mkdir -p "$PRIMARY/bin" "$STATE" "$PRIMARY/projects/app/src" "$FAKE_HOME/.treehouse/pool" "$SCRATCH"
printf '# fixture\n' > "$PRIMARY/AGENTS.md"
printf 'x\n' > "$PRIMARY/projects/app/src/a.txt"
git -C "$PRIMARY" init -q
git -C "$PRIMARY" config user.name fixture
git -C "$PRIMARY" config user.email fixture@example.test
git -C "$PRIMARY" add AGENTS.md
git -C "$PRIMARY" commit -qm fixture
git -C "$PRIMARY" worktree add -q -b fixture-worker "$WORKER"
mkdir -p "$WORKER/bin" "$WORKER/state"

# json <tool> <key> <value> builds one PreToolUse payload with a cwd.
payload() {
  local tool=$1 key=$2 value=$3 cwd=${4:-$PRIMARY}
  jq -cn --arg t "$tool" --arg k "$key" --arg v "$value" --arg c "$cwd" \
    '{tool_name:$t, cwd:$c, tool_input:{($k):$v}}'
}

# run_payload <root> <json> [ENV=value ...]
run_payload() {
  local root=$1 json=$2 rc=0
  shift 2
  : > "$OUT"
  : > "$ERR"
  printf '%s' "$json" \
    | env HOME="$FAKE_HOME" FM_ROOT_OVERRIDE="$root" FM_HOME="$root" FM_STATE_OVERRIDE="$root/state" "$@" \
      "$CHECK" --claude > "$OUT" 2> "$ERR" || rc=$?
  return "$rc"
}

expect_allow() {
  local label=$1 json=$2 rc=0
  shift 2
  run_payload "$PRIMARY" "$json" "$@" || rc=$?
  [ "$rc" -eq 0 ] || fail "$label must allow, got exit $rc: $(cat "$ERR")"
  [ ! -s "$OUT" ] || fail "$label allow wrote stdout: $(cat "$OUT")"
  [ ! -s "$ERR" ] || fail "$label allow wrote stderr: $(cat "$ERR")"
}

expect_deny() {
  local label=$1 json=$2 rc=0
  shift 2
  run_payload "$PRIMARY" "$json" "$@" || rc=$?
  [ "$rc" -eq 2 ] || fail "$label must deny with exit 2, got $rc"
  [ ! -s "$OUT" ] || fail "$label deny wrote stdout: $(cat "$OUT")"
  jq -e '.hookSpecificOutput.hookEventName == "PreToolUse" and .hookSpecificOutput.permissionDecision == "deny"' "$ERR" >/dev/null 2>&1 \
    || fail "$label deny omitted Claude's permission decision: $(cat "$ERR")"
  jq -e '.systemMessage | startswith("[self-work] це робота воркера: bin/fm-spawn.sh")' "$ERR" >/dev/null 2>&1 \
    || fail "$label deny message lost its code or its route: $(jq -r '.systemMessage' "$ERR")"
}

bash_payload() { payload Bash command "$1" "${2:-$PRIMARY}"; }

test_file_tools_are_denied_in_projects_and_copies() {
  local tool key target
  for tool in Edit MultiEdit Write; do
    for target in "$PRIMARY/projects/app/src/a.txt" "$PRIMARY/projects/new/file.txt" \
                  "$WORKER/src/x.txt" "$FAKE_HOME/.treehouse/pool/other/y.txt"; do
      expect_deny "$tool into $target" "$(payload "$tool" file_path "$target")"
    done
  done
  key=notebook_path
  expect_deny "NotebookEdit into a project" "$(payload NotebookEdit "$key" "$PRIMARY/projects/app/n.ipynb")"
  expect_deny "relative Write from a project cwd" "$(payload Write file_path "src/a.txt" "$PRIMARY/projects/app")"
  expect_deny "dot-dot Write that lands in a project" "$(payload Write file_path "$PRIMARY/state/../projects/app/z.txt")"
  pass "Edit, MultiEdit, Write and NotebookEdit into projects/ or a crewmate copy are denied"
}

test_file_tools_outside_the_roots_are_allowed() {
  local target
  for target in "$PRIMARY/state/note.md" "$PRIMARY/bin/fm-new.sh" "$PRIMARY/projects-notes.md" \
                "$SCRATCH/out.txt" "$FAKE_HOME/.treehouse-note"; do
    expect_allow "Write to $target" "$(payload Write file_path "$target")"
  done
  expect_allow "Read of a project file" "$(payload Read file_path "$PRIMARY/projects/app/src/a.txt")"
  pass "writes outside projects/ and the treehouse pool, and every read, stay allowed"
}

test_symlink_into_a_project_is_followed() {
  ln -s "$PRIMARY/projects/app" "$SCRATCH/alias"
  expect_deny "Write through a symlink" "$(payload Write file_path "$SCRATCH/alias/src/a.txt")"
  pass "a symlink that points into a project does not hide the write"
}

test_bash_writes_into_projects_are_denied() {
  local app="$PRIMARY/projects/app" cmd
  for cmd in \
    "echo x > $app/src/a.txt" \
    "echo x >> $app/src/a.txt" \
    "echo x >$app/src/a.txt" \
    "printf y 2> $app/err.log" \
    "echo x | tee $app/src/a.txt" \
    "echo x | tee -a $app/src/a.txt" \
    "sed -i '' s/x/y/ $app/src/a.txt" \
    "sed -i.bak s/x/y/ $app/src/a.txt" \
    "cp $SCRATCH/f $app/src/a.txt" \
    "cp -t $app/src $SCRATCH/f" \
    "mv $SCRATCH/f $app/src/f" \
    "mv $app/src/a.txt $SCRATCH/f" \
    "rm $app/src/a.txt" \
    "rm -rf $app/src" \
    "mkdir -p $app/new" \
    "touch $app/new.txt" \
    "ls && rm $app/src/a.txt" \
    "cd $app; rm src/a.txt" \
    "echo ok | cat; rm \"$app/src/a.txt\"" \
    "rm -rf $WORKER/src" \
    "rm -rf ~/.treehouse/pool/other" \
    "echo x > \$HOME/.treehouse/pool/other/f"; do
    expect_deny "Bash '$cmd'" "$(bash_payload "$cmd")"
  done
  expect_deny "Bash relative path from a project cwd" "$(bash_payload "rm src/a.txt" "$app")"
  expect_deny "Bash redirect relative to a project cwd" "$(bash_payload "echo x > src/a.txt" "$app")"
  pass "Bash redirects, tee, sed -i, cp, mv, rm and friends into projects/ or a copy are denied"
}

test_bash_reads_and_other_writes_are_allowed() {
  local app="$PRIMARY/projects/app" cmd
  for cmd in \
    "cat $app/src/a.txt" \
    "ls -la $app" \
    "grep -rn x $app/src" \
    "git -C $app fetch -q origin" \
    "git -C $app log --oneline -3" \
    "git -C $app status --short" \
    "git -C $WORKER status" \
    "cp $app/src/a.txt $SCRATCH/copy.txt" \
    "echo x > $SCRATCH/out.txt" \
    "echo x > /dev/null" \
    "cat $app/src/a.txt > $SCRATCH/out.txt 2>&1" \
    "sed s/x/y/ $app/src/a.txt" \
    "sed -i s/x/y/ $SCRATCH/f" \
    "echo x | tee $SCRATCH/f" \
    "rm $PRIMARY/state/old.txt" \
    "mkdir -p $PRIMARY/data/new" \
    "find $app -name '*.ts' -print" \
    "echo 'rm $app/src/a.txt' is only text" \
    "echo \$UNSET_DIR/x > \$UNSET_DIR/y"; do
    expect_allow "Bash '$cmd'" "$(bash_payload "$cmd")"
  done
  pass "reads, git fetch/log/status and writes outside the roots stay allowed"
}

test_repo_bin_scripts_may_work_with_copies() {
  local cmd
  for cmd in \
    "$PRIMARY/bin/fm-teardown.sh job-1 --project $PRIMARY/projects/app" \
    "bin/fm-sync.sh $PRIMARY/projects/app" \
    "./bin/fm-teardown.sh $WORKER" \
    "bash bin/fm-teardown.sh $WORKER" \
    "FM_HOME=$PRIMARY bin/fm-sync.sh --force $PRIMARY/projects/app"; do
    expect_allow "repo bin script '$cmd'" "$(bash_payload "$cmd")"
  done
  # The exemption covers the script's own work, not a redirect added to it.
  expect_deny "redirect on a repo bin script" "$(bash_payload "bin/fm-sync.sh > $PRIMARY/projects/app/log.txt")"
  pass "this repo's bin/ scripts may work with the copies, a redirect on them is still checked"
}

test_crewmate_in_its_own_copy_is_not_blocked() {
  # A crewmate runs from a linked task worktree, which the primary-scope
  # predicate rejects. The same paths the primary may not touch are its
  # working copy, and every write must pass.
  local json rc
  for json in \
    "$(payload Write file_path "$WORKER/src/x.txt" "$WORKER")" \
    "$(payload Edit file_path "$PRIMARY/projects/app/src/a.txt" "$WORKER")" \
    "$(payload NotebookEdit notebook_path "$WORKER/n.ipynb" "$WORKER")" \
    "$(bash_payload "echo x > $WORKER/src/x.txt" "$WORKER")" \
    "$(bash_payload "rm -rf $WORKER/node_modules" "$WORKER")" \
    "$(bash_payload "sed -i s/a/b/ $PRIMARY/projects/app/src/a.txt" "$WORKER")"; do
    rc=0
    run_payload "$WORKER" "$json" || rc=$?
    [ "$rc" -eq 0 ] || fail "a crewmate worktree must stay free to write, got exit $rc for $json: $(cat "$ERR")"
    [ ! -s "$OUT" ] && [ ! -s "$ERR" ] || fail "crewmate no-op wrote output for $json"
  done
  # And the same guard, aimed at the primary, does deny that very payload.
  expect_deny "the primary writing where a crewmate may" "$(payload Write file_path "$WORKER/src/x.txt")"
  pass "a crewmate in its own linked worktree writes freely; the primary is denied the same path"
}

test_git_mutations_are_denied_by_group() {
  local app="$PRIMARY/projects/app" group label cmd
  local -a cmds
  # One group per line: every command in it must be denied in a project or a copy.
  local -a groups=(
    "commit|git -C $app commit -m x|git -C $WORKER commit --amend"
    "checkout and switch|git -C $app checkout -b x|git -C $app checkout main|git -C $app switch main"
    "reset and restore|git -C $app reset --hard HEAD|git -C $app restore src/a.txt"
    "merge, rebase, cherry-pick|git -C $app merge x|git -C $app rebase main|git -C $app cherry-pick abc"
    "stash and clean|git -C $app stash push -u|git -C $app stash pop|git -C $app clean -fdx"
    "rm and mv|git -C $app rm src/a.txt|git -C $app mv a b"
    "push and pull|git -C $app push origin x|git -C $app pull --ff-only"
    "worktree add and remove|git -C $app worktree add ../w x|git -C $app worktree remove ../w"
    "branch delete|git -C $app branch -d x|git -C $app branch -D x|git -C $app branch --delete x"
    "-c and nested -C|git -c user.name=x -C $app commit -m x|git -C $PRIMARY -C projects/app reset --hard"
    "cd then git|cd $app; git commit -m x|cd $app && git checkout x"
  )
  for group in "${groups[@]}"; do
    label=${group%%|*}
    IFS='|' read -r -a cmds <<< "${group#*|}"
    for cmd in "${cmds[@]}"; do
      expect_deny "git group '$label': $cmd" "$(bash_payload "$cmd")"
    done
  done
  pass "git commands that change a project or a copy are denied, one test per group"
}

test_git_reads_fetch_and_bin_scripts_are_allowed() {
  local app="$PRIMARY/projects/app" cmd
  for cmd in \
    "git -C $app status" \
    "git -C $app log --oneline -5" \
    "git -C $app diff HEAD" \
    "git -C $app show HEAD" \
    "git -C $app rev-parse HEAD" \
    "git -C $app merge-base HEAD main" \
    "git -C $app branch" \
    "git -C $app branch -a" \
    "git -C $app branch --list" \
    "git -C $app fetch -q origin" \
    "git -C $app worktree list" \
    "git -C $app stash list" \
    "cd $app; git status" \
    "git -C $PRIMARY commit -m x" \
    "git -C $SCRATCH reset --hard" \
    "git commit -m x" \
    "$PRIMARY/bin/fm-merge-local.sh job-1" \
    "bin/fm-sync.sh"; do
    expect_allow "git read '$cmd'" "$(bash_payload "$cmd")"
  done
  pass "git reads, fetch, other repos and this repo's bin/ scripts stay allowed"
}

test_crewmate_may_run_git_in_its_copy() {
  local cmd rc
  for cmd in "git -C $WORKER commit -m x" "git -C $PRIMARY/projects/app checkout x" \
             "git -C $WORKER push origin x" "git -C $WORKER reset --hard"; do
    rc=0
    run_payload "$WORKER" "$(bash_payload "$cmd" "$WORKER")" || rc=$?
    [ "$rc" -eq 0 ] || fail "a crewmate must run git in its copy, got exit $rc for '$cmd': $(cat "$ERR")"
    [ ! -s "$OUT" ] && [ ! -s "$ERR" ] || fail "crewmate git no-op wrote output for '$cmd'"
  done
  pass "a crewmate in its own linked worktree runs mutating git freely"
}

test_non_firstmate_repo_is_inert() {
  local plain="$TMP_ROOT/plain" rc=0
  mkdir -p "$plain/bin"
  git -C "$plain" init -q
  run_payload "$plain" "$(payload Write file_path "$PRIMARY/projects/app/src/a.txt")" || rc=$?
  [ "$rc" -eq 0 ] || fail "a non-firstmate repo must be out of scope, got exit $rc"
  [ ! -s "$OUT" ] && [ ! -s "$ERR" ] || fail "non-firstmate no-op wrote output"
  pass "the guard is inert in a non-firstmate repo"
}

test_escape_hatch_allows_deliberate_use() {
  local json value rc
  json=$(payload Write file_path "$PRIMARY/projects/app/src/a.txt")
  expect_allow "escape hatch set" "$json" FM_ALLOW_SELF_WORK=1
  expect_deny "escape hatch unset" "$json"
  for value in '' 0 yes true 11; do
    rc=0
    run_payload "$PRIMARY" "$json" "FM_ALLOW_SELF_WORK=$value" || rc=$?
    [ "$rc" -eq 2 ] || fail "FM_ALLOW_SELF_WORK='$value' must not release the guard, got exit $rc"
  done
  pass "the one escape hatch releases the guard only on the exact opt-in value"
}

test_grok_shaped_deny_and_stdin_shapes() {
  local rc=0
  : > "$OUT"; : > "$ERR"
  printf '%s' '{"toolName":"Write","toolInput":{"file_path":"'"$PRIMARY"'/projects/app/z.txt"}}' \
    | env HOME="$FAKE_HOME" FM_ROOT_OVERRIDE="$PRIMARY" FM_HOME="$PRIMARY" FM_STATE_OVERRIDE="$STATE" \
      "$CHECK" > "$OUT" 2> "$ERR" || rc=$?
  [ "$rc" -eq 2 ] || fail "Grok-shaped stdin must deny, got exit $rc"
  jq -e '.decision == "deny" and (.reason | startswith("[self-work]"))' "$OUT" >/dev/null 2>&1 \
    || fail "default deny mode must write a Grok decision object on stdout: $(cat "$OUT")"
  pass "the Grok-shaped transport is denied with a stdout decision object"
}

test_other_tools_are_ignored() {
  local tool
  for tool in Read Glob Grep WebFetch Skill mcp__fs__write_file; do
    expect_allow "tool $tool" "$(payload "$tool" file_path "$PRIMARY/projects/app/src/a.txt")"
  done
  pass "tools other than the file writers and Bash are never classified"
}

test_malformed_transport_fails_open() {
  local rc payload_text
  for payload_text in '{not-json' '' '{}' '{"tool_name":null}' '{"tool_name":"Write"}' '{"tool_name":"Bash","tool_input":{}}'; do
    rc=0
    : > "$OUT"; : > "$ERR"
    printf '%s' "$payload_text" \
      | env HOME="$FAKE_HOME" FM_ROOT_OVERRIDE="$PRIMARY" FM_HOME="$PRIMARY" FM_STATE_OVERRIDE="$STATE" \
        "$CHECK" --claude > "$OUT" 2> "$ERR" || rc=$?
    [ "$rc" -eq 0 ] || fail "malformed transport must fail open, payload '$payload_text' gave exit $rc"
    [ ! -s "$OUT" ] || fail "fail-open path wrote stdout for payload '$payload_text'"
  done
  pass "malformed and incomplete payloads fail open rather than blocking every tool call"
}

test_missing_jq_fails_open() {
  local fakebin="$TMP_ROOT/no-jq-bin" bash_bin cat_bin rc=0
  bash_bin=$(command -v bash) || fail "test needs bash to simulate the hook shebang"
  cat_bin=$(command -v cat) || fail "test needs cat to feed stdin without jq"
  mkdir -p "$fakebin"
  ln -sf "$bash_bin" "$fakebin/bash"
  ln -sf "$cat_bin" "$fakebin/cat"
  : > "$OUT"; : > "$ERR"
  printf '%s' "$(payload Write file_path "$PRIMARY/projects/app/src/a.txt")" \
    | env PATH="$fakebin" HOME="$FAKE_HOME" FM_ROOT_OVERRIDE="$PRIMARY" FM_HOME="$PRIMARY" FM_STATE_OVERRIDE="$STATE" \
      "$CHECK" --claude > "$OUT" 2> "$ERR" || rc=$?
  [ "$rc" -eq 0 ] || fail "missing jq must fail open, got exit $rc: $(cat "$ERR")"
  [ ! -s "$OUT" ] && [ ! -s "$ERR" ] || fail "missing jq fail-open path wrote output"
  pass "missing jq fails open rather than denying every tool call"
}

test_tracked_settings_register_the_guard() {
  # The guard is dead weight until the tracked Claude settings route the
  # writing tools and Bash to it. The hook entry must be a PreToolUse command
  # whose matcher covers every tool the guard classifies, and it must run in
  # the primary only through the script that owns the classification.
  local settings="$ROOT/.claude/settings.json" tool
  [ -f "$settings" ] || fail "tracked .claude/settings.json is missing"
  for tool in Edit MultiEdit Write NotebookEdit Bash; do
    jq -e --arg tool "$tool" '
      [.hooks.PreToolUse[]
        | select((.matcher // "") | split("|") | index($tool))
        | .hooks[].command
        | select(contains("fm-self-work-pretool-check.sh"))] | length > 0' "$settings" >/dev/null 2>&1 \
      || fail "tracked settings do not route $tool through the self-work guard"
  done
  pass "tracked .claude/settings.json routes every classified tool through the guard"
}

test_file_tools_are_denied_in_projects_and_copies
test_file_tools_outside_the_roots_are_allowed
test_symlink_into_a_project_is_followed
test_bash_writes_into_projects_are_denied
test_bash_reads_and_other_writes_are_allowed
test_repo_bin_scripts_may_work_with_copies
test_crewmate_in_its_own_copy_is_not_blocked
test_git_mutations_are_denied_by_group
test_git_reads_fetch_and_bin_scripts_are_allowed
test_crewmate_may_run_git_in_its_copy
test_non_firstmate_repo_is_inert
test_escape_hatch_allows_deliberate_use
test_grok_shaped_deny_and_stdin_shapes
test_other_tools_are_ignored
test_malformed_transport_fails_open
test_missing_jq_fails_open
test_tracked_settings_register_the_guard
