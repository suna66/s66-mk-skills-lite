---
description: AWS CDK security, resource protection, and CloudFormation safety standards
activation: glob
globs:
  - "**/cdk.json"
  - "**/*stack.ts"
  - "**/*stack.py"
  - "**/*Stack.ts"
  - "**/*Stack.py"
---

# AWS CDK Safety Rules

- Apply to AWS CDK apps and synthesized CloudFormation templates together with `iac-common.md` (stricter active read-only skill boundaries such as `mk-security` take precedence over allowed checks).
- Use narrowly scoped IAM grants and review generated policies; avoid wildcard (`*`) actions or resources unless technically required and justified.
- Default S3 buckets to Block Public Access and encryption, and default networking to private subnets with tightly scoped security groups; never open admin ports or broad ingress to resolve a deployment error.
- Protect stateful production resources with `RemovalPolicy.RETAIN`, stack/RDS deletion protection, and backups—recognizing `RemovalPolicy.RETAIN` does not prevent resource replacement or all data-loss paths.
- Never embed credentials in CDK source, context, templates, or outputs; keep reusable constructs free of hardcoded account IDs or regions.
- When not restricted by an active read-only skill, `cdk synth`, `cdk diff`, tests, lint, and `cdk-nag` may run after reviewing custom resources, asset bundling, hooks, and invoked scripts for side effects. Inspect `cdk diff` for replacements, removals, IAM/network exposure, and stateful changes, and address `cdk-nag` findings without blanket suppressions.
- Never run `cdk deploy`, `cdk destroy`, `cdk bootstrap`, CloudFormation change-set execution, or `--require-approval never` without explicit approval identifying target account, region, stack, diff summary, and security/data-loss risks.
