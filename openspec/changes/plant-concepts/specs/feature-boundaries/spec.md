## ADDED Requirements

### Requirement: Boundary source of a connection
Each connection SHALL have a boundary source: "constant" (the connection's mass flow or pressure and temperature, as before), "source file" (an IDA `.prn` file with a column of mass flow or pressure, following the connection's pressure control, and a column of temperature, both chosen by name) or "latest simulation run". The connections dialog SHALL open a dialog "Boundary sources" that lists every connection with the source as a dropdown and, for a source file, a file choice and the two column dropdowns filled from the file's header, with the units kg/s, Pa and °C named; it SHALL save only the boundary source, so the connections table and its template update stay unchanged. A file inside the project folder SHALL be stored relative to it.

#### Scenario: Old project
- **WHEN** a project created before this change is loaded
- **THEN** every connection has the source "constant" and an invoked feature has the same boundary values as before

#### Scenario: Columns from the header
- **WHEN** the user chooses a `.prn` file with the columns `time`, `m_ret` and `T_ret` for a mass-flow-controlled connection
- **THEN** the dropdowns offer `m_ret` and `T_ret` and the source is saved with the file and both column names

### Requirement: Time series in the invoked model
At invoke, a connection with the source "source file" or "latest simulation run" SHALL feed its boundary from a `SOURCE-FILE` component of the invoked model in place of the constant mass flow or pressure and the constant temperature; the templates in the project SHALL stay unchanged. For "latest simulation run" the invoke SHALL write a `.prn` per feature and connection from the version's result tables of that connection. The network build SHALL ignore the boundary source.

#### Scenario: Standalone plant reproduces its network run
- **WHEN** a plant of a simulated version is invoked with "latest simulation run" on its connections and simulated
- **THEN** its supply temperature and heat follow those of the network run within the solver's tolerance

#### Scenario: Two plants with one template
- **WHEN** two plants use the same template and the source "latest simulation run"
- **THEN** each invoked plant reads its own series from the run

### Requirement: Coverage of a source
The invoke SHALL refuse a source file or a run whose series does not cover the simulation period of the invoked model, naming the period, the connection and the file. With representative periods the series of a period SHALL repeat the period's first day for the start-up days.

#### Scenario: File shorter than the period
- **WHEN** the source file covers January and the invoked model simulates the year
- **THEN** the invoke refuses and names the file, the connection and the missing period

#### Scenario: Version without results
- **WHEN** a connection has the source "latest simulation run" and the version has no network results
- **THEN** the invoke refuses and asks for a network simulation first
