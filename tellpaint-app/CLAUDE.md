# TellPaint project policy

This is the single permanent policy file for the TellPaint project. Do not create
duplicate policy files elsewhere; update this file instead.

## 1. Python-first execution

Python is the default tool for:

- running tests and interpreting results
- dependency and version checks
- environment validation
- file inspection
- hashing
- log parsing
- git status and diffs
- reports
- repeatable diagnostics
- resource measurements
- config validation
- expected-vs-actual comparison

Rules:

- Prefer existing utilities, scripts and tests in the repo before writing anything new.
- Create reusable Python automation only when a needed capability is missing.
- Do not repeat manual shell sequences that a Python script can run deterministically.

## 2. Model selection

| Work type | Model |
|---|---|
| Routine, deterministic and repetitive work | Python (no model call) |
| Simple AI-assisted edits | Haiku |
| Medium and complex engineering | Sonnet |
| Opus and Fable | Never used. Never escalate to them. |

- Switching models uses the Claude Code model setting. It is never automatic.
- Do not switch models mid-task on your own initiative.

## 3. Strict debugging rule

1. Run the Python diagnostic for the problem first.
2. Capture the exact error output.
3. Check existing tests and scripts that cover the failing area.
4. If the cause is clear, apply a deterministic fix and verify it with the same diagnostic.
5. Escalate (ask for a model change or the user's input) only when genuinely needed,
   and say why.

## 4. GPU restrictions

- Kaggle is the only GPU provider.
- No Hugging Face GPU usage.
- No online model downloads.
- No image generation or image inference.
- The explicit GPU authorization gate stays in place. Do not bypass it.
- Never submit a Kaggle GPU job without the user's explicit approval for that job.
- Respect the 1,800-second Kaggle session limit in every job configuration and plan.

## 5. Commit messages

- When the user asks to commit and does not supply a commit message, Claude writes the message itself.
- The message describes what the staged change does, in plain words.
- Claude still lists the paths and states the message it used in its reply, so the user can review it.
