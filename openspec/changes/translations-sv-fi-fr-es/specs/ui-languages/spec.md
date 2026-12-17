## ADDED Requirements

### Requirement: User interface languages
The plugin SHALL provide its user interface in English, German, Swedish, Finnish, French, Spanish and Ukrainian: the `tr_msg` messages, the texts of the `@default` keys and the dialog texts. The language SHALL be chosen by the first two letters of QGIS's locale setting (`locale/userLocale`); regional variants SHALL use the file of their language. `i18n/languages.json` SHALL list every language with a status `source`, `reviewed` or `draft`, and for a reviewed language its reviewer and date.

#### Scenario: Swedish QGIS
- **WHEN** QGIS runs with the locale `sv_SE` and the plugin loads
- **THEN** the message "Simulation finished" is shown in Swedish and the dialogs show Swedish labels

#### Scenario: Ukrainian QGIS
- **WHEN** QGIS runs with the locale `uk_UA` and the plugin loads
- **THEN** the message "Simulation finished" is shown in Ukrainian and the dialogs show Ukrainian labels

#### Scenario: Regional variant
- **WHEN** QGIS runs with the locale `fr_CH`
- **THEN** the plugin uses the French translation

### Requirement: English fallback
The plugin SHALL always install the English translation and, after it, the translation of the user's language, so that a text missing in that language and every text of a language without translation is shown in English, never as a key. A missing or empty locale setting SHALL count as English. On unload the plugin SHALL remove the translators it installed.

#### Scenario: Language without translation
- **WHEN** QGIS runs with the locale `it_IT`
- **THEN** the info text of the dynamic pipe sizing is shown in English and not as `dynamic_pipe_sizing_info`

#### Scenario: Text missing in a language
- **WHEN** a text has no Finnish translation and QGIS runs in Finnish
- **THEN** the text is shown in English

#### Scenario: Reload
- **WHEN** the plugin is reloaded three times
- **THEN** exactly the translators of the last load are installed

### Requirement: Draft notice
When the active language has the status `draft` in `languages.json`, the plugin SHALL show once per QGIS profile and language an info in the QGIS message bar, in that language, saying that the translation is a draft and naming `districts.support@equa.se` and the wiki page "Known bugs" for reports. The notice SHALL NOT block the plugin's start and SHALL NOT be shown for a language with the status `reviewed` or `source`.

#### Scenario: First start in a draft language
- **WHEN** the plugin starts the first time in Spanish and Spanish is `draft`
- **THEN** a Spanish info in the message bar names the support address, and the next start shows none

#### Scenario: Reviewed language
- **WHEN** Swedish has the status `reviewed`
- **THEN** no notice is shown in Swedish

### Requirement: Complete translations
Every language of `languages.json` other than English SHALL have a translation for every `tr_msg` text of the plugin sources and for every non-obsolete entry of `districts_en.ts`. The placeholders `{…}` of a translation SHALL equal those of its source, and the HTML tags of a translation SHALL equal those of its English text. The tests SHALL fail otherwise and name the missing or differing entries per language. `languages.json` and the `.ts` and `.qm` files in `i18n/` SHALL list the same languages.

#### Scenario: New message without Finnish
- **WHEN** a change adds `tr_msg("Pipe potential saved")` with German, Swedish, French and Spanish translations only
- **THEN** the message test fails and names the text for Finnish

#### Scenario: Placeholder lost
- **WHEN** the French translation of "Version {} does already exist!" has no `{}`
- **THEN** the message test fails and names the entry

#### Scenario: Language file without status
- **WHEN** `districts_it.ts` exists but `languages.json` has no `it`
- **THEN** the test fails

### Requirement: Glossary
`i18n/glossary.md` SHALL hold the terms of the translations with one column per language and, per language, the form of address and the terms kept in English. The translations SHALL use the glossary's terms.

#### Scenario: Term corrected in a review
- **WHEN** the Swedish review replaces a term in the glossary
- **THEN** every Swedish entry using the old term is changed to the new one in the same commit
