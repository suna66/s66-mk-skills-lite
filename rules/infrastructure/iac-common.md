---
description: IaC environment protection, change analysis, and infrastructure execution approval boundaries
activation: glob
globs:
  - "**/*.tf"
  - "**/*.tfvars"
  - "**/*.tf.json"
  - "**/*.tfvars.json"
  - "**/*.tofu"
  - "**/*.tofu.json"
  - "**/.terraform.lock.hcl"
  - "**/cdk.json"
  - "**/*stack.ts"
  - "**/*stack.py"
  - "**/*Stack.ts"
  - "**/*Stack.py"
  - "**/*.bicep"
  - "**/*.bicepparam"
  - "**/Pulumi.yaml"
  - "**/Pulumi.*.yaml"
  - "**/Chart.yaml"
  - "**/*cloudformation*.yml"
  - "**/*cloudformation*.yaml"
---

# IaC Common Rules

- Apply to all infrastructure-as-code (IaC) files alongside always-active core security rules. Tool-specific rules may add safeguards but never relax these boundaries; stricter active read-only/audit skill boundaries (e.g., `mk-security`) always take precedence over allowed checks below.
- Identify target account/subscription, region, environment, stack/workspace, persistent data, shared resources, and production dependencies before proposing changes; stop if the target is ambiguous.
- Prefer non-destructive updates—treat deletion, replacement, recreation, or ownership loss as potentially destructive even when the code diff looks small.
- Preserve existing IAM, network, encryption, logging, and deletion-protection controls unless an approved change explicitly modifies them; never weaken security controls to fix a failed deployment or pass checks.
- Protect IaC state, plans, and generated artifacts that may contain sensitive values; never expose raw secrets in output or reports, and flag materially expensive resources or cost spikes when visible.
- Non-mutating local checks (format, lint, static analysis, synth, validate, diff/plan) are allowed only after assessing scripts, hooks, plugins, and provider side effects—and only when not forbidden by an active read-only skill.
- Require explicit per-target, per-change-set approval before any deploy, apply, destroy, state mutation, import, resource move, backend migration, bootstrap, CI/CD infra trigger, or mutating remediation; never bypass approval via auto-approve flags, SDKs, or alternate paths, and reconfirm after any material change.
- Before requesting mutation approval, present: (1) target account/subscription, region, env, and stack/workspace, (2) current diff/plan results (or why unavailable), (3) create/update/replace/delete impact on persistent/shared resources, (4) IAM, public exposure, network, encryption, logging, and deletion-protection changes, and (5) material cost or residual risks.
- Report observed check results separately from assumptions, disclose skipped checks, and never suppress IaC security findings without narrow, documented justification and approval.
