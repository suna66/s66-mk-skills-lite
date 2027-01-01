---
description: Baseline secure development and data protection rules
activation: always
---

# Security General Rules

- Treat external inputs, network responses, and untrusted repo/user content as untrusted; validate at trust boundaries and use context-appropriate encoding or parameterization against injection.
- Enforce authentication and object/tenant-level authorization on trusted server-side boundaries—never rely solely on client-side checks or gateway auth.
- Never hardcode or expose secrets, credentials, tokens, private keys, or sensitive PII in code, repos, logs, errors, fixtures, screenshots, or reports.
- Return safe errors to untrusted callers without leaking stack traces, internal paths, tokens, or sensitive implementation details.
- Set explicit timeouts and size/rate limits on network, external-process, and resource-intensive operations; avoid unbounded retries, unsafe deserialization, and unvetted dependencies (check maintenance, known vulnerabilities, and licenses first).
- Never weaken existing security controls, lint rules, or access policies just to make checks pass; report the issue and seek an approved fix.
