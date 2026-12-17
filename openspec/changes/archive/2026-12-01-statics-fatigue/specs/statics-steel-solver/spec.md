## MODIFIED Requirements

### Requirement: Checks and limits
The EN checks SHALL use the factored run and γ_m = `gamma_m` (EN 13941-1 Table 17): A1 membrane σ_j,m ≤ σ_d from the force-controlled actions only (temperature differences are not included, 7.2.2.2); A2 ratcheting (eq. 79); C1 local buckling (uniform strain and strain range); C2 global buckling N ≤ N_cr (eq. 37, 38, γ_s = `gamma_s`); PUR compressive stress ≤ `pur_compression_max_n7mm2` (7.3.1) and PUR axial shear ≤ `tau_pur_max_n7mm2` (7.3.2); cushion stress ≤ `cushion_stress_max_kpa`; kink angle ≤ Table 7. The thermal stresses of bends, T-pieces and small angular deviations SHALL be checked by fatigue B1 on the characteristic runs (capability `statics-fatigue`). The manufacturer check SHALL compare the axial stress of the characteristic upper-friction run with the series' allowed axial stress, only for pipes whose series gives one. Minimum cover, pad thickness, cold laying, leg movement and pressure SHALL be checked as before. Each check SHALL give a verdict only when its limit has a value and a source not marked "to be confirmed", and SHALL report its clause.

#### Scenario: A1 membrane from pressure
- **WHEN** a P235GH pipe at 130 °C has a factored hoop stress of 180 N/mm²
- **THEN** the A1 check fails against σ_d ≈ 174 N/mm² and names EN 13941-1 Table 17

#### Scenario: Thermal bend stress in B1, not in A1
- **WHEN** a bend carries a high pseudo-elastic thermal stress and a small pressure stress
- **THEN** A1 passes and the bend's thermal stress range is checked by B1

#### Scenario: Local buckling
- **WHEN** a DN 100 pipe (r_m/t ≈ 15) has an axial strain range of 0.18 %
- **THEN** the C1 check fails against 0.16 %

#### Scenario: Upheaval buckling
- **WHEN** a fully restrained DN 200 pipe at 0.4 m cover carries an effective compressive force above N_cr of eq. (37)
- **THEN** the C2 check fails

#### Scenario: Manufacturer check only for its product
- **WHEN** a network has an isoplus DRE line and a line whose series gives no allowed axial stress
- **THEN** only the DRE line gets the manufacturer check, both lines get the EN checks

#### Scenario: Kink angle
- **WHEN** a kink of 3° lies in a pipe with Δσ = E·α·ΔT of 230 N/mm²
- **THEN** the check fails against 1° (Table 7)

### Requirement: Statics report
After a calculation the plugin SHALL show a report with the edition of EN 13941-1, the parameters used and their sources, the counts of pipes, elements and parts, the project class per section (Figure 1, and the applied class where an override raises it), the skipped lines, the parts not converged, the findings by rule with their clause, the pads, and the fatigue section of capability `statics-fatigue`. Report texts SHALL be translated (de/en).

#### Scenario: Report after a run
- **WHEN** a calculation finishes with two findings
- **THEN** the report lists both with their limits and clauses, names EN 13941-1:2019+A1:2021 and has the section "Fatigue (B1)" instead of the note "fatigue not checked"
