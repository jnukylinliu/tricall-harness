# Development Roadmap (ideas, not release promises)

## Current foundation

- [x] Brand and philosophy: **TriCall Harness — A boundary-based Harness philosophy**
- [x] Independent Python package, no SentimentX or domain dependencies
- [x] Three LLM phase ports and deterministic Python Runtime/Replanner
- [x] Read-only Tool / Skill / Retriever registry
- [x] Scope filtering, input validation, deduplication and run budgets
- [x] Read-only retry policy and error boundaries
- [x] Typed outcomes and basic structured Trace
- [x] Deterministic context selection / bounded evidence excerpts
- [x] Offline scripted full-loop example and CI tests
- [x] Optional minimal OpenAI-compatible HTTPS adapter

## Next: Reliability and visibility

- [ ] Runtime timeout/cancellation contracts (with external isolation where necessary)
- [ ] Structured status transitions for `pending`, `completed`, `skipped`, `failed`
- [ ] Trace schema stability and per-phase latency/token distributions
- [ ] Pluggable retry/backoff with explicit idempotency semantics
- [ ] Tool output schema validation and data freshness metadata

## After that: Context and orchestration efficiency

- [ ] User-replaceable Context Strategy and Catalog filtering policies
- [ ] Evidence relevance ranking under token budgets
- [ ] Optional validated Fast Path for deterministic FAQ / direct lookups
- [ ] Offline task benchmarks to quantify correctness, latency and token costs
- [ ] Optional MCP adapter; keep MCP outside the core Runtime contract
- [ ] Support asynchronous tools and controlled concurrency where justified

## Lower priority in this use case

- [ ] Durable execution / checkpoint recovery
- [ ] Distributed queues and worker deployment
- [ ] Multi-agent coordination graphs
- [ ] Full observability UI and hosted evaluation service

Do not implement features solely to fill out an architecture diagram. Preserve a small, independently testable core. SentimentX integration, if ever pursued, is a separate decision.
