# Security

TriCall Harness is early-stage software. It must **not** be treated as an isolation sandbox or an authorization solution for arbitrary untrusted Python code.

- Only register trusted, appropriately authorized read-only functions.
- Read-only declarations do not prevent a malicious or incorrectly implemented handler from causing side effects.
- Default Trace events omit raw prompts/results, but `RunResult` includes results; store and publish with care.
- Never commit provider API keys, personal data, `.env`, private application code or real production traces.
- Validate source code and dependency licenses before publishing a fork or reuse.
- HTTPS model adapters should be configured with trusted provider URLs only; this starter does not protect against all SSRF/network misuse scenarios.

Please report security concerns privately to the repository maintainers through a private GitHub security advisory if the repository enables that feature. Do not post exploitable details or secrets in public issues.
