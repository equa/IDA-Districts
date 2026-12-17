## Context

`districts.py` takes the first two letters of QGIS's `locale/userLocale` and installs `i18n/districts_<xx>.qm` if it
exists; the translator is never removed, so each plugin reload adds one. Texts come from three sources:

| source | English text in | entries | words (EN) |
|---|---|---|---|
| `tr_msg("English text")`, context `Messages` | the source itself | ~1,930 | ~13,000 |
| `tr("key")`, context `@default` (`translations.py`) | `districts_en.ts` | ~800 | ~8,300 |
| `.ui` dialogs, 24 contexts | `districts_en.ts` (source mostly English) | ~600 | ~3,500 |

`districts_de.ts` holds all three; `districts_en.ts` only the last two (plus some `Messages`). Most entries carry
`type="unfinished"` with a text; `lrelease` compiles them (it drops them only with `-nounfinished`). No `lupdate`
step exists: the `.ts` files are edited directly and compiled with `lrelease` from the pip package
`qt6-applications`. Reports (`iteration_report.py`, `reports.py`) and layer names already go through
`tr_msg`/`tr` and follow the language without further work; the AI assistant answers in the language of the
question.

QGIS 3.44 (Qt5) and 4.2 (Qt6): `QTranslator`/`QCoreApplication.installTranslator` and the `.qm` format are the same
in both; no `compat.py` change. No DB schema change, no `upgrade.py` step.

## Goals / Non-Goals

**Goals:**
- Swedish, Finnish, French and Spanish with every entry of the German translation.
- English instead of keys for missing texts and untranslated locales.
- Draft status visible to users and to the tests; one place to correct terms.
- Every later user text added in all languages in the same commit.

**Non-Goals:**
- The wiki, the README, the Sphinx help, IDA Districts itself, the `.qml` layer styles.
- A language chooser in the plugin (QGIS's own setting decides).
- Translating source keys into English source texts (`@default` stays key-based).
- Regional variants (`fr_CH`, `es_MX`, `sv_FI`): one file per language, picked by the first two letters.

## Decisions

**D1 – Files.** `i18n/districts_{sv,fi,fr,es}.ts` with the contexts and messages of `districts_de.ts` (obsolete and
vanished entries left out), `language` attribute `sv_SE`, `fi_FI`, `fr_FR`, `es_ES`. The text to translate is the
English: for `Messages` the source, for the other contexts the translation in `districts_en.ts` (the source where
`districts_en.ts` has none). The German is read alongside to resolve ambiguous English. Compiled `.qm` files are
committed, as today.
*Alternative:* replace the keys with English sources first – a refactor of ~800 call sites, not needed for the
languages.

**D2 – Fallback and loading.** `translations.languageFiles(plugin_dir, locale)` returns the `.qm` files to install
in order: `districts_en.qm`, then `districts_<xx>.qm` if `xx` is not `en` and the file exists. A missing or empty
`locale/userLocale` counts as `en`. Qt asks the translator installed last first and falls back to the earlier one,
so a text missing in Swedish shows the English. `unload` removes the installed translators, which also ends the
stacking on reload.
*Alternative:* English fallback inside `tr_msg` – would not cover the `.ui` texts.

**D3 – Status and notice.** `i18n/languages.json`:
`{"en": {"status": "source"}, "de": {"status": "reviewed"}, "sv": {"status": "draft", "reviewer": null, "date": null}, ...}`.
At `initGui`, if the active language is `draft` and the QSettings key `districts/draft_notice_<xx>` is not set, the
plugin pushes an info into the QGIS message bar (no timeout, does not block the start) in that language: "The
<language> translation of the Districts Modeler is a draft. Please report wrong or unclear texts to
districts.support@equa.se or on the wiki page Known bugs." (link of `metadata.txt` `tracker`), and sets the key. A
review sets `status` to `reviewed` with reviewer and date; the notice is not shown again for that language.
*Alternative:* a modal dialog – blocks the QGIS start for a hint.

**D4 – Glossary and style.** `i18n/glossary.md`: one table, a row per term, columns EN, DE, SV, FI, FR, ES and a
note; a section per language for the form of address and conventions. Sources, in this order: the national
versions of EN 13941 (SS-EN, SFS-EN, NF EN, UNE-EN) for statics terms; QGIS's own translations for GIS terms
(layer, feature, attribute table), so the plugin reads like QGIS; established district heating terminology
(fjärrvärme, kaukolämpö, réseau de chaleur, red de calor) for the rest. Address and tone follow the Microsoft
localization style guide of each language (Swedish *du*, Finnish imperative without *sinä* where possible, French
*vous*, Spanish *tú*), buttons in the infinitive or imperative as there. Product and model names (Districts
Modeler, IDA Districts, Modelica, NMF), units and abbreviations without a common local form (NPV stays NPV unless
the glossary names one, e.g. VAN in Spanish) are fixed per language in the glossary.

**D5 – Tests.** `test_messages.py` reads the languages from `languages.json` (all except `en`) and checks for each:
every `tr_msg` literal has a translation; every non-obsolete entry of `districts_en.ts` (context, source) exists
and is translated; placeholders `{…}` of source and translation match; the HTML tags of a translation equal those
of its English text (info texts). The `.qm` test checks one sample text per language. New tests for D2
(`languageFiles` for `sv`, `it`, `en`, empty locale) and D3 (notice shown once for a draft language, not for a
reviewed one; `languages.json` and the `.ts`/`.qm` files list the same languages). The failure lists the missing
entries per language, so a change knows what to add.

**D6 – Batches.** Batch 1: D2, D3, D5 (with `languages.json` holding `de` and `sv`), the glossary and Swedish; a
visual check of the main tabs in Swedish; then the review by EQUA Sweden, its corrections in the glossary and the
texts. Batch 2: Finnish, French and Spanish, each added to `languages.json` (and so to the tests) when its file is
complete; a visual check per language. The change is archived when all four exist; their status stays `draft`
until each review.

**D7 – Writing the files.** The translation is generated per context in chunks (about 100 entries) from the
English and the German, with the glossary in the prompt, by scripts in the session scratchpad that write the
`.ts` with `xml.etree` (no hand edits of the XML); `lrelease` compiles each file. Entries keep `type="unfinished"`
like the German, so the files can be compared with `districts_de.ts`.

**D8 – Ukrainian.** Added on its own between the batches, as in D1 and D7 (`districts_uk.ts`, `uk_UA`, the entries
of `districts_sv.ts`): the glossary gets a column UK and a style row (*ви*, infinitive buttons, orthography of
2019, apostrophe U+2019). Ukrainian has three plural forms and the texts have no plural handling (`{}` filled by
`format`), so a text with a number is phrased to fit any number ("Видалено труб: {}"). Units stay Latin as in the
source, since the reports and the IDA files use them. It does not wait for the Swedish review: its terms are
independent of the Swedish ones; a later change of an English term reaches it through the glossary like the
other languages.
*Alternative:* Qt plural forms (`%n`) – would need every message with a count rewritten in the sources.

## Risks / Trade-offs

- [Wrong or unusual technical terms] → glossary from the standards and QGIS (D4), the Swedish review before three
  more languages (D6), the notice tells users where to report (D3).
- [Longer French and Spanish texts cut off in fixed-size widgets] → visual check of the main tabs per language
  (D6); a cut text is shortened in the translation, not by changing the layout.
- [Every new user text needs five translations] → accepted (T2 of the exploration); the test names what is
  missing; translations by Claude in the same commit.
- [Broken HTML or placeholders in long info texts] → tag and placeholder checks (D5).
- [Merge conflicts in the large `.ts` files, other sessions editing `districts_de.ts` in the same working tree] →
  the new files are touched only by this change until it is committed; `git status` and `git log origin/dev..HEAD`
  checked before each commit.
- [Review by EQUA Sweden delayed] → batch 2 waits; batch 1 is useful on its own (fallback, Swedish draft).
