# Contributing

Read the [architecture](docs/architecture.md) and [working instructions](AGENTS.md) first. Keep changes to the adapter, cache configuration and dependency pins easy to review separately.

1. Work on a branch in a checkout with initialized submodules.
2. Run `scripts/build.sh` and the relevant [workload](docs/workloads.md). For changes to the simulator, run the [regression suite](docs/validation.md) and describe any counter changes.
3. Use the repository clang-format style for C and C++ and Black for Python. Check shell scripts with `bash -n`.
4. Check `git diff --cached --check`, `git diff --cached --stat` and `git submodule status`. Commit only sources, configuration, intended reference data and documentation.
5. Include the commands, environment, case names, outcomes and evidence locations in the review description. Identify tests you could not run.

Document the reason for a submodule update and validate it with a fresh build. Leave historical runs intact.
