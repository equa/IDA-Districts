## 1. Loading and fallback (batch 1)

- [x] 1.1 `translations.languageFiles(plugin_dir, locale)`: `districts_en.qm`, then `districts_<xx>.qm` if `xx` is not `en` and the file exists; missing or empty locale counts as `en`
- [x] 1.2 `districts.py`: install the translators of `languageFiles` in order, keep them, remove them in `unload`
- [x] 1.3 `i18n/languages.json` with `en` (source), `de` (reviewed), `sv` (draft); `translations.languageStatus(code)` reads it

## 2. Draft notice (batch 1)

- [x] 2.1 `initGui`: for a `draft` language without the QSettings key `districts/draft_notice_<xx>`, push the notice into the message bar (no timeout) with `districts.support@equa.se` and the "Known bugs" link of `metadata.txt`, then set the key
- [x] 2.2 Notice text as `tr_msg` with German translation in `districts_de.ts`

## 3. Tests (batch 1)

- [x] 3.1 `test_messages.py`: languages from `languages.json` (all but `en`); every `tr_msg` literal translated per language; failure lists missing entries per language
- [x] 3.2 `test_messages.py`: every non-obsolete entry of `districts_en.ts` (context, source) present and translated in each language
- [x] 3.3 `test_messages.py`: placeholders and HTML tags of each translation equal those of its source/English text; one sample text per language through its `.qm`
- [x] 3.4 New `test_ui_languages.py`: `languageFiles` for `sv`, `fr_CH`, `it`, `en`, empty locale; `languages.json` and the `.ts`/`.qm` files list the same languages
- [x] 3.5 `test_ui_languages.py`: notice pushed once for a draft language (QSettings key set), none for `reviewed`; translators removed after `unload` and a reload installs only the new ones

## 4. Glossary and Swedish (batch 1)

- [x] 4.1 `i18n/glossary.md`: term table EN/DE/SV/FI/FR/ES from EN 13941 national versions, QGIS translations and district heating terminology; per language form of address and terms kept English (D4)
- [x] 4.2 `districts_sv.ts` (`sv_SE`): contexts and messages of `districts_de.ts`, translated from the English per context in chunks of about 100 by a scratchpad script writing with `xml.etree` (D7)
- [x] 4.3 Compile `districts_sv.qm` with `lrelease`; the tests of section 3 pass for Swedish
- [x] 4.4 Visual check of the main tabs and the long info texts in Swedish (QGIS locale `sv`); cut texts shortened in the translation

## 5. Documentation and validation of batch 1

- [x] 5.1 README: section "Languages" with the table of `languages.json` (status, reviewer, date) and how to report errors
- [x] 5.2 CLAUDE.md and `openspec/config.yaml` translation rule: a user text is translated in every language of `languages.json`; memory note on `lrelease` updated to compile every `.ts`
- [ ] 5.3 Local: from districts/, the QGIS Python runs `-m pytest -m "not ida"` and it passes, including test_static_mypy.py, test_messages.py and test_ui_languages.py
- [ ] 5.4 CI: commit, push to dev, watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass
- [ ] 5.5 Swedish review by EQUA Sweden: corrections applied to the glossary and to every affected Swedish entry; `sv` set to `reviewed` with reviewer and date

## 6. Finnish, French, Spanish (batch 2, after 5.5)

- [ ] 6.1 `districts_fi.ts` (`fi_FI`) written as in 4.2 with the corrected glossary, compiled, added to `languages.json` as `draft`
- [ ] 6.2 `districts_fr.ts` (`fr_FR`) written as in 4.2, compiled, added to `languages.json` as `draft`
- [ ] 6.3 `districts_es.ts` (`es_ES`) written as in 4.2, compiled, added to `languages.json` as `draft`
- [ ] 6.4 Every `tr_msg` text added on `dev` since batch 1 translated in fi, fr, es (the tests of section 3 name them)
- [ ] 6.5 Visual check of the main tabs and long info texts in Finnish, French and Spanish; cut texts shortened in the translation
- [ ] 6.6 README languages table updated

## 7. Validation of batch 2

- [ ] 7.1 Local: from districts/, the QGIS Python runs `-m pytest -m "not ida"` and it passes, including test_static_mypy.py, test_messages.py and test_ui_languages.py
- [ ] 7.2 CI: commit, push to dev, watch the plugin-tests run (`gh run watch`) until both QGIS jobs pass

## 8. Ukrainian (on its own, before batch 2)

- [x] 8.1 `i18n/glossary.md`: column UK in both term tables, style row and review points for Ukrainian (D8)
- [x] 8.2 `districts_uk.ts` (`uk_UA`) written as in 4.2 from the entries of `districts_sv.ts`, compiled, added to `languages.json` as `draft`
- [x] 8.3 `test_messages.py`: sample texts for `uk`; the tests of section 3 pass for Ukrainian
- [x] 8.4 README languages table, `openspec/config.yaml` translation rule names `uk`
- [ ] 8.5 Visual check of the main tabs and the long info texts in Ukrainian (QGIS locale `uk`); cut texts shortened in the translation
- [ ] 8.6 CI: commit, push to dev, watch the plugin-tests run until both QGIS jobs pass
- [ ] 8.7 Ukrainian review by a native speaker: corrections applied to the glossary and to every affected entry; `uk` set to `reviewed` with reviewer and date
