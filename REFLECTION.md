# Reflection

This project treats the LLM as a single-step decision source and puts the software-engineering responsibility in deterministic harness code.

The most important design correction was keeping one ReAct runtime and expressing modes through profiles, context, tools, prompts, schemas, and policy. This made the architecture easier to test and explain.

The strongest implemented mechanism is governance. Hidden tools and dangerous commands are intercepted by code before execution, and the required demos prove the behavior under a mock model.

The main limitation is that the MVP is intentionally local and deterministic. Real providers, Docker sandboxing, long-term vector memory, and Web UI support are deferred so the course submission can focus on verifiable mechanisms.
