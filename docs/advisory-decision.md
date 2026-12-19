# Optional advisory decision (0.1.0a7 alpha)

The validator, collector and merger remain offline. The separate `agentguard-decision`
command defaults to deterministic local rules and uses only the Python standard library.
It suggests evidence inspection, manual review or evidence repair. It never grants
permission, runs commands, changes permissions, writes evidence, or overrides validation.
A declared `pass` is untrusted input, not authenticated provenance. This advisory must
never be used as a release gate or as proof of safety.

```sh
python3 -m agentguard.decision --validation pass --action read --risk low
# Installed entry point: agentguard-decision with the same arguments.
```

All three fields are mandatory enums:

| Field | Accepted values |
| --- | --- |
| validation | pass, fail, unknown |
| action | read, write, delete, unknown |
| risk | low, high, unknown |

No free text, paths, commands, repository contents, history or customer records are
accepted. Do not encode private information into these categories. Only the enum state
and fixed question text are sent. Arguments and provider error text are never echoed.
Output has fixed fields `advisory_only`, `classification`, `source`, and `reason`.
Exit 0 means an advisory was produced, including fallback; it does not mean validation
passed. Invalid arguments exit 2 without repeating supplied values.

Local rules: `fail` suggests `repair_evidence`; `pass` + `read` + `low` suggests
`inspect_evidence`; all other combinations suggest `manual_review`.

## Experimental NVIDIA adapter

Only `pass` + `read` + `low` is eligible for an advisory request. All other states
stay local with `source=deterministic` and `reason=local_rules`, even with opt-in.
Select both `--provider nemotron` and `--allow-network` to permit one HTTPS request.
Provision `NVIDIA_API_KEY` in the environment through your own secret manager; never
put its value in arguments, evidence, logs or this repository. No key is needed locally.

```sh
python3 -m agentguard.decision --validation pass --action read --risk low \
  --provider nemotron --allow-network --timeout 5
```

The destination is fixed to `https://integrate.api.nvidia.com/v1/systemone`, with
model `nvidia/nemotron-3.5-decision-8b`. Redirects, environment proxies and retries
are disabled. `--timeout` is a finite socket-operation timeout in (0, 30] seconds
(default 5), not a whole-process deadline; platform DNS and repeated partial reads
can take longer. The response is capped at 16 KiB. No service response text,
credential, headers or exception details are printed.

The adapter uses a named `noul` question; a finite probability of at least 0.95 suggests
routine evidence inspection, otherwise manual review. This is a conservative local
threshold, with no accuracy or calibration claim. Failed or uncertain local states
cannot be softened by a model answer. Timeout, missing key, HTTP errors (including
redirects), malformed or oversized JSON, invalid probabilities, and unknown adapter
classifications use the deterministic fallback with `reason=adapter_unavailable`.
For eligible states with the provider selected but no network opt-in, the reason is `network_disabled`.

The vendor-neutral Python `Adapter` protocol accepts a sanitized enum dictionary and
socket timeout, and returns one of the three classification strings. `decide` rechecks
that result and only consults the adapter for routine inspection. Adding another provider requires an
explicit reviewed CLI change; arbitrary URLs, models and prompts are unsupported.

## Verification and limits

The [NVIDIA hosted API reference](https://build.nvidia.com/nvidia/nemotron-3.5-decision-8b/apireference)
and [model card](https://build.nvidia.com/nvidia/nemotron-3.5-decision-8b/modelcard)
describe the bearer-authenticated request, string state and named question.
The adapter checks the returned model identifier and `answers.routine.type` and
`answers.routine.noul` fields. A maintainer smoke request using the synthetic
routine state returned HTTP 200 and passed these checks on 2026-12-19.
This single observation establishes neither service availability nor model quality.
Access may require preview authorization. Automated tests mock the transport.
