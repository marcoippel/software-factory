#!/usr/bin/env bash
# End-to-end test of the orchestrator with fake adapters (no AI, no GitHub).
# Three issues: happy path, failing checks, and a change to a protected path.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
FACTORY="$HERE/../plugins/software-factory/bin/factory"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export FAKE_DB="$T/db.json"

git init -q --bare "$T/origin.git"
git clone -q "$T/origin.git" "$T/proj" 2>/dev/null
cd "$T/proj"
git config user.email t@t; git config user.name t
mkdir -p factory/adapters/platform factory/adapters/harness factory/checklists
cp "$HERE/fake-platform.py" factory/adapters/platform/fake.py
cp "$HERE/fake-harness.sh"  factory/adapters/harness/fake.sh
chmod +x factory/adapters/*/*
cat > factory/factory.yaml <<'EOF'
platform: fake
harness: fake
rounds: 2
protected_paths:
  - ".github/workflows/*"
EOF
printf '#!/usr/bin/env bash\nset -e\n! test -f BROKEN\n' > factory/checks.sh
for r in code security architecture; do echo "# $r" > factory/checklists/$r.md; done
echo "/factory/jobs/" > .gitignore
git add -A && git commit -qm init && git branch -M main && git push -q -u origin main

python3 - <<'EOF'
import json, os
db = {"comments": [], "prs": [], "issues": {
  "1": {"number":1,"title":"Add subtract","body":"please","labels":["factory"],"state":"open","author":"a"},
  "2": {"number":2,"title":"BREAK the build","body":"x","labels":["factory"],"state":"open","author":"a"},
  "3": {"number":3,"title":"PROTECT touch pipeline","body":"x","labels":["factory"],"state":"open","author":"a"}}}
json.dump(db, open(os.environ["FAKE_DB"], "w"))
EOF
approve() { python3 - "$@" <<'EOF'
import json, os, sys
db = json.load(open(os.environ["FAKE_DB"]))
for n in sys.argv[1:]:
    db["issues"][n]["labels"].append("factory:approved")
json.dump(db, open(os.environ["FAKE_DB"], "w"))
EOF
}
state() { python3 -c "import json,glob;print([json.load(open(p))['state'] for p in sorted(glob.glob('factory/jobs/$1-*/job.json'))][0])"; }
expect() { [ "$(state "$1")" = "$2" ] && echo "ok   issue $1 -> $2" || { echo "FAIL issue $1: got $(state "$1"), want $2"; exit 1; }; }

echo "== run 1: should stop at spec_review"
python3 "$FACTORY" run >/dev/null
expect 001 spec_review; expect 002 spec_review; expect 003 spec_review

echo "== approve + run 2"
approve 1 2 3
python3 "$FACTORY" run >/dev/null || true
expect 001 ready
expect 002 needs_human
expect 003 needs_human

echo "== escalations happen for the right reason"
reason() { python3 -c "import json,glob;print(json.load(open(glob.glob('factory/jobs/$1-*/job.json')[0]))['history'][-1]['note'])"; }
reason 002 | grep -q "checks.sh exited" && echo "ok   issue 2: failing checks" || { echo "FAIL issue 2: $(reason 002)"; exit 1; }
reason 003 | grep -q "protected paths changed" && echo "ok   issue 3: protected path" || { echo "FAIL issue 3: $(reason 003)"; exit 1; }

echo "== no illegal transitions, no pushes outside factory/*"
git -C "$T/origin.git" branch --list | sed 's/^[ *]*//' | grep -v -e '^main$' -e '^factory/' && { echo "FAIL: unexpected branch"; exit 1; } || echo "ok   only main and factory/* branches on origin"
python3 - <<'EOF'
import json, os
db = json.load(open(os.environ["FAKE_DB"]))
assert db["prs"], "no PR created"
assert all(p["draft"] for p in db["prs"]), "PR not draft"
print("ok   PRs are drafts:", len(db["prs"]))
EOF
echo "ALL OK"
