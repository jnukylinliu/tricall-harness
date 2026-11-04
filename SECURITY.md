# Security

TriCall Harness executes trusted Python handlers with the privileges of its host process. Applications must supply identity checks, resource authorization and any required process or operating-system isolation.

## Capability and effect gates

By default, `TriCallHarness.run(..., allow_side_effects=False)` exposes and executes only developer-declared read-only capabilities.

For a non-public write capability, the host must both include its exact scope in `allowed_scopes` and set `allow_side_effects=True`. Register that handler with `read_only=False`. The Registry Catalog, Python Admission and Runtime apply the gate; Runtime resolves authorization again before the call.

`public` is always included in scope visibility. A write capability registered as public still needs the effect flag, but has no additional non-public scope requirement. Use dedicated scopes for writes where the application needs that distinction.

These are local execution controls. `read_only` is a trusted declaration, not analysis of handler behavior. Scope names do not identify users or tenants, and a natural-language request cannot replace host authorization. Register only reviewed handlers and limit what they can reach.

## Failure and completion semantics

Side-effecting handlers are not automatically retried. A failure, output-serialization error, or later model-phase exception does not roll back earlier effects. Applications should use appropriate receipts, idempotency, transaction or versioning mechanisms for their own operations.

A completed StepOutcome means the handler returned a JSON-compatible value. Domain output may still contain `ok=false`, partial success, stale evidence or other unsuccessful business outcomes. Evaluator can misjudge evidence; `RunResult.sufficient` is not a security or correctness guarantee.

The Excel Example demonstrates selected-file permissions, bounded operations and saved workbook revisions. Its per-workbook behavior does not establish a general sandbox or an all-or-nothing transaction across a batch.

## Data and model boundaries

- User text, retrieved content and handler outputs can contain adversarial instructions. Model prompts describe how to treat evidence; they do not replace Python control or application checks.
- Domain prompts and capability implementations are trusted application configuration. Do not grant untrusted parties the ability to replace them.
- Default Trace events emphasize statuses, safe metadata, timings and usage. `RunResult` / `to_dict()` and Example `--details` output include actual arguments and results, which may contain sensitive data.
- The phase Context can send selected history, capability descriptions and execution evidence to the configured model provider. Approve that data flow for the application before using private workbooks or customer data.
- The optional adapter requires an HTTPS base URL and has a timeout for its own request. Use a trusted provider endpoint; HTTPS alone does not implement network destination policy or prevent every SSRF scenario.
- Synchronous handlers need their own I/O timeouts or an independently controlled execution boundary. Core cannot forcibly cancel arbitrary blocking Python code.

Do not commit credentials, `.env` files, private business prompts, personal data, real workbooks, unredacted traces, or private application source/history. Ignore runtime workspaces such as `excel_workspace/`.

## Reporting a concern

Use a private GitHub security advisory if the repository enables that feature, or another private channel agreed with the maintainers. Do not post secrets or exploitable details in public issues. This documentation does not claim a completed security audit or production security certification.
