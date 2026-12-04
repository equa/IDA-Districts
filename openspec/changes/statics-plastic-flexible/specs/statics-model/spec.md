## MODIFIED Requirements

### Requirement: Statics parameters
The project DB SHALL have a table `public.statics_parameters` (key, value, unit, description, source), created by `upgrade.upgradeProjectDB` with the defaults `bend_ignore_deg` 1, `kink_max_deg` 5, `bend_radius_factor` 1.5, `elastic_radius_factor` 1000, `merge_distance_m` 5 and `snap_tolerance_m` 0.5, and the solver keys (design values, soil, friction, partial factors, limits, pads, solver settings, the fatigue service life `fatigue_service_life_a` 30, and for flexible pipes `transition_max_movement_mm` without a value and with the source "to be confirmed", `transition_min_rigid_m` 2.5 and `flex_free_end_angle_deg` 30) with their defaults and sources; sources taken from EN 13941-1 SHALL name the edition and the clause, sources from the isoplus catalogue the chapter, section and page. A missing key SHALL be added with its default and source; an existing value SHALL NOT be overwritten. Keys that the solver no longer uses (`stress_range_allow_n7mm2`, `hoop_stress_allow_n7mm2`, `buckling_safety`, `lateral_slip_m`, `sigma_ax_allow_n7mm2`) SHALL be deleted. A key whose source is "to be confirmed" SHALL keep that text until the user changes it. The user SHALL edit the values in a table dialog.

#### Scenario: Defaults created
- **WHEN** a project without `statics_parameters` is loaded
- **THEN** the table holds the six model keys and the solver keys with their default values and sources

#### Scenario: User value kept
- **WHEN** the user has set `kink_max_deg` to 4 and the project is loaded again
- **THEN** `kink_max_deg` is still 4

#### Scenario: Project from before the solver
- **WHEN** a project with the six model keys and no `source` column is loaded
- **THEN** the table has the column `source` and the solver keys, and the six model keys keep their values

#### Scenario: Obsolete keys removed
- **WHEN** a project with `stress_range_allow_n7mm2` and `lateral_slip_m` is loaded
- **THEN** both keys are gone and `gamma_m`, `gamma_pressure` and `sand_dense_upper` exist with their defaults

#### Scenario: Fatigue service life added
- **WHEN** a project from before the fatigue check is loaded
- **THEN** `fatigue_service_life_a` exists with 30 and the source "EN 13941-1:2019+A1:2021 4.2, Table 14", and the results of earlier runs are out of date

#### Scenario: Flexible parameters added
- **WHEN** a project from before the flexible checks is loaded
- **THEN** `transition_min_rigid_m` exists with 2.5 and an isoplus source, `flex_free_end_angle_deg` with 30 and the source "plugin assumption", `transition_max_movement_mm` without a value and with the source "to be confirmed", and the results of earlier runs are out of date
