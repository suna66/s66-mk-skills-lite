# rule-gen

Generates coding rule files for GitHub Copilot and Antigravity (plus Claude Code with `--with-claude`) from source rules under `rules/**/*.md`. Optionally copies workflow and optional utility skills alongside rules using `--with-skills`, `--with-all`, or `--optional-skill`. Requires Python 3.11+, `uv`, and zero third-party dependencies.

## Layout

```text
git-root/
├── rules/
│   ├── core/security-general.md
│   └── language/typescript.md
├── skills/
│   └── mk-spec/SKILL.md
├── optional-skills/
│   ├── mk-issue/SKILL.md
│   ├── mk-docs/SKILL.md
│   ├── mk-research/SKILL.md
│   ├── mk-plan/SKILL.md
│   ├── mk-security/SKILL.md
│   ├── mk-audit/SKILL.md
│   └── mk-optimize/SKILL.md
└── tools/rule-gen/
    ├── generate-rules.py
    ├── pyproject.toml
    └── README.md
```

## Usage

From the repository root:

```bash
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py -o ../another-project
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py --dry-run
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py --check
```

`-o` / `--output` defaults to the current working directory (relative paths are resolved from the current working directory). Source files are read from `rules/`, `skills/`, and `optional-skills/` two levels above `generate-rules.py`. `--check` exits with `0` when up to date, `1` when updates are needed, and `2` on input/collision errors.

### Copying skills

```bash
# Copy rules + workflow skills (skills/)
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py -o ../another-project --with-skills --dry-run
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py -o ../another-project --with-skills
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py -o ../another-project --with-skills --check

# Copy rules + all skills (skills/ and optional-skills/)
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py -o ../another-project --with-all

# Copy rules + workflow skills + specific optional skills (repeatable)
uv run --project tools/rule-gen tools/rule-gen/generate-rules.py -o ../another-project --with-skills --optional-skill mk-docs --optional-skill mk-issue
```

- `--with-skills`: copies every skill bundle with `SKILL.md` under `skills/`.
- `--with-all`: copies every skill bundle with `SKILL.md` under both `skills/` and `optional-skills/`.
- `--optional-skill <name>`: copies specific skill bundle(s) under `optional-skills/<name>` (repeatable).

Selected skill bundles (including `references/` and other bundled files, excluding Python bytecode caches) are copied into `.github/skills/<skill-name>/` and `.agents/skills/<skill-name>/` (plus `.claude/skills/<skill-name>/` when `--with-claude` is set). Identical files are left untouched; differing files are overwritten. Extra files already present in the destination are not deleted.

`--dry-run` and `--check` cover both rules and any selected skills (`--check` returns `1` if any create/update is needed, `2` on invalid `--optional-skill` names or path conflicts). Without any skill flag, only rules are generated. `--with-claude` also generates `.claude/rules/<name>.md` and copies selected skills to `.claude/skills/<skill-name>/`.

## Source rule format

`rules/language/typescript.md`:

```markdown
---
description: TypeScript coding standards
activation: glob
globs:
  - "**/*.ts"
  - "**/*.tsx"
---

# TypeScript Rules

- Avoid `any` unless justified.
```

`rules/core/security-general.md`:

```markdown
---
description: Common security principles
activation: always
---

# Security Rules

- Do not commit secrets.
```

Source frontmatter supports a strict YAML subset: `description` (optional), `activation` (required: `always` or `glob`), and `globs` (required for `glob`, disallowed for `always`). `globs` must be an indented YAML string list (inline arrays, anchors, and advanced YAML features are unsupported).

## Generated outputs

- `always`: merged lexicographically into `.github/copilot-instructions.md` and written to `.agents/rules/<name>.md` with `trigger: always_on` (plus `.claude/rules/<name>.md` without frontmatter when `--with-claude` is set).
- `glob`: written to `.github/instructions/<name>.instructions.md` with `applyTo` and `.agents/rules/<name>.md` with `trigger: glob` (plus `.claude/rules/<name>.md` with `paths:` when `--with-claude` is set).
- For generated files with YAML frontmatter, `---` stays on line 1 and the generated marker comment is placed immediately after the closing `---`.
- `<name>` is the path relative to `rules/` with `/` replaced by `-` (e.g., `language/typescript.md` -> `language-typescript`).
- Does not generate `AGENTS.md`.

## Safety measures

- Existing target rule/skill files whose contents differ are overwritten regardless of whether they carry the generated marker.
- Only obsolete generated rule files carrying the generated marker comment are deleted (custom files without the marker are preserved).
- All inputs and destination paths are validated before any write occurs; each file is replaced atomically via a temp file (multi-file transactions/rollbacks are not guaranteed).
- Symlinked source or output paths are refused.

Recommended `.gitignore` entries when generating rules locally:

```gitignore
.github/copilot-instructions.md
.github/instructions/
.agents/rules/
.claude/rules/
tools/rule-gen/.venv/
```

**Note:** Git-ignored generated files are not distributed to remote GitHub-hosted agents; this workflow primarily targets local agent setups. Check your agent's documentation for rule-loading behavior.
