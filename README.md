# Software factory (plugin)

A small, extensible software factory: an **issue** labelled `factory` goes in, a **draft pull request** comes out. A human approves the spec and does the final review and merge.

```
issue → intake → spec (Spec Kit) → [you approve the spec] → build → checks (script) → review → draft PR
```

## How the process works

New to this? Start with [docs/how-it-works.md](docs/how-it-works.md): the same flow in plain words, with pictures of how the orchestrator talks to the agents and which agent does what.

```mermaid
flowchart TD
    A([Issue with label <code>factory</code>]) --> B[Intake agent<br/>worth building? scope, risk]
    B -->|rejected| X1([Comment on issue, stop])
    B -->|question| Q[Label <code>factory:needs-info</code>]
    Q -->|you answer + <code>factory:answered</code>| B
    B -->|accepted| C[Spec-writer agent<br/>spec, plan, tasks via Spec Kit]
    C --> D[Spec posted as issue comment]
    D --> G1{{"Human gate<br/>label <code>factory:approved</code>"}}
    G1 -->|not approved| D
    G1 -->|comments + <code>factory:revise</code>| C
    G1 -->|approved| E[Builder agent<br/>implements on factory/* branch]
    E --> F[checks.py<br/>build, test, format]
    F -->|fail| E
    F --> P{Protected paths<br/>untouched?}
    P -->|no: pipelines, infra, appsettings, factory/**| X2([Gate fails, job stops])
    P -->|yes| R[Reviewers, one after another<br/>code · architecture · security]
    R -->|not approved or unreadable| E
    R -->|all approved| H[Orchestrator pushes branch<br/>and opens draft PR]
    H --> G2{{"Human gate<br/>review and merge"}}
    G2 --> Z([Merged by you])
    G2 -->|PR comments + <code>factory:changes-requested</code>| E

    classDef human fill:#fde68a,stroke:#b45309,color:#000
    classDef agent fill:#dbeafe,stroke:#1d4ed8,color:#000
    classDef script fill:#dcfce7,stroke:#15803d,color:#000
    class G1,G2,Q human
    class B,C,E,R agent
    class D,F,P,H script
```

Legend: blue = AI agent, green = deterministic script (the orchestrator), yellow = human. The orchestrator owns the state and every gate, so an agent cannot skip a step.

## Installing in a project

Requirements (Windows, Linux and macOS; no bash needed): Claude Code, Python 3 (`python3`, or `py` on Windows) with `pyyaml`, `git`, and for the GitHub platform a logged-in `gh`.

```
/plugin marketplace add <your-org>/factory-marketplace      # or a local path during development
/plugin install software-factory@factory-marketplace
/software-factory:init                                      # creates factory/, fills labels, guides you through checks.py
```

Then, in the project: fill in `factory/checks.py` (build, test, format), have `CLAUDE.md` explain how the project runs, and commit `factory/`.

## Usage

1. Create an issue and give it the label `factory`.
2. Start `/software-factory:run` (or `python3 <plugin>/bin/factory run` in a terminal or CI).
3. The factory posts the spec as a comment. Happy with it? Give the issue the label `factory:approved`.
   Not quite? Write on the issue what must change and add the label `factory:revise`. The factory rewrites the spec from the previous version and your new comments, and posts the new version. Repeat until you approve. Without new comments it does nothing and tells you so.
4. The factory builds, runs `checks.py`, lets the reviewers look and opens a **draft PR**. You review and merge.
5. If a question comes up (`factory:needs-info`), answer it and add `factory:answered`.
6. Want changes on a ready draft PR? Write them on the PR (comments or a review) and add the label `factory:changes-requested` to the issue. The factory builds again with your comments (gate, reviews and grades included) and pushes to the same PR. Without new PR comments it does nothing and tells you so.

`python3 <plugin>/bin/factory status` shows all jobs. `python3 <plugin>/dashboard/dashboard.py` shows them on a live web board (see below).

## Dashboard: a live board of all jobs

`dashboard.py` is a small web server of its own (Python standard library only, nothing to install). It is not part of the orchestrator: the orchestrator does not know it, and the two share only the job files on disk, which the dashboard only reads. Open the URL it prints. You see a Kanban board with one column per job state. Click a card to see the job's timeline, the result of every round (build summary, gate verdict, PASS/CHANGES per reviewer) and the agent logs. The build summary is rendered as markdown; a log opens and closes with its button and can be shown raw or as a markdown preview. A Scores section shows each scorer's grade (its `LABEL:` value) next to its name; open it to read the scorer's explanation from `scores/<scorer>.md`, also as markdown or raw. The page refreshes itself every 10 seconds and shows "offline" when the server is gone.

```bash
cd <your-project>                                       # the folder that holds factory/jobs
python3 <plugin>/dashboard/dashboard.py                 # http://127.0.0.1:8000/
python3 <plugin>/dashboard/dashboard.py --port 9000     # another port (0 = any free port)
```

| Option | Default | Meaning |
|---|---|---|
| `--jobs` | `factory/jobs` | Folder with one sub-folder per job. The program stops with a clear message when it does not exist. |
| `--port` | `8000` | Port to listen on. |
| `--host` | `127.0.0.1` | Address to listen on. The default only accepts connections from this machine. |

Each option can also be set with an environment variable: `JOBS_DIR`, `DASHBOARD_HOST` and `DASHBOARD_PORT`. The container image uses that.

Stop it with Ctrl+C. The dashboard only reads: it never changes a job and has no buttons that do.

In Kubernetes the easy way is its own small image (next section). You can also run it inside a runner pod, because the runner image contains the plugin, and forward the port to your laptop:

```bash
kubectl exec -n software-factory <pod> -- python3 /app/plugins/software-factory/dashboard/dashboard.py --jobs /workspace/repo/factory/jobs
kubectl port-forward -n software-factory <pod> 8000:8000    # then open http://localhost:8000/
```

`kubectl port-forward` reaches the pod's own loopback address, so the default `--host 127.0.0.1` works there.

### Its own small image: `Dockerfile.dashboard`

You do not have to exec into a runner pod. `Dockerfile.dashboard` builds a small image that only runs the dashboard. It starts `dashboard.py` directly. There is nothing of the orchestrator in it: only Python, the dashboard and its page. No git, no pyyaml, no Node, no `claude`, no .NET and no `gh`. It needs no token at all, so do not give it one. It runs as a non-root user.

```bash
docker build -f Dockerfile.dashboard -t factory-dashboard .
docker run --rm -p 127.0.0.1:8000:8000 -e DASHBOARD_HOST=0.0.0.0 \
    -v /path/to/the/repo/checkout:/workspace/repo:ro factory-dashboard
```

| Variable | Default | Meaning |
|---|---|---|
| `JOBS_DIR` | `/workspace/repo/factory/jobs` | The folder with the job folders. The container stops with a clear message when it is not there (the volume is not mounted). |
| `DASHBOARD_HOST` | `127.0.0.1` | Address to listen on. Plain `docker run -p` needs `0.0.0.0` (publish the port on `127.0.0.1` only, as above). `kubectl port-forward` works with the default. |
| `DASHBOARD_PORT` | `8000` | Port to listen on. |

In Kubernetes, mount the same PVC the runner uses at `/workspace` with `readOnly: true`. The dashboard never writes, and a read-only mount makes sure of it. Reach it with `kubectl port-forward deploy/<dashboard> 8000:8000`. Do not put it behind a public Service or Ingress: there is no login.

> **Warning: there is no login.** Anyone who can reach the port can read every job, including issue text and agent logs. Keep the default `--host 127.0.0.1` and use `kubectl port-forward` or an SSH tunnel. Only use `--host 0.0.0.0` on a network you trust.

On loopback the server only answers requests whose `Host` header is `localhost`, `127.0.0.1` or `[::1]`. That stops another web site in your browser from reading the board through a trick DNS name (DNS rebinding).

## Scorers: a grade for every finished job

When a job ends (`ready` or `needs_human`), a second agent, the **judge**, grades it. It is like a teacher grading a finished exam: it does not change the work and it never moves a job to another state. It only gives you numbers to follow over time.

How it works:

1. A scorer is a file `scorers/<slug>/scorer.md`: settings on top (the allowed labels, each with a score from 0 to 1, and `passingScore`), the grading guide (the *rubric*) below. The format follows the Open Factory Spec.
2. The judge reads the job (spec, diff, checks and review reports) and writes `LABEL: <value>` on the first line of its result file, with a short explanation.
3. The script looks the label up and stores the score. A missing or unknown label counts as score 0 (fail closed).

The plugin ships two scorers, `job-quality` and `spec-quality`. Add your own in `factory/scorers/<slug>/scorer.md`. A scorer with the same slug as a plugin scorer replaces it. Set `samplingRate: 0` in it to switch one off, or a lower number to grade only that percentage of the jobs.

Where do you see the results?

- `factory status` has a `score=` column (the mean of the grades).
- `factory score` lists every job with its grades. `factory score 42` shows one job, with the judge's first sentence and the path of the full explanation.
- The full explanation is a plain file: `factory/jobs/<id>/scores/<slug>.md`. The numbers are in `factory/jobs/<id>/job.json` under `scores`.
- **On the issue:** the factory posts the grades as a comment on the issue as soon as they are ready, with the judge's first sentence per scorer. On a server you do not have to read any logs. Switch it off with `scoring.post_to_issue: false`.
- Want it on the pull request too? Set `scoring.post_to_pr: true` in `factory.yaml`.

Good to know:

- Every grade costs agent tokens (two scorers = two extra agent runs per finished job). Lower `samplingRate`, or set `scoring.enabled: false` to grade only on request.
- `factory score 42 --run` grades a job now. Use it for jobs that finished before scoring existed, or after you changed a rubric.
- A judge is an AI too and can be wrong. Treat a grade as a signal, not as a verdict. The human review of the pull request stays the real gate.

## How it is put together

| Part | Where | Role |
|---|---|---|
| Orchestrator | `bin/factory` | Script. Owns the state, the gates and the pushes. An agent cannot skip a step. |
| Agents | `agents/*.md` | Prompts for intake, spec-writer, builder, three reviewers and the judge. Can be overridden per project in `factory/agents/`. |
| Scorers | `scorers/<slug>/scorer.md` | Rubrics the judge grades a finished job with. Add your own in `factory/scorers/`. |
| Harness adapter | `adapters/harness/` | Starts one agent with one AI tool (now: Claude Code; Codex is a stub). |
| Platform adapter | `adapters/platform/` | Issues, labels, PRs (now: GitHub; Azure DevOps is a stub). |
| Profile | `profiles/<name>/` | Checks, checklists and protected paths per technology (now: `dotnet`). |
| Dashboard | `dashboard/dashboard.py`, `dashboard/dashboard.html` | A separate, read-only web board of the jobs. The orchestrator does not know it; they only share the job files. Runs by itself or in `Dockerfile.dashboard`. |
| Project config | `factory/factory.yaml`, `factory/checks.py` | Everything that differs per project or customer. |

A customer with a different tool or platform? Put your own adapter in `factory/adapters/<kind>/<name>.<ext>` and change one line in `factory.yaml`. See `plugins/software-factory/adapters/README.md`.

## Security

- Issue text goes to the agents as **quoted data**, never as instructions.
- Only issues with the trigger label are processed; adding labels requires triage or write permissions.
- The orchestrator only pushes `factory/*` branches, **never** merges itself and never deploys. Opt-in exception: with `auto_merge: low` in `factory.yaml`, the PR of a low-risk job is handed to GitHub auto-merge (squash), which merges once the required checks pass. The default is `never`.
- Changes to protected paths (pipelines, infra, `appsettings*.json`, `factory/**`) make the gate fail.
- Unreadable agent outcomes count as "not approved" (fail closed).

## Publishing on GitHub and releasing

The repo itself is the marketplace: Claude Code fetches the plugin straight from git, nothing needs to be built. The two workflows in `.github/workflows/` do the following:

- `ci.yml`: on every push and pull request. Checks the manifests and versions, the YAML files and runs the end-to-end test.
- `release.yml`: on a `vX.Y.Z` tag. Checks that the tag matches the version in `plugin.json` and `marketplace.json`, runs the tests, builds `software-factory-X.Y.Z.zip` and `factory-marketplace-X.Y.Z.zip` with `SHA256SUMS`, and turns them into a GitHub Release.

Releasing a new version:

1. Bump `version` in `plugins/software-factory/.claude-plugin/plugin.json` and in `.claude-plugin/marketplace.json`.
2. Commit and push to `main`; wait for `ci` to go green.
3. `git tag v0.2.0 && git push origin v0.2.0`.

This repo is public, so anyone can add the marketplace. Keep customer-specific material (agent prompts, checklists, `factory/` of a customer project) in the customer's own repository, never here.

## Testing

`python3 tests/e2e.py` runs the whole flow with fake adapters (no AI or GitHub): happy path, failing checks, change to a protected path, and the grades of the scorers.

## Status

See `DESIGN.md` for what has been tested and what is still open.
