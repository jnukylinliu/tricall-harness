# Security

TriCall Harness executes trusted Python handlers with the privileges of its host process. Applications must supply identity checks, resource authorization and any required process or operating-system isolation.

## Capability and effect gates

`Agent` treats every function in `tools`, `skills` and `retrievers` as public and read-only. Use `registry=` for scoped or side-effecting handlers. By default, `run(..., allow_side_effects=False)` excludes all handlers marked `read_only=False`.

Register writes with `read_only=False`. For non-public writes, the host must include the exact scope in `allowed_scopes` and set `allow_side_effects=True`. TriCall checks access when building the catalog, admitting proposals and resolving handlers immediately before execution.

`public` is always included in scope visibility. A write capability registered as public still needs the effect flag, but has no additional non-public scope requirement. Use dedicated scopes for writes where the application needs that distinction.

These are local execution controls. `read_only` is a trusted declaration, not analysis of handler behavior. Scope names do not identify users or tenants, and a natural-language request cannot replace host authorization. Register only reviewed handlers and limit what they can reach.

## Failure and completion semantics

Side-effecting handlers are not automatically retried. A failure, output-serialization error, or later model-phase exception does not roll back earlier effects. Applications should use appropriate receipts, idempotency, transaction or versioning mechanisms for their own operations.

`StepOutcome.status == "completed"` means the handler returned a JSON-compatible value. Check the receipt for `ok=false`, partial success or stale evidence. The Evaluator can misjudge a result. Never use `RunResult.sufficient` to grant access.

The Excel Example demonstrates selected-file permissions, bounded operations and saved workbook revisions. Its per-workbook behavior does not establish a general sandbox or an all-or-nothing transaction across a batch.

## Data and model boundaries

- User text, retrieved content and handler outputs can contain adversarial instructions. Model prompts describe how to treat evidence; they do not replace Python control or application checks.
- Domain prompts and capability implementations are trusted application configuration. Do not grant untrusted parties the ability to replace them.
- The default `full` trace can contain prompts, history, provider bodies, capability inputs and outputs, and errors. Choose a [trace level](docs/OBSERVABILITY.md) appropriate to the host. Use `result.metrics.to_dict()` for operational logs. File export requires an explicit exporter.
- `RunResult`, its JSON/dictionary forms, chained exceptions and Example `--details` output can expose business data even with tracing disabled. Keep sensitive values out of capability names and exception class names.
- Changing trace retention does not change the content sent to a model. The provider can receive history, capability descriptions and execution evidence. Approve that data flow before using private workbooks or customer records.
- The optional adapter requires an HTTPS base URL and has a timeout for its own request. Use a trusted provider endpoint; HTTPS alone does not implement network destination policy or prevent every SSRF scenario.
- Synchronous handlers need their own I/O timeouts or an independently controlled execution boundary. Core cannot forcibly cancel arbitrary blocking Python code.

Do not commit credentials, `.env` files, private business prompts, personal data, real workbooks, unredacted traces, or private application source/history. Ignore runtime workspaces such as `excel_workspace/`.

## Reporting a concern

Use a private GitHub security advisory if the repository enables that feature, or another private channel agreed with the maintainers. Do not post secrets or exploitable details in public issues. This documentation does not claim a completed security audit or production security certification.
