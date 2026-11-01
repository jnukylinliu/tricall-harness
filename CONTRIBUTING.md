# Contributing

Thank you for contributing to TriCall Harness.

1. Open an issue or discussion describing the boundary, contract or specific failure mode you want to improve.
2. Prefer small, focused pull requests with reproducible unit tests.
3. Keep `src/tricall_harness/` domain-agnostic; do not import application models, vendor SDKs or private business logic into the core.
4. Never include `.env`, credentials, private prompts, confidential conversations, real customer data or unredacted traces.
5. Run `python -m unittest discover -s tests -v` and `python examples/basic_demo.py` before proposing changes.
6. Update `docs/CONTRACTS.md` when changing typed payloads or stop conditions.

This is an early-stage, independently maintained project. Public APIs may still evolve; changes should be explicit and well tested.
