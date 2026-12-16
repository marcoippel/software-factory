---
name: Spec quality
description: Was the spec clear and complete enough that the builder could work from it without guessing?
scopeMode: task
labels:
  - value: approve
    score: 1.0
    description: The spec states the goal, the scope, what is out of scope and how to verify it. The final diff matches it.
  - value: needs_work
    score: 0.5
    description: The spec is usable but leaves gaps (unclear acceptance criteria, missing edge cases) that the builder had to guess.
  - value: block
    score: 0.0
    description: The spec is vague or contradicts the issue, or the builder visibly had to invent requirements.
passingScore: 0.8
samplingRate: 100
---
# Rubric

Judge the spec (spec.md in the job folder) and how well it carried through to the result.

1. Compare the spec with the issue. Is every real request in the issue covered? Is anything added that nobody asked for?
2. Can you verify the result from the spec alone? Look for concrete acceptance criteria or a verification plan.
3. Did the builder or the reviewers have to make choices the spec should have made? Look at the reports of every round: repeated feedback about the same missing detail is a sign of a spec gap.
4. Is the spec short enough to read? Padding is a weakness, not a strength.

Choose `approve` only when the builder could have worked from the spec without guessing.
