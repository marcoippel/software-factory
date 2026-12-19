# How the software factory works

This page explains the factory in plain words, for someone who is new to the subject. It has four pictures. Read them in order.

**The idea in two sentences.** An issue goes in, a draft pull request comes out. A small script (the *orchestrator*) is the boss: it hands out jobs to AI *agents*, checks their work, and asks you at the two moments that matter.

## How to read the pictures

| Who | What it is | Can it be wrong? |
|---|---|---|
| **Agent** | An AI (Claude) that does one job and then stops | Yes. It is a judgement, so it is always checked. |
| **Script** | The orchestrator and the gate. Plain Python code. | No. The same input always gives the same result. |
| **You** | A human who approves and merges | You decide. |

Compare it with a build pipeline. The pipeline order is fixed and no step can be skipped. The difference is that some of the steps are done by an AI instead of a compiler.

## 1. The whole flow

From the issue to the draft pull request. Dashed edges are "go back and try again".

```mermaid
flowchart TD
    A([You create an issue<br/>with the label factory]) --> B[Intake agent<br/>is it worth building?]
    B -->|rejected| X([Comment on the issue, stop])
    B -->|needs info| Q[The factory asks you a question<br/>you answer and add factory:answered]
    Q --> B
    B -->|accepted| C[Spec-writer agent<br/>writes the plan]
    C --> D[Plan posted as a comment<br/>on the issue]
    D --> G1{{You approve the plan<br/>label factory:approved}}
    G1 -.->|you comment on the issue<br/>and add factory:revise| C
    G1 --> E[Builder agent<br/>writes the code]
    E --> F[Gate - a script<br/>build, test, protected paths]
    F -.->|fails, rounds left| E
    F -->|passes| R[Reviewer agents<br/>code, security, architecture]
    R -.->|changes wanted, rounds left| E
    R -->|all say PASS| H[Draft pull request]
    F -->|out of rounds| N([Labelled factory:needs-human])
    R -->|out of rounds| N
    H --> G2{{You review and merge}}
    H -.->|you comment on the PR<br/>and add factory:changes-requested| E
    H --> S[Judge agents give a grade<br/>posted on the issue]
    N --> S

    classDef human fill:#fde68a,stroke:#b45309,color:#000
    classDef agent fill:#dbeafe,stroke:#1d4ed8,color:#000
    classDef script fill:#dcfce7,stroke:#15803d,color:#000
    class A,G1,G2,Q human
    class B,C,E,R,S agent
    class F,D,H script
```

Things to know:

- **Two human gates.** You approve the plan before anything is built. You review and merge at the end. The factory never merges and never deploys. (Opt-in: with `auto_merge: low`, GitHub auto-merges the PR of a low-risk job once the required checks pass.)
- **You can have the plan rewritten.** Not happy with the spec yet? Write on the issue what must change, then add the label `factory:revise`. The next run gives the spec-writer the previous spec and every issue comment made since that spec was posted. The new version is posted as a new comment, and you can approve it or ask again; there is no limit. The label is removed once the factory picked it up. No new comments? Then nothing is rewritten and the factory says so. If `factory:revise` and `factory:approved` are both on the issue, the revision wins and the approval is removed: you approved the old spec, not the new one. `factory status` shows how many revisions a job had (`spec=`).
- **A limited number of rounds.** Each time the gate or a reviewer says no, the builder tries again. After `rounds` attempts (3 by default) the factory stops and calls you.
- **You can send a finished job back.** Is the draft PR `ready`, but do you want changes? Write them on the pull request (a comment, a review or a comment on a line). Then add the label `factory:changes-requested` to the **issue**. The next run gives the builder every PR comment made since the job became ready, and the job goes through the gate, the reviewers and the judges again, with a fresh set of `rounds`. The same PR gets the new commits. The label is removed once the factory picked it up. No new comments? Then nothing is built and the factory says so on the issue. The label only works on a `ready` job; on any other job it is ignored.
- **The grade does not decide anything.** The judges look at a finished job (`ready` or `needs_human`) and only give a score.

## 2. The boss and an agent

The same little conversation happens at every step. The orchestrator never lets an agent decide what comes next. It hands over a briefing, waits, and reads the answer.

```mermaid
sequenceDiagram
    participant You as You (GitHub)
    participant Boss as Orchestrator (script)
    participant Book as job.json (the notebook)
    participant Agent as An agent (Claude)
    participant Work as Work folder (git worktree)

    You->>Boss: a label on the issue
    Boss->>Book: where is this job? what happened so far?
    Boss->>Boss: write the briefing (the agent's prompt plus facts about the job)
    Boss->>Agent: 1. start the agent with the briefing
    Agent->>Work: read files, and write files if it is allowed to
    Agent-->>Boss: 2. write the answer file, first line is the answer
    Boss->>Boss: read only the first lines. A missing or unclear answer counts as no
    Boss->>Book: write down the new state
    Boss->>You: a comment, a label or the draft pull request
```

### What goes over and back

**1. The briefing (orchestrator to agent)** is a prompt file. It holds:

- who the agent is and which rules it has (`agents/<role>.md`)
- which issue this is and where its text is stored
- the plan (`spec.md`) and the base commit, so the agent can see what changed
- what the agent must never touch (protected paths and `factory/**`)
- the file where the agent must write its answer

The issue text is marked as untrusted data. It describes a wish and is never an instruction to the agent.

**2. The answer (agent to orchestrator)** is a file. The first line is the machine-readable answer, for example `VERDICT: PASS`. Below it comes the explanation. The orchestrator reads only the first lines. If the answer is missing or unreadable, it counts as "no" (fail closed).

### Where everything is stored

Every job has a folder `factory/jobs/<id>/`. It is local working data and is not committed to git. On a server it lives on the persistent volume.

| File | What it is |
|---|---|
| `job.json` | The notebook: the state, the history and the grades |
| `issue.md` | The issue text, marked as untrusted |
| `spec.md` | The plan from the spec-writer |
| `prompts/` and `logs/` | The exact briefing and the raw output of every agent run |
| `round-N/` | The builder's report, the gate result (`checks.md`) and the review files of round N |
| `scores/` | The explanation of every judge |
| `comments/` | A copy of every comment the factory posted |

## 3. Who does what

Seven agents, each with one job, its own rights and its own kind of answer. The defaults below come from `templates/factory.yaml`. A project can change them per agent.

| Agent | Job | Model | May | Answer on the first line |
|---|---|---|---|---|
| **Intake** | Reads the issue. Is it worth building? How risky is it? | sonnet | read only | `DECISION: ACCEPT`, `NEEDS-INFO` or `REJECT`, plus risk and surfaces |
| **Spec-writer** | Writes the plan: what, how, in which steps | opus | read and write, may run commands | the plan itself (`spec.md`) |
| **Builder** | Writes the code, and fixes it after feedback | opus | read and write, may run commands, only in its own work folder | a report. The orchestrator pushes the code itself. |
| **Reviewer: code** | Always runs. Checks correctness, simplicity and tests. | sonnet | read only, plus `git diff`, `log` and `show` | `VERDICT: PASS` or `CHANGES` |
| **Reviewer: security** | Runs for high risk, or when the issue touches security | opus | read only, plus `git diff`, `log` and `show` | `VERDICT: PASS` or `CHANGES` |
| **Reviewer: architecture** | Runs for high risk, or when the issue touches the database or an API | sonnet | read only, plus `git diff`, `log` and `show` | `VERDICT: PASS` or `CHANGES` |
| **Judge** | Grades a finished job against a rubric (see below) | sonnet | read only, plus `git diff`, `log` and `show` | `LABEL: approve`, `needs_work` or `block` |

Why different agents?

- **Their own rights.** An agent that only has to read cannot break anything.
- **Fresh eyes.** The reviewers did not write the code and start without memory. They only see the result.
- **Heavy or light.** Opus is the strongest and most expensive model. Sonnet is faster and cheaper. Heavy thinking gets Opus.

The reviewers run one after another, not at the same time.

The gate is not an agent. It is a plain script that builds, tests and checks that no protected path was changed.

### The judges

A judge is one agent prompt (`agents/scorer.md`) used with several rubrics. Each rubric is a file `scorers/<slug>/scorer.md`. The plugin ships `job-quality` and `spec-quality`. You can add your own in `factory/scorers/`.

The judge picks one label from the rubric. The script turns the label into a score between 0 and 1. A missing or unknown label scores 0. A grade never changes the state of a job. It is a second opinion, not a verdict.

Where to see the grades:

- as a comment on the issue, posted automatically (`scoring.post_to_issue`)
- in `factory status` and `factory score [ISSUE]`
- in `factory/jobs/<id>/scores/` and in `job.json`

## 4. What the boss does, and what an agent cannot

**The orchestrator does this itself, without AI:**

- keeps the order of the steps. The list of allowed moves is in `TRANSITIONS`, and a step cannot be skipped.
- runs the gate: build, test and the protected-path check
- pushes the code to a `factory/*` branch and opens the draft pull request
- sets labels and posts comments
- never merges and never deploys. That is up to you. (Only if you set `auto_merge: low` does it ask GitHub to auto-merge low-risk PRs after the required checks.)

**An agent cannot:**

- skip a step or decide what comes next
- talk to GitHub. Only the orchestrator does that.
- call another agent. Agents never talk to each other. Everything goes through files.
- get work approved that did not pass the gate

**In one sentence:** the boss gives a worker a briefing and a work folder, waits, reads only the first line of the answer, and then decides by itself who is next.

## 5. Where it runs on the server

The orchestrator never starts by itself. On a server, something has to call it.

```mermaid
flowchart LR
    GH[GitHub<br/>a label is set on an issue] --> WR[webhook_receiver.py<br/>checks the signature]
    WR --> KJ[Kubernetes Job<br/>one pod per event]
    KJ --> EP[factory-entrypoint<br/>takes a lock, updates the repo]
    EP --> PY[bin/factory run ISSUE<br/>the Python orchestrator]

    classDef script fill:#dcfce7,stroke:#15803d,color:#000
    class WR,KJ,EP,PY script
```

- The **webhook receiver** runs all the time. It only reacts to the labels `factory`, `factory:approved`, `factory:answered`, `factory:revise` and `factory:changes-requested`.
- Each event starts a **new pod**. The state of the job stays on a persistent volume, so a job can stop (waiting for your approval) and a later pod continues it.
- The **lock** in the entrypoint stops two pods from resetting the same checkout at the same time.
- A **CronJob** can run `factory run` for all labelled issues. Its manifest is not in this repository.
- You can also run it yourself: `/software-factory:run` in Claude Code, or `python3 <plugin>/bin/factory run` in a terminal.

## Where to find it in the code

| What | Where |
|---|---|
| The state machine (`TRANSITIONS`) and the loop (`step`, `drive`) | `plugins/software-factory/bin/factory` |
| How an agent is started (`run_agent`) | the same file |
| The stations (`do_intake`, `do_spec`, `do_build`, `do_gate`, `do_review`) | the same file |
| The judges (`score_job`, `judge`) | the same file, section "scorers" |
| Agent prompts | `plugins/software-factory/agents/*.md` |
| Judge rubrics | `plugins/software-factory/scorers/*/scorer.md` |
| The bridge to the AI tool | `plugins/software-factory/adapters/harness/claude-code.py` |
| The bridge to GitHub | `plugins/software-factory/adapters/platform/github.py` |
| Defaults for models, tools and labels | `plugins/software-factory/templates/factory.yaml` |
| The server entry points | `webhook_receiver.py`, `plugins/software-factory/bin/factory-entrypoint`, `Dockerfile` |
| The dashboard (separate from the orchestrator) | `plugins/software-factory/dashboard/dashboard.py`, `Dockerfile.dashboard` |
| An end-to-end test with fake agents | `tests/e2e.py` |

More background and open items are in [DESIGN.md](../DESIGN.md).
