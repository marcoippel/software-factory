---
name: run
description: Run the software factory over all open issues that carry the trigger label, or over one issue. Opens draft pull requests.
disable-model-invocation: true
---
Run the factory for this repository.

Python launcher: use `python3`; where that does not exist (Windows), use `py -3` or `python`. Below, `<py>` stands for whichever works.

1. Check that `factory/factory.yaml` exists. If not, tell the user to run the `init` skill first.
2. Run `<py> "${CLAUDE_PLUGIN_ROOT}/bin/factory" run $ARGUMENTS`.
   A run can take a long time because it drives AI agents. Start it in the background and poll `<py> "${CLAUDE_PLUGIN_ROOT}/bin/factory" status` rather than blocking. For unattended use, run the same command from a terminal or from CI.
3. Never edit `factory/jobs/*/job.json` by hand. The script is the only writer of job state.
4. Report per job: its state, the PR link, and what needs the user: a spec to approve (label `factory:approved`), questions to answer (label `factory:answered`), or a job that needs a human.
