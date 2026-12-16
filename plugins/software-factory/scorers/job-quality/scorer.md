---
name: Job quality
description: Is the result of this job something a maintainer could merge without follow-up fixes?
scopeMode: task
labels:
  - value: approve
    score: 1.0
    description: The diff does what the spec says, stays in scope, follows the repository conventions, and the checks and tests give real evidence that it works.
  - value: needs_work
    score: 0.5
    description: The change looks plausible, but evidence is thin (weak or missing tests, unclear checks output) or there is unrelated churn.
  - value: block
    score: 0.0
    description: A correctness bug, a skipped required check, a change outside the scope of the spec, or the job gave up before a usable result.
passingScore: 0.8
samplingRate: 100
---
# Rubric

Judge the whole job as a strict maintainer who has to merge the pull request.

1. Does the diff do what the spec asks, and nothing else? Look for unrelated changes.
2. Is there evidence it works? Read the checks report of the last round. Tests that were added for the changed behaviour count; a report that only says "done" does not.
3. Does the code follow the conventions of the repository (naming, structure, comments)?
4. If the job ended in `needs_human`, the answer is `block` unless the diff is still a good base to continue from. Say which in your explanation.

Choose `approve` only when you would merge it without follow-up fixes.
