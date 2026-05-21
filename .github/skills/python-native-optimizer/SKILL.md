---
name: python-native-optimizer
description: 'Optimize Python programs for native-feeling performance. Use when improving speed, latency, throughput, responsiveness, algorithms, design patterns, async asyncio, multithreading, multiprocessing, profiling, caching, batching, or refactoring slow Python code while preserving correctness.'
argument-hint: 'Python files, package, command, benchmark goal, or performance problem to optimize'
user-invocable: true
---

# Python Native Optimizer

Use this skill to make Python applications feel fast, responsive, and maintainable. The workflow favors measured improvements, clean architecture, and the right concurrency model for the bottleneck instead of sprinkling threads everywhere and hoping the GIL politely looks away.

## When to Use

Use this skill when asked to:

- Speed up Python code, CLIs, scripts, services, pipelines, or packages.
- Improve latency, throughput, startup time, responsiveness, or perceived native-app feel.
- Profile slow code and identify bottlenecks before changing architecture.
- Choose better algorithms, data structures, caches, batching, streaming, or lazy loading.
- Refactor Python code with clearer design patterns while preserving output behavior.
- Add or review `asyncio`, async HTTP, multithreading, multiprocessing, executors, queues, or worker pools.
- Make independent I/O work run concurrently while keeping deterministic user-facing output.

Do not use this skill for speculative rewrites when no performance goal, slow behavior, or architecture concern is present.

## Operating Principles

- **Measure before optimizing.** Establish a baseline with tests, benchmarks, logs, or realistic dry-runs.
- **Correctness beats cleverness.** Add behavior tests before risky refactors, especially around user-visible output.
- **Algorithms first, concurrency second.** Reducing complexity usually beats adding scheduling overhead.
- **Concurrency belongs at orchestration boundaries.** Keep low-level services simple unless they own a clear parallel workload.
- **Prefer bounded work.** Use explicit timeouts, pool sizes, queue limits, retry limits, and cancellation paths.
- **Preserve stable output.** Concurrent tasks may finish out of order; final reports, lists, and logs should remain deterministic when users depend on order.
- **Keep secrets out of logs.** Profiling and debug output must not print `.env`, tokens, keys, credentials, cookies, or private payloads.

## Workflow

1. **Understand the target**
   - Identify the exact Python entrypoint, slow command, module, function, or user-visible workflow.
   - Read relevant code before editing and note runtime dependencies, external services, data sizes, and existing tests.
   - Define the performance objective: lower startup time, lower wall-clock runtime, lower p95 latency, higher throughput, less memory, or smoother responsiveness.

2. **Reproduce and baseline**
   - Run the existing tests to capture the current correctness state.
   - Run an existing benchmark, realistic dry-run, profiler, or focused timing harness.
   - Record enough baseline data to compare later: command, dataset/fixture, environment, wall time, hot functions, and major I/O waits.
   - If no benchmark exists, create the smallest repeatable benchmark that exercises the suspected hot path.

3. **Classify the bottleneck**
   - Algorithmic complexity: repeated nested scans, repeated sorting, linear lookups in loops, duplicate parsing, or redundant recomputation.
   - I/O-bound: network calls, filesystem work, subprocesses, database/API waits, local model calls, or blocking third-party libraries.
   - CPU-bound: parsing large data, compression, image/data processing, math, serialization, tokenization, or pure-Python loops.
   - Coordination overhead: excessive thread/process creation, locks, queue contention, shared mutable state, or event-loop misuse.
   - Memory pressure: loading too much data, unnecessary copies, large intermediate lists, or retaining stale caches.

4. **Pick the least risky improvement**
   - Start with clearer data flow, better data structures, reduced repeated work, batching, streaming, or caching.
   - Refactor toward simple seams before optimizing: pure functions, adapters, dependency injection, typed records, and orchestration-level pipelines.
   - Add concurrency only when the bottleneck type and benchmark make it likely to help.
   - Keep public APIs and output formats stable unless the user explicitly requests a breaking change.

5. **Implement incrementally**
   - Make small changes that can be tested independently.
   - Avoid unrelated reformatting or broad rewrites.
   - Add tests for any behavior that could regress during optimization.
   - Keep fallbacks for external integrations so one slow or failed dependency does not crash the whole app when graceful degradation is appropriate.

6. **Validate and compare**
   - Run the same correctness tests as the baseline.
   - Rerun the benchmark or timing harness under comparable conditions.
   - Compare before/after metrics and note tradeoffs such as memory use, complexity, readability, or external service load.
   - If there is no measurable improvement, revert or keep only the readability-safe refactor and explain why.

7. **Document the result**
   - Summarize what changed, why it is faster, and how it was verified.
   - Include actual measured numbers from the session when available; mark estimates clearly.
   - Note follow-up ideas separately from completed work.

## Bottleneck Decision Tree

- **No tests?** Add focused regression tests before changing performance-sensitive behavior.
- **No benchmark?** Create a minimal timing harness or use a realistic fixture/live dry-run before claiming speedups.
- **Repeated nested scans or lookups?** Replace with dictionaries, sets, indexes, grouping, heaps, or precomputed maps.
- **Repeated parsing or model/API calls?** Cache stable results, batch requests, or move parsing outside loops.
- **Many independent network/file calls?** Use `asyncio` with async libraries, or a bounded thread pool when dependencies are synchronous.
- **Blocking sync library with no async API?** Use threads at the boundary; do not block an event loop directly.
- **CPU-heavy pure Python?** Improve the algorithm first, then consider vectorized/native libraries, multiprocessing, or compiled extensions.
- **Small fast tasks?** Avoid concurrency overhead; a simple loop may be faster and easier to maintain.
- **Shared mutable state?** Redesign ownership, use immutable records, or add explicit synchronization before parallelizing.
- **Already fast enough?** Stop, document measured results, and avoid speculative complexity.

## Concurrency Choices

### Use `asyncio` when

- There are many concurrent I/O operations and async-compatible libraries are available.
- You need cancellation, timeouts, and structured orchestration for high fan-out work.
- The application already has an event loop or can expose async boundaries cleanly.

Guidelines:

- Use `asyncio.gather` or task groups with bounded concurrency via semaphores.
- Keep CPU-heavy work off the event loop.
- Add per-request timeouts and handle partial failures.
- Preserve deterministic output by storing each result with its original index/key before final formatting.

### Use threads when

- Work is I/O-bound but uses synchronous blocking libraries.
- You need simple parallelism around network calls, filesystem operations, subprocess waits, or local services.
- The codebase is synchronous and an async rewrite would be larger than the performance problem justifies.

Guidelines:

- Use `ThreadPoolExecutor` with a clear `max_workers`.
- Keep thread creation at orchestration boundaries.
- Avoid writing shared state from workers; return values and merge them centrally.
- Add timeouts around futures when external services can hang.

### Use processes when

- Work is CPU-bound and cannot be improved enough with algorithms or native/vectorized libraries.
- The workload can be serialized cheaply and split into independent chunks.
- Startup and IPC overhead are smaller than the CPU savings.

Guidelines:

- Use `ProcessPoolExecutor` only for coarse enough tasks.
- Pass simple immutable inputs and outputs.
- Avoid sharing clients, sockets, loggers, or open file handles across process boundaries.
- Measure memory overhead as well as wall-clock speed.

### Avoid concurrency when

- The task is small, ordered, stateful, or dominated by Python scheduling overhead.
- The external service has strict rate limits or cannot handle parallel requests.
- Correctness depends on subtle shared mutable state that is not yet tested.
- A better algorithm removes the bottleneck entirely.

## Design Patterns to Prefer

- **Strategy/adapters:** Hide interchangeable HTTP clients, parsers, summarizers, caches, storage backends, or execution models behind small interfaces.
- **Pipeline/work queue:** Split independent stages such as fetch, parse, summarize, format, and send; parallelize only the independent stages.
- **Dependency injection:** Inject clients, clocks, executors, paths, config, and sleep/time functions so tests stay deterministic and fast.
- **Immutable/typed records:** Use dataclasses, named tuples, or typed models for data passed between workers.
- **Pure hot-path functions:** Keep parsing, normalization, filtering, and formatting side-effect free where possible.
- **Facade/orchestrator:** Put concurrency and fallback policy in a top-level service or pipeline rather than scattering it across utility functions.
- **Circuit breaker/fallback:** For external dependencies, degrade sections independently and surface actionable logs instead of failing the whole run.

## Algorithm Checklist

- Replace repeated list membership checks with sets.
- Replace repeated object searches with dictionaries keyed by normalized IDs.
- Precompute expensive normalization, regexes, parsed timestamps, or lookup tables.
- Avoid sorting inside loops; sort once or use heaps for top-k work.
- Stream large files/responses when full materialization is unnecessary.
- Use generators carefully when they reduce memory without making code obscure.
- Batch expensive API/database/model calls when safe.
- Avoid duplicate network requests and repeated filesystem stats.
- Prefer standard-library or mature library implementations for complex algorithms.
- Keep deterministic ordering for user-facing output even when using sets/maps internally.

## Quality Gates

A Python optimization task is complete only when:

- Existing tests pass.
- New or updated tests cover the behavior, failure mode, or concurrency ordering risk touched by the change.
- The optimized path is benchmarked or timed against the baseline with comparable inputs.
- The summary includes actual before/after metrics when available, including command and environment context.
- The code remains readable, typed where practical, and aligned with the project's architecture.
- Concurrency has bounded workers/tasks and explicit timeout/error behavior.
- Logs and profiler output do not reveal secrets.
- Fallback behavior is clear for slow, empty, malformed, or failed external dependencies.

## Anti-Patterns

- Adding threads or async without measuring the bottleneck.
- Rewriting working code wholesale before adding regression tests.
- Hiding exceptions so failures look like successful empty results without logs.
- Blocking the event loop with synchronous network, filesystem, or CPU-heavy work.
- Creating unbounded tasks, thread pools, process pools, queues, or caches.
- Sharing mutable global state across workers without ownership or synchronization.
- Claiming a speedup without running comparable before/after measurements.
- Optimizing microseconds while ignoring seconds of network/model latency.
- Making code much harder to understand for a tiny or unmeasured performance gain.

## Example Prompts

- `Use the python-native-optimizer skill to speed up src/dailysummary/pipeline.py without changing output behavior.`
- `Use the python-native-optimizer skill to profile this package and recommend async/threading changes.`
- `Use the python-native-optimizer skill to refactor slow Python code with better algorithms and benchmarks.`
- `Use the python-native-optimizer skill to make this CLI feel more native and responsive.`
- `Use the python-native-optimizer skill to review whether this workload should use asyncio, threads, or processes.`
