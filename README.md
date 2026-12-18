# Districts QGIS Plugin

A QGIS plugin for managing, analyzing, and working with district-based spatial data.  
This plugin provides tools to organize, visualize, and interact with administrative or custom district layers directly inside QGIS.

In addition, when configured with **IDA Districts**, the plugin enables advanced dynamic simulation capabilities for energy and district systems.

---

## 🚀 Features

- Manage districts datasets
- Integration with PostgreSQL/PostGIS (if configured)
- Projects Version handling (parent-child relationship)
- Resource handling of pipes, templates for energy plants and customers, etc.
- Pipe laying algorithmn: customers are connected to the nearest street (shortest way)
- OSM import: the import tab shows an OSM preview of the map extent; offline it shows "OSM preview not available offline" instead of tile errors
- Pipe sizing
- Measurement import (import tab): `.prn` files named after a customer, plant or line id; the first line is the header with the column names, the first column the time in hours since 1 January of the simulated year, each variable read from the column with its name; names and aliases are normalised to lowercase letters, digits and `_` (table `customer_m_<name>`, `energy_plant_m_<name>`, `line_m_<name>`); every file is checked first and the import runs in the background in one transaction, so a problem writes nothing
- Result visualization: Show temporal measurement data or simulation results on map, network reports, path reports, diagrams, etc.

---

## ⚡ Advanced Simulation (IDA Districts Integration)

When connected to **IDA Districts**, the plugin supports advanced dynamic simulation of district energy systems.

IDA Districts https://equa.cloud.xwiki.com/xwiki/bin/view/IDA_Districts/ is a simulation environment for engineers, utilities and research institutions for the planning and analysis of thermal networks and district energy systems. The software enables dynamic, physics-based simulation of buildings, energy sources, networks and their control strategies within one integrated system, creating reliable decision support for planning, dimensioning and operation.

### With IDA Districts integration, this plugin enables:

- Dynamic simulation of district energy systems
- "Open network model" opens a network with one sub-model directly; with several sub-models a dialog lets you check the ones to open
- Coupling of spatial district data with physical models
- Analysis of thermal networks and energy flows
- Economic evaluation of a simulated version in the network report: investment of pipes, trench and pumps, pump energy, heat and cold losses, maintenance, net present value and annuity, with cost data in the pipe catalog and named economic scenarios (prices per year, hourly electricity profile, price curves of the supply temperature, trench costs per surface, component costs per type as breakpoints (log-log interpolated, no extrapolation) or a + b × size^n; example values from public sources); components of the plant and customer templates (heat exchangers, heat pumps, boilers, chillers, tanks) costed per feature from a component list detected from the templates (size from a parameter, a formula, the simulated peak or a count; own costs for single components; stage rules in a network built in stages); the dialog "Economic scenarios" shows one scenario at a time (dropdown with +, −, save as / copy; the chosen one is the project's active scenario, where the cost optimization, the NPV of a version and the network report start), its settings as a form and its tables as tabs
- Cost optimization: pipe sizes with the least net present value over the amortization period (investment, trench, pumps, maintenance, pump energy, heat and cold losses, comfort penalties), one pipe size per line and iteration, each iteration checked by simulation; the needed outputs are switched on at the start, every iteration is shown on the map (diameters, changed lines, customers with a deficit)
- Net present value of a version (results tab): the NPV of the simulated results of the loaded version with the inputs of the cost optimization (scenario, comfort penalties, deadband, required loads, stages), computed as for an iteration of the cost optimization, without a simulation; the parts in the dialog, saved in `versions/<version>/version_npv.json`, and an HTML report with the inputs, the parts, the equations and the terms
- Network built in stages: the cost optimization sizes the pipes for several stage versions (child versions with more customers, plants and lines, each from its start year); a line is sized for all stages it exists in, the operating costs of a stage count in its years and an investment from the start of the stage it first appears in
- Pipe catalogue of the templates: isoplus rigid single and twin pipes (DRE/DRD) and flexible pipes (isoflex, isocu, isopex heating and sanitary including twins, isoclima), with product data per pipe series (system type, temperature limits, allowed axial stress, pressure ratings over operating time and temperature) and the minimum bend radius per pipe
- Pipe statics is a **Beta** feature (statics model, calculation, results and report): its windows, tooltips and report are marked "Beta", and its results need an independent check before they are used for a design.
- Statics model (first step of the pipe statics): built from the lines, junctions and pipe bundles of a version with bends found from the vertices (small-angle kinks, prefabricated and elastic bends, runs of small kinks merged into one elastic bend), dimensions and cover per pipe or twin pipe, and point and section overrides drawn on the map that survive a regeneration of the topology; shown as a layer group with a report
- Statics of rigid steel pipes ("Calculate statics", modeling tab): an FE solver (3D beams on non-linear soil springs, single and twin pipes, bends with flexibility and stress intensification) runs heat-up, cooling and reheat with an upper and a lower friction coefficient, at the higher of the design values and the simulated maxima; laying methods cold, conventional, thermal prestressing and one-time compensators; expansion pads placed by the solver; soil, steel, component factors (Annex C), load factors (Table 9) and limit states (Table 17: A1, A2, C1, C2, PUR, cushions, small angular deviations, project class) after EN 13941-1:2019+A1:2021, pads placed where the PUR compressive stress (7.3.1) needs them, the manufacturer's allowed axial stress (isoplus) as a separate check of its own series; results in version tables, run in the background with a report. Fatigue B1 (EN 13941-1 6.7, 7.2.3): the load cycles are counted by rainflow from the simulated temperatures of each pipe (annual run or the weighted representative weeks), converted to equivalent full cycles at 110 K and never fewer than Table 14 for the line type (transmission, distribution, house connection; the upper end without simulation results); the stress range of bends, tees, kinks and straight pipes from the repeating cycle of both friction cases with the pressure range in phase; S-N curve 1 of Figure 29, curve 2 next to one-time compensators; Miner's sum with γ_fat of the project class, which a section override can raise (risk assessment). Not checked: fixing bars of twin pipes and high cycle fatigue (B2). A progress window shows what is calculated (part, run, checks, flexible pipes, writing) with the elapsed time; it can cancel the calculation or leave it running in the background, and at the end it shows the summary and the button "Report".
- Assumptions of a statics calculation: the window of "Calculate statics" lists what the run assumes, each with its source (design temperature, design pressure, laying temperature, laying method, operation, line ends at buildings, T-piece type, number of overrides), and "Statics parameters…" opens the parameters from there. Project parameters: `laying_method` (cold, conventional or thermal prestressing for every section without an override), `fatigue_operation` (without simulation results "unknown or fluctuating" takes the upper end of Table 14, "continuous or low temperature" the lower end, EN 13941-1 6.7.2 Table 14 Note 1), `building_ends` (a line end at a customer or an energy plant is held, the default, or free) and `end_max_movement_mm` (limit for a free end; no verdict until a value with a confirmed source is set). A point override wins per end: `fixed_point` holds, `free_end` frees. The report gives the largest axial force on a held end and the movement of every free end. Service pipes and customer pipes count as house connections of Table 14. A template folder may hold `staticsParameters.json` (`{"<key>": {"value": …, "source": "…"}}`): a project created from the template starts with these statics parameters; heating_network ships 70 °C, cold laying, continuous operation and drawn-collar T-pieces. A project without the file keeps the defaults (120 °C, conventional, directly welded).
- Statics results ("Statics results", results tab, group "map"): a layer group "Statics results" with the elements coloured by utilisation (grey without a verdict), the fatigue utilisation (off by default), the expansion pads sized by thickness and the findings by severity, read directly from the result tables; the governing envelope over all load steps and friction cases, or one load step and friction case chosen in the results dialog; the dialog lists the worst element per pipe, the findings and the pads with their lengths per thickness, and a click zooms to the row on the map. "Report" (also in the progress window) writes an HTML report of the last calculation into `versions/<version>/reports/`: overview, project classes, rigid steel pipes, flexible and plastic pipes with the transitions, findings, expansion pads, fatigue (B1), lines not calculated and the parameters with their sources. The layers and the report show translated column names, load steps, friction cases, rules and severities. Loaded after each calculation and from the dialog, marked "(out of date)" when the model or the inputs changed since
- Version comparison ("Compare versions", results tab, group "map"): the loaded version against its parent versions back to a chosen one. Lines are compared by geometry, not by id, so a child whose topology or pipe laying was run again still compares: each piece of a line takes the colour of the version it first appears in (a ramp from the oldest to the newest), customers and plants added in a version are marked in its colour, removed lines, customers and plants are drawn dashed or crossed in the colour of the version that removed them. Against one version of the chain: changed pipes (Δd of a pipe sequence), customers with another template or load, plants with another template, and the difference of a result table both versions have (minimum, mean, maximum or sum over time per line or customer; only when both cover the same simulated period). The table lists per version the network length, the trench, customers and plants added and removed, the connected load added, the results basis, the heat delivered and the net present value computed with the active economic scenario and the loaded version's NPV inputs (each version as its own network). The layers are memory layers in the group "Version comparison", replaced on every run; nothing is written to the database. "Report" writes an HTML report into `versions/<version>/reports/`. The AI connection has the tool `compare_version_chain` with the same table.
- Flexible and plastic pipes in the statics (isopex, isoclima, isoflex, isocu, bare plastic): checked without FE, as practice treats these self-compensating systems: the highest temperature against the peak limit of the series (without simulation results the design temperature also against its continuous limit), the pressure against the pipe's p_max_bar, the lifetime of plastic pipes by Miner's rule (ISO 13760) from the simulated hours per temperature with the pressure ratings of the series (representative weeks weighted, extrapolation beyond the table marked), and the axial stress of flexible metal pipes limited by soil friction per straight run against the series' limit. Transitions to rigid pipes: the movement of the rigid end (reported without a verdict until transition_max_movement_mm is set) and the rigid piece of at least 2.5 m between a tee and the flexible pipe (isoplus). Results in a table of their own, the layer "Statics flexible pipes" and the results dialog; every finding now has a location on the map
- Sensitivity analysis of the cost optimization: interest, period, prices and escalation per cost group, cost factors of pipes, trench and pumps, penalty prices and limits varied by − / + values (one at a time, all combinations or a Latin-hypercube sample); per variant an estimate from the best iteration of the last run (re-evaluation and one cost-model step, no simulation) or a full optimization into its own child versions; parallel coordinates, tornado chart or rank correlations, the lines whose pipe changes and their robustness on the map, in the dialog and the report; an estimate can be validated: "Validate…" simulates the step of the chosen variants once each in kept child versions `<version>_v<k>` and compares the simulated NPV, comfort penalties and limits with the forecast (table and plot of forecast against simulation)
- Plant concepts in the sensitivity analysis: a concept gives plants of the version other plant templates (only templates offering every connection of the plant) and, optionally, other values of mapped parameters; listed in the sensitivity section, edited in a concept dialog, stored in `versions/<version>/plant_concepts.json`. The estimate simulates each concept's plants standalone with the base run as boundary (per representative period), swaps the plants' components, maintenance and bought energy in the NPV, keeps the network of the base run, flags a concept "needs validation" when its supply temperature or heat falls below the base run's (thresholds in the section), and values every concept under every variant: NPV per concept, the share of variants it wins and the variants where the best concept changes, in the dialog and the report. "Validate a concept…" simulates a (concept, variant) pair with the network in a child version `<version>_v<k>`
- Boundary sources of the connections (connections dialog, "Boundary sources…"): for invoked (standalone) features each connection's boundary is constant, a source file (IDA `.prn`, columns of mass flow or pressure and temperature picked by name) or the latest network simulation of the version; the invoked model reads a generated `.prn` through a SOURCE-FILE, the templates and the network build are unchanged
- Ground collector routes: collector types in the resources tab ("Ground collectors": geometry preset, loop pipe, soil, surface, loops, start state, costs; "Fit" fits the RC model, cached per type) are route types of the lines (`lines.type`, with `n_loops` and `t_mean_init` per line). The network build writes a collector line as `GroundCollector` + `GroundSurface` of the IDA Districts package DistrictsMo (contract version 2 required) for the loop pipe and an FDpipebundle for the other pipes of its bundle; the start state is the undisturbed ground or pre-calculated over years with the line's mean liquid temperature ("Mean temperature from results" takes it from a run). Pipe sizing and the cost optimization leave collector lines; the economics count trench and loop meters with the type's costs instead of pipe, trench and heat-loss items. Results per section (`line_s_coll_*`), the extracted heat in the heat balance, a "Ground collectors" page in the network report and key figures; types travel with the resource export and import
- Supply KPIs of the energy plants follow the network's sign convention of the heat balance: heat fed into the network is "Heating demand (EP)" (`Qsup_heat_ep`, positive), heat taken out is "Cooling demand (EP)" (`Qsup_cold_ep`, negative). The network build writes `versions/<version>/kpi_convention.json`; the network report marks plant KPIs of a version built before this convention and asks to build and simulate again
- Ground collector model: horizontal ground heat exchangers (ring trench collectors lying or standing, flat meanders, bare pipes) for a Modelica component of IDA Districts: a generic geometry per trench meter with presets, a 2D reference of the ground with freezing and a surface energy balance (air, sun, sky as IDA's climate model computes them), an RC network of six nodes fitted automatically to it in the frequency domain, the start state of the ground after years of operation, and validation cases on a real climate year (`districts/test/data/ground_collector_cases/`, regenerated with `python -m districts.test.make_ground_collector_cases`)
- Climate macro built by the plugin: the IDA climate macro of networks and customer and plant templates is generated from the version's climate file and site ("Set climate data per project variant") and the modelling settings at every network build and before a template is opened; it is no longer edited by hand (a hand-made macro is kept once as `climate-macro.idm.bak`). The climate file's columns are read from its header row by name (otherwise the IDA layout Time, TAir, RelHum, WindDir, WindVel, IDirNorm, IDiffHor); wind as direction and speed or as WindX/WindY; SkyCover and PRECIPITATION go to the climate processor, ALBEDO [%] becomes the signal `albedo`, and every other extra column a gain of its own. The macro also provides the global horizontal radiation `IGlob`, the ground temperature (Kusuda or constant) and the duct temperature of the modelling settings
- Climate file of the IDA Districts installation: when a version is loaded and its climate file points into the `climate` folder of an IDA Districts installed elsewhere (the IDA samples hold `C:\Program Files (x86)\IDA districts\climate\BROMMA.PRN`), the file of the same name in the `climate` folder of the IDA Districts path of the settings is used instead. A climate file that exists, or one the installation does not have, stays as it is; the change is written to the message log "Districts"
- Built models are written for IDA Districts 1.09001 (`:APP (DISTRICTS :VER 1.09001)` in every generated file)
- Representative periods: three weeks chosen from the climate file (the coldest or warmest week and two weeks for the best coverage of the year) are simulated in parallel and weighted to the year, as a faster alternative to an annual simulation in the cost optimization
- Electric power of the network pumps (found automatically in the plant and customer templates, editable per project in `networkPumps.json`) and room setpoints as simulation results; detected pump types: the IDA pumps `Pump`, `PumpMCtrl`, `PumpCirc`, `PumpECtrl`, `PumpUPE` and the Modelica pumps `pumpLimitFlow`, `pumpVarSpeed`; another component that looks like a pump gets a warning in the "Network pumps" dialog and can be added by hand
- Scenario-based planning and optimization
- Energy use of the plants and customers (boilers, heat pumps; found automatically, carrier electricity, fuel or purchased heat, editable per project in `energyUse.json`) as simulation results; with them the net present value contains the energy costs per carrier of the plants and, for the whole system, of the customers, and a pipe loss is priced with the most expensive plant running in that hour
- Support for engineering decision-making in district development

> Note: IDA Districts must be installed and properly configured for simulation features to be available.

---

## 🤖 AI connection (MCP)

An AI assistant such as Claude Desktop, Claude Code, the ChatGPT desktop app or Codex can work with the open Districts Modeler through the Model Context
Protocol (MCP). Its tools read: they show the state of the project and version, layers, features and a map image,
run model checks (topology, heights, pipe data, template detection, IDA run errors, substations ΔT and Δp, line
velocity and pressure loss, plants that never run, and the data a cost optimization needs: mapping expressions
evaluated for every customer and plant, pipe costs, economic scenario, supply/return pairs, required loads, climate
file, pump and energy-use lists), give the key figures of a version as in the network report
(heat, losses, pump energy, energy and costs per carrier, NPV) and compare two versions, report the workflow state
and read the IDA Districts wiki.

**Read only, and the AI's jobs.** The checkbox **Read only** at the top of the tab AI assistant decides, for everyone
working on the project, whether the AI may start jobs; it is on in every project until someone unchecks it (stored in
`public.ai_settings.read_only`). Unchecked, the AI can run the core chain on the loaded version: `run_pipe_laying`,
`run_topology`, `run_pipe_sizing`, `build_model`, `run_simulation`, `load_results`, and the solver's debug run
`solver_debug`. **QGIS asks before every job, whichever AI client asked for it**, naming the version and what the job
replaces, with **Run**, **Run on a copy** (a new child version `<version>_ai<k>`, loaded in its place; the copies stay
until you delete them) and **Cancel**. A job runs in its own dialog, as from its button, and saves its result
there; the AI follows it with `job_status`, and the tab shows it with **Stop job**. While it runs, another version
cannot be loaded. The pipe sizing dialog remembers its circuits per version (`versions/<version>/pipe_sizing.json`),
which the AI's sizing uses. MCP clients see which tools write through the tool annotation `readOnlyHint`.

**Free database queries.** The other tools return chosen figures. With the checkbox **Free database queries** beside
"Read only" (off in every project until someone ticks it, for everyone working on the project; stored in
`public.ai_settings.sql_query`), the AI also gets `sql_query`, one query of its own on the project database, and
`db_schema`, the tables and columns. A query runs with your database login in a read-only transaction that is rolled
back: it cannot change the project. One statement per call (no semicolon inside), at most 15 s, 100 rows by default
and 1000 at most, cells cut at 2000 characters. The switch is independent of "Read only". While it is off the tab does
not offer the two tools, and an MCP client that calls them is told where to switch them on.
- **What leaves the database:** any table of the project, also names or addresses it holds, can then be sent to the
  allowed AI provider. Check this against your contracts and data protection rules before you tick the box.
- **Superuser logins:** a query of a superuser (e.g. `postgres`) can still read files of the database server, read
  password hashes and end other sessions. The plugin warns and asks when such a login ticks the box, but does not
  prevent it; use a login without superuser rights where possible.
- **Log:** every query is written to the QGIS message log "Districts" (View → Panels → Log Messages) with the AI
  client, the statement and the row count or error, never the result.

**Numerical problems of a simulation.** `solver_log` reads the solver output `SCREEN.TXT` of a run (in
`%TEMP%\idamod*`, or in the version folder for the weeks of a period run): the solver's messages sorted by kind
(boundary values that do not match the variables, boundary files, connections, singular matrix, start values,
Newton, step size, license), the last step and module before the end, and the debug command. `solver_debug` starts
that command, `IDASolver i=ida_lisp l/<step>`, on a copy of the run's folder in `<version>\solver_debug\` in the
background (at most 30 minutes by default); it writes the Jacobian and the state of all variables from that step
into `ida_lispL.TRC`, which `solver_trace` searches for a component or variable. **QGIS asks before every debug run,
whichever AI client asked for it**; the trace can take several hundred MB, and the copies stay until you delete
`solver_debug`. The same command can be run by hand in the run's IDA folder:
`"C:\Program Files (x86)\IDA Districts\bin\x64\IDASolver" i=ida_lisp l/<step>`.

1. In QGIS, menu **Plugins → Districts Modeler → MCP configuration ...**: choose the AI client (Claude Code, Claude
   Desktop, ChatGPT / Codex); the dialog shows, with the paths of this computer, the command for Claude Code (`claude mcp add districts --scope user -- ...`, run once in a terminal; the
   dialog says whether the `claude` command is installed), the entry for the Chat tab of Claude Desktop (Settings →
   Developer → Edit Config, under `mcpServers`), each with a copy button, and "Write .mcp.json ..." for the Code tab of
   Claude Desktop and the VS Code extension (they have no `claude` command and read `.mcp.json` in the folder they
   open; the file holds paths of one computer and is not committed), or for ChatGPT / Codex the values for the desktop
   app's Settings → MCP servers (STDIO) and the `[mcp_servers.districts]` table for `~/.codex/config.toml` (ChatGPT in
   the browser cannot start a local server). The server is started with the Python of QGIS
   (`python.exe`), not with `python-qgis.bat`.
2. Switch on **Plugins → Districts Modeler → AI connection (MCP)** (off at every QGIS start). The connection listens on
   127.0.0.1 only, with a token renewed at every start (`districts_mcp.json` in the QGIS profile folder).
3. Ask the assistant, e.g. "check the loaded version" or "compare base1 with base1_sizing".

**AI assistant tab.** The same tools are available in the Districts Modeler itself: tab **AI assistant** (seventh tab,
detachable). It calls the Claude API through the `anthropic` Python package, which the tab installs on request
("Install AI support", `pip install --user` with the QGIS Python). The Anthropic API key goes into the Districts
Modeler settings (stored encrypted in the QGIS authentication database; without it `ANTHROPIC_API_KEY` is used); the
Claude API is billed per use, separately from a Claude subscription. The tab works only in projects where the AI
assistant is allowed (button "Permission ...", stored in the project database for everyone, per AI provider:
Anthropic for the tab and Claude, OpenAI for ChatGPT / Codex; with tools that can be switched off, e.g. the map image);
the MCP connection follows the same permission for the provider of the connected client. Model (Claude Opus 5.5 by default,
Sonnet 5.5, Haiku 5.5) and effort can be chosen; the tab shows the estimated cost per answer and session and asks before
continuing above a limit per session (2 USD). "Export" writes a conversation as HTML; otherwise it ends with QGIS.

The server (`districts/mcp/server.py`) runs with the Python of QGIS and needs no further installation; the wiki needs
internet access, the other tools do not.

---

## 📦 Installation

### From QGIS Plugin Manager (recommended)

1. Open QGIS
2. Go to **Plugins → Manage and Install Plugins**
3. Search for **Districts Modeler**
4. Click **Install**

> If the plugin is marked as experimental, enable:
> **Settings → Show also experimental plugins**

---

### Manual installation (development)

1. Download or clone this repository
2. Copy the folder into your QGIS plugins directory:

**Windows:**
C:\Users<User>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins


3. Restart QGIS
4. Enable the plugin in the plugin manager

---


## 🌐 Languages

The plugin follows the language of QGIS (Settings → Options → General → User interface translation). Texts that a
language lacks, and every language without a translation, are shown in English.

| Language | Status | Reviewed by | Date |
|---|---|---|---|
| English | source | | |
| Deutsch | reviewed | EQUA | |
| Svenska | draft | | |
| Українська | draft | | |

A draft is a translation that a native speaker has not reviewed yet; the plugin says so once when it starts in that
language. Please report wrong or unclear texts to districts.support@equa.se or on the wiki page
[Known bugs](https://equa.cloud.xwiki.com/xwiki/bin/view/IDA_Districts/Districts_Info_center/Districts_Known-bugs/).
The terms of all languages are in `districts/i18n/glossary.md`, the status in `districts/i18n/languages.json`.

---

## ⚙️ Requirements

- QGIS >= 3.28
- Python 3.x (bundled with QGIS)
- Optional: PostgreSQL/PostGIS (for database features)
- Optional: IDA Districts https://equa.cloud.xwiki.com/xwiki/bin/view/IDA_Districts/ for simulation features; ground collector routes need GroundCollector with contract version 2 (`lib/Components/Districts/Mo` since the package folders were restructured, earlier `lib/Components/GroundMo`)

---

## 📚 Data sources

The example component costs of a new economic scenario (dialog "Economic scenarios" → "Components") contain data
from the technology data of the Danish Energy Agency (Energistyrelsen), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/):

- Technology Data for Individual Heating Plants, data sheets April 2026 (https://ens.dk/media/8518/download)
- Technology Data for Generation of Electricity and District Heating, data sheets August 2026 (https://ens.dk/media/8615/download)
- Technology Data for Energy Storage, data sheet (https://ens.dk/media/6589/download)
- Technology Data for Transport of Energy, data sheets (https://ens.dk/media/7681/download)

Changes: the investment per unit converted to a specific investment per kW or m³, the 2025 values taken.

The district heating substations, the buffer tanks and the tank (container) storage come from: Deutsche Energie-Agentur (dena, 2026):
KWW-Technikkatalog Wärmeplanung. Version 1.1. Berlin
(https://www.kww-halle.de/angebote/infothek/detail/kww-technikkatalog-waermeplanung-begleitdokument). Rights holder:
Bundesministerium für Wirtschaft und Energie; licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Changes: the total investment per substation or tank converted to a specific investment per kW or m³.

Neither the Danish Energy Agency nor the dena or the ministry endorses this plugin. The values are examples for
planning, not quotations.

## 📦 Releases

- `0.1.10.2` → Experimental preview release
- `1.0.0.0` → Stable release

Each release is tagged and uploaded to the QGIS Plugin Repository separately.
