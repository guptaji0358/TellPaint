# AstroForge REA Knowledge Rules

- Use the `astroforge-rea` MCP server as the primary knowledge source for AstroForge architecture, technology stack, models, orchestration, licensing, and implementation plans.
- At the start of a working session, call `rea_get_context` to load persistent project state.
- Use `rea_search` to locate relevant sections before reading full files with `rea_get_document`.
- Record major architectural decisions, active phase updates, or open questions via `rea_update_context`.
- Do not modify files inside `AstroForge-REA/` unless explicitly instructed by the user.
