---
description: Terraform and OpenTofu security, state management, and infrastructure safety standards
activation: glob
globs:
  - "**/*.tf"
  - "**/*.tfvars"
  - "**/*.tf.json"
  - "**/*.tfvars.json"
  - "**/*.tofu"
  - "**/*.tofu.json"
  - "**/.terraform.lock.hcl"
---

# Terraform and OpenTofu Safety Rules

- Apply to Terraform and OpenTofu configs, modules, providers, backends, and state operations together with `iac-common.md` (stricter active read-only skill boundaries such as `mk-security`—which prohibit `terraform plan` and live provider calls—take precedence over allowed checks).
- Use an encrypted, access-controlled, locked remote backend with a tested recovery strategy for production; never commit `.tfstate*`, plan files, credentials, or `.terraform/` to version control.
- Pin provider/module versions, maintain `.terraform.lock.hcl`, use least-privilege credentials isolated between prod and non-prod, and avoid silent changes to backend, workspace, state address, provider aliases, or ownership.
- Avoid plaintext secrets in variables, outputs, state, and logs (`sensitive = true` hides CLI display but does not encrypt state); use `lifecycle { prevent_destroy = true }` on critical resources while recognizing it does not protect deleted config blocks.
- When not restricted by an active read-only skill, offline checks (`fmt -check`, `validate`, Checkov/Trivy) and `plan` (distinguishing offline validation from remote-state refresh/provider calls and reviewing data sources/provisioners first) may run; inspect plans for create/update/delete/replace and IAM/network/encryption/data changes without suppressing scanner findings silently.
- Require explicit approval (identifying provider target, workspace, backend, environment, and current plan; re-plan after config changes) before `apply`, `destroy`, `-auto-approve`, `import`, `state mv`/`rm`/`push`, `force-unlock`, backend/workspace migrations, or `init` with backend reconfiguration flags.
