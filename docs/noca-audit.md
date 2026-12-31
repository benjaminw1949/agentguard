# Offline NOCA audit summary (experimental)

NVIDIA Open Computer Agent (NOCA) is an experimental computer-use research
toolkit. This optional adapter only summarizes a saved event page.
It never starts NOCA, invokes a model, contacts a controller, executes an action,
replays an event or changes approvals.

## Keep the summary outside acceptance

AgentGuard's validator and [Trusted Acceptance Contract](acceptance-contract.md)
do not invoke this command automatically. The summary grants no authority and
the validator rejects it as an evidence manifest.

**Never configure this command as a required check** in a contract or run it
through `agentguard-collect` to satisfy a check. Exit 0 means only that the
page parsed successfully. Even an empty page exits 0, so the collector could
record a passing check without testing the work.

## Use a synthetic page first

Save the following as a local JSON file outside the development checkout:

```json
{"events":[{"seq":1,"kind":"created","data":{}},{"seq":4,"kind":"audit","data":{}}]}
```

Run `python -m agentguard.noca_audit --events /path/to/page.json` from a reviewed
checkout. An installed candidate also exposes `agentguard-noca-audit`.
Supply `--events` exactly once and spell it in full. Argument errors exit 2
with a generic message that omits the arguments.

Use a stable local regular file in a directory you control. The adapter checks
the file type with `lstat` and then opens the path separately. Keep the file
and its parent directories unchanged until reading finishes. A concurrent
writer could replace the file between those operations. See the
[security boundary](../SECURITY.md).

Save JSON as UTF-8 without a byte order mark. The limits are 1 MiB of input
bytes and 1,000 events, inclusive. Empty pages and sequence gaps are valid
because NOCA sequences can be global and paginated. Invalid encoding, invalid
JSON, duplicate keys, malformed events, repeated or descending sequence
numbers and over-limit pages return `INVALID_INPUT` and exit 1.

The summary includes a SHA-256 digest of the original bytes, sequence bounds
and aggregate event counts. It omits event payloads, task identifiers,
arbitrary event kinds and input paths.

An operator may supply an already saved managed CLI event response (the
`events` object) or native agent successful `events` response envelope. This
adapter does not obtain traces itself. Keep the original private because screenshots,
free text and other event payloads may contain confidential records. A digest
does not authenticate the producer. The summary cannot establish task identity,
event completeness, real approvals, execution effects or successful completion.

## Source and license

Schema reference only, no upstream code or assets incorporated: NVIDIA/NOCA
revision [aed0646](https://github.com/NVIDIA/NOCA/tree/aed0646b0ff4baab6210825a62e873c46b3a8e36),
[store.events](https://github.com/NVIDIA/NOCA/blob/aed0646b0ff4baab6210825a62e873c46b3a8e36/agent/src/noca_agent/store.py#L752-L762)
and [native CLI event response](https://github.com/NVIDIA/NOCA/blob/aed0646b0ff4baab6210825a62e873c46b3a8e36/agent/src/noca_agent/cli.py#L320-L339).
NVIDIA-authored NOCA source is [Apache-2.0](https://github.com/NVIDIA/NOCA/blob/aed0646b0ff4baab6210825a62e873c46b3a8e36/LICENSE);
third-party components retain their own terms. None are needed here.
Synthetic schema tests are not a live NOCA or controller compatibility test.
Rollback: stop using this optional command; all existing gate paths are unchanged.
