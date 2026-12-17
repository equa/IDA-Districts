## Why

The Districts Modeler is translated into German and English only. EQUA's users in Sweden, Finland, France and Spain
see English, and every user whose QGIS language has no translation file sees raw keys such as `invoked_features`
or `dynamic_pipe_sizing_info` in dialogs and info texts: those texts have only a key as source and their English
wording exists only in `districts_en.qm`, which is loaded for English only.

## What Changes

- Four new languages: Swedish, Finnish, French and Spanish (`i18n/districts_{sv,fi,fr,es}.ts` and `.qm`), with
  every entry of the German translation: the `tr_msg` messages, the keys of `@default` and the dialog texts.
- The translations are written from the English by Claude, with one glossary (`i18n/glossary.md`: terms, form of
  address, terms that stay English). A language is a draft until a native speaker at EQUA has reviewed it.
- `i18n/languages.json` lists each language with its status (`source`, `reviewed`, `draft`), reviewer and date.
- English fallback: the plugin always installs `districts_en.qm`, then the translation of the user's locale, so a
  missing text or an untranslated locale shows English instead of a key. The translators are removed on unload.
- In a draft language the plugin shows once a notice in that language: the translation is a draft, errors go to
  `districts.support@equa.se` or the wiki page "Known bugs".
- The message tests are strict for every language of `languages.json`: a `tr_msg` text, an entry of
  `districts_en.ts` or a placeholder missing in one language fails. **BREAKING** for development: a change that
  adds a user text adds it in six files (de, en where needed, sv, fi, fr, es).
- Ukrainian (`i18n/districts_uk.ts` and `.qm`, `uk_UA`) as a fifth language, a draft like the others. It was
  asked for while batch 2 waited for the Swedish review and is delivered on its own, with its glossary column.
- Delivered in two batches of this change: infrastructure, glossary and Swedish first; after the Swedish review
  and the glossary corrections, Finnish, French and Spanish.

## Capabilities

### New Capabilities
- `ui-languages`: the languages of the plugin's user interface, the English fallback, the draft status and its
  notice, and the completeness of every language.

### Modified Capabilities
<!-- none: no existing spec covers translations -->

## Impact

- `districts/districts.py` (translator loading and unload, draft notice), `districts/utility_functions/translations.py`
  (language files of a locale, status from `languages.json`).
- `districts/i18n/`: four new `.ts`/`.qm` pairs, `languages.json`, `glossary.md`; `districts_de.ts`/`districts_en.ts`
  get the notice text.
- Tests: `test_messages.py` over all languages, new completeness and loading tests.
- Docs: README (languages table), CLAUDE.md (translation rule), `openspec/config.yaml` (translation task rule now
  names every language), memory note on `lrelease`.
- No DB schema change, no `upgrade.py` step. The plugin package grows by about 2.5 MB of `.ts`/`.qm`.
