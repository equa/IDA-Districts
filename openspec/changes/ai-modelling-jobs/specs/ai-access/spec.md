## ADDED Requirements

### Requirement: Read only per project
`public.ai_settings` SHALL have the column `read_only` (true by default); `upgrade.py` SHALL add it with true to the table of an old project at the next version load. The AI tab SHALL show a checkbox "Read only" in its first row with the project's value; changing it SHALL save at once with `changed_by` and `changed_at`, and SHALL be possible only in a project that allows the assistant. While it is on, the tab's status line SHALL say "read only" and the Permission dialog SHALL show the tools of kind `writes` disabled.

#### Scenario: Old project
- **WHEN** a version of a project whose `ai_settings` has no `read_only` is loaded
- **THEN** the column exists with true and the checkbox is checked

#### Scenario: Unchecked by a colleague
- **WHEN** one user unchecks "Read only" in a project
- **THEN** another user of the same project database sees it unchecked, with the name of the user who changed it

#### Scenario: Tools greyed out
- **WHEN** "Read only" is on and the Permission dialog opens
- **THEN** `solver_debug` and the job tools are listed but cannot be checked
