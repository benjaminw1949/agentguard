# Trusted Acceptance Contract

AgentGuard 0.1.0a9 adds an optional contract that a release controller keeps outside the candidate checkout. The contract pins one Git commit, the raw bytes of one policy file, the required-check list, and SHA-256 digests of the source files the acceptance depends on. Those files are the tests, runner wrapper, configuration and CI workflow the controller chooses to protect. A file that is not listed is not protected.

This page describes two different controls. They do not substitute for each other.

| Control | Command | What a PASS means |
| --- | --- | --- |
| P0, static binding | `agentguard --contract` | The supplied manifest matches the policy, and the contract matches the policy bytes, commit, check list and source digests. No command was executed. |
| P1, live acceptance | `agentguard-accept` | The process just ran the contract commands in a clean checkout at that commit, then the same binding still held. |

P0 can return PASS for a manifest whose command was never the command stored in the contract. Use P1 when acceptance must be the run that just happened.

## Contract file

Version 1 is a JSON object with exactly these keys:

- `contract_version`: integer `1`. Boolean `true` is rejected.
- `commit`: 40 or 64 lowercase hex Git object ID.
- `policy_sha256`: SHA-256 of the policy file's raw bytes. Whitespace and key order count. This is not the canonical policy digest used by the comparison probe.
- `required_checks`: the policy's `required_checks` list, same items in the same order. Each name matches the collector's check-name rule and appears once.
- `source_bindings`: one or more checkout-relative POSIX paths mapped to the SHA-256 of that regular file. Absolute paths, `..`, backslashes and symlinks are rejected.
- `commands`: one argv array per required check. Each array is a non-empty list of non-empty strings. P0 records this shape and does not run it. P1 runs these arrays and no others.

The collector timeout stays 300 seconds. The contract and the `agentguard-accept` CLI cannot change it. Tests of the library may pass a shorter timeout; that argument is not a CLI flag.

`agentguard --contract` also requires `--source` and `--expected-commit`. `--expected-commit` must equal `commit`. Omitting any one of the three exits 2. Omitting all three preserves the 0.1.0a8 command.

## Static check

```sh
python3 -m agentguard \
  --policy "$POLICY" \
  --evidence "$EVIDENCE/manifest.json" \
  --root "$EVIDENCE" \
  --expected-commit "$COMMIT" \
  --contract "$CONTRACT" \
  --source "$SOURCE"
```

`$CONTRACT` must be a regular file, not a symlink, and must not resolve inside `$SOURCE`. The check then hashes the policy bytes, compares the check lists, compares the commit, hashes each bound file, and only then calls the existing validator. A missing, unreadable or mismatched input fails closed. Exit 0 is PASS. Exit 1 is rejection. The JSON result remains `{"status", "errors"}`.

P0 does not read `HEAD`. Evidence recorded for an older commit still matches that older contract when the caller passes the older commit and the bound bytes are unchanged. That result is not live acceptance of the current checkout.

## Live acceptance

```sh
agentguard-accept \
  --contract "$CONTRACT" \
  --source "$SOURCE" \
  --policy "$POLICY" \
  --output "$OUTPUT"
```

`$SOURCE` must be the Git checkout root. `$OUTPUT` must be a new directory outside that checkout and must not contain the contract or the policy. There is no `--evidence` flag, no command argument and no `--timeout` flag. Extra arguments exit 2 and do not start collection.

The command reads the contract and policy once, checks the static binding, and refuses a dirty tree or a `HEAD` other than `contract.commit` before it creates the output. It then calls the existing collector once per required check, using the argv stored in the contract. After every check it reads the contract and policy again, rehashes the original binding set, and reads `HEAD` and the worktree again. A file replaced during the run cannot supply a new binding set.

PASS is exit 0 and `acceptance.json` with `"status": "PASS"` and `"mode": "execute"`. The collector manifests under `output/checks/` are evidence, including when they say `pass`. They are not the acceptance result. With two or more checks, a merged manifest is written under `output/merged/` only after every check passed and the post-run recheck passed. One check does not use merge.

On failure the command exits 1, writes `"status": "FAIL"` when the output directory was created, and keeps the collector directory from any check that actually ran. A refusal before execution does not create that directory and does not run the command. The CLI failure JSON stays the historical `{"status", "errors"}` shape. Neither form is a PASS.

A second acceptance of the same contract uses a new output directory and runs the commands again. It does not read the previous manifest as success.

## What this does not establish

- A digest is not a producer identity, a formal proof or permission to merge or deploy.
- Unlisted files, the interpreter and installed packages can still change behavior.
- Model text, an agent report, a green CI badge and the Nemotron advisory do not decide acceptance. The advisory command is unchanged and remains advisory.
- P0 does not bind the command that produced an old manifest. The `commands` field is schema only on that path.
- Same-user races that change a file and put the old bytes back between checks are outside this control, as are mount aliases that the existing ancestry check cannot see.

## Deployment boundary

The contract, the policy file and the `agentguard-accept` program that the release controller trusts need to sit where the coding agent cannot write. The candidate checkout is the wrong place. The implementation rejects a contract path inside `--source`, including a path that enters the checkout through a directory symlink. That is a checked precondition.

It is not a demonstration that the operating system enforces the boundary. A path outside the Git directory can still be writable by the same user. This candidate did not verify a separate user, an immutable mount or a permission mode that the coding agent cannot change. Do not describe that unverified placement as a trusted execution environment.

Rollback of a candidate that has not been tagged: stop passing `--contract` and stop calling `agentguard-accept`. The 0.1.0a8 commands remain the published release. Details are in the [candidate notes](releases/v0.1.0a9.md) and [ADR 0001](adr/0001-acceptance-contract.md).
