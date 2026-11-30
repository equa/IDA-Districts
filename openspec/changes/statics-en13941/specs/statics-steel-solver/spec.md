## ADDED Requirements

### Requirement: Steel properties
For steels the calculation SHALL use E(T) = (21.4 − T/175)·10⁴ N/mm² and α(T) = (11.4 + T/129)·10⁻⁶ /K (EN 13941-1 eq. 2, 3). The design stress SHALL be σ_d = R_p0.2(T)/γ_m with γ_m = `gamma_m`: R_p0.2(T) from the P235GH table (R_e(20) up to 50 °C, linear between the tabulated temperatures) for a material named P235GH, otherwise R_m·(720 − T)/1400 (eq. 1) with R_m = `steel_rm_n7mm2`, never above the material's yield strength.

#### Scenario: P235GH at 130 °C
- **WHEN** a P235GH pipe is checked at 130 °C
- **THEN** R_p0.2 is about 191 N/mm² and σ_d about 174 N/mm²

#### Scenario: Steel without a table
- **WHEN** a pipe of material P235TR1 is checked at 130 °C
- **THEN** its R_p0.2 is 360·590/1400 ≈ 152 N/mm²

### Requirement: Component factors
Bends SHALL get the flexibility factor k_b of EN 13941-1 (C.1–C.3, reduced linearly below 90°) and the stress intensification factors i_a2, i_a5 and i_ap of Table C.1; directly welded T-pieces the factors of Table C.4 (run 1.2·k2 and k1, branch k, eq. C.17); small angular deviations k = 1 + 1.65·√(d_o/t)·tan Θ (C.20). Axial stresses SHALL be σ_a = i_a1·N/A + i_a2·M/W and tangential stresses σ_t = i_ap·p·d_i/(2t) + i_a5·M/W, combined by Tresca.

#### Scenario: Bend factors
- **WHEN** a DN 100 bend (114.3 × 3.6 mm) has R = 1.5·d_o
- **THEN** k_b = 1.24·d_m²/(4·t·R), i_a2 = 0.9·(d_m²/(4·t·R))^(2/3) and i_a5 = 2·i_a2

#### Scenario: Tee run and branch
- **WHEN** a DN 50 branch meets a DN 100 run at a tee
- **THEN** the run elements at the tee get k1 for bending and 1.2·k2 for axial force, the branch elements k

## MODIFIED Requirements

### Requirement: Soil
The axial friction per metre SHALL be F = μ·((1 + K0)/2·σ_v·π·D_c + G − γ·π·(D_c/2)²) (EN 13941-1 eq. 8) with K0 = 1 − sin φ′, σ_v by eq. (9)–(11) and G the weight of steel, water, foam and casing, mobilised over `axial_slip_m`. The lateral soil SHALL follow p/p_u = (v/v_u)/(0.15 + 0.85·v/v_u) (eq. 14) up to v_u and stay at p_u beyond, with p_u = γ·Z·K_q (eq. 16, K_q from Figure 10) and v_u from Table 12 (dense sand in the upper case if `sand_dense_upper`, loose sand in the lower case unless `sand_dense_lower`); PUR (E_PUR = `e_pur_mpa`), expansion cushion and soil SHALL act as springs in series (eq. 22). Upward movement SHALL be limited by Q = Gw + G + 2·S_F (eq. 40–42). Each load step SHALL be calculated with `friction_max` (stresses, forces) and with `friction_min` (displacements, legs, pads). Soil values SHALL come from the parameters, overridden by section.

#### Scenario: Friction by eq. (8)
- **WHEN** a straight DN 100 pipe with a 200 mm casing at 0.80 m cover runs 148 m between two expansion legs at 130 °C with μ 0.40 and rigid-plastic friction
- **THEN** its axial force at the centre is F·74 m with F from eq. (8), within ±2 %

#### Scenario: Lateral soil curve
- **WHEN** a pipe with Z = 1.0 m and D_c = 0.2 m in sand with φ′ 32.5° moves sideways by v_u
- **THEN** the soil reaction is p_u = γ·Z·K_q·D_c and at 0.259·v_u it is 0.7·p_u

#### Scenario: Lower friction gives larger movement
- **WHEN** an L bend is calculated with μ 0.40 and μ 0.20
- **THEN** the leg's movement with 0.20 is larger and is the one used for the pads

### Requirement: Load steps and solution
Each part SHALL be calculated in three runs: the lower friction with characteristic actions (displacements, legs, pads), the upper friction with factored actions (pressure × `gamma_pressure`, temperature difference from the stress-free temperature × `gamma_temperature`, EN 13941-1 Table 9) for the EN checks, and the upper friction with characteristic actions for the manufacturer check. Each run SHALL take the steps stress-free state, heat-up, cooling to the laying temperature and second heat-up, in temperature increments of at most `load_increment_k`, with sticking and sliding friction. Each connected part SHALL be solved on its own; a part that does not converge within `max_iterations` SHALL get a finding and no results, and the other parts SHALL still be calculated. The reactions of every part SHALL be in equilibrium with its loads.

#### Scenario: Factored run
- **WHEN** a restrained straight pipe laid at 10 °C runs at 120 °C and 16 bar
- **THEN** the run for the EN checks uses a temperature difference of 132 K and 20 bar, the other runs 110 K and 16 bar

#### Scenario: Stress range from reversal
- **WHEN** a straight pipe between two L bends is heated, cooled and heated again
- **THEN** the sliding zones reverse on cooling and the stress range is taken over the steps

#### Scenario: Equilibrium
- **WHEN** a part with one fixed point is calculated
- **THEN** the sum of the soil reactions and the fixed point force is zero within the tolerance

### Requirement: Expansion pads
The calculation SHALL place pads where the lateral soil reaction per metre in the factored run exceeds `pur_compression_max_n7mm2` times the sum of the steel outer diameters (EN 13941-1 7.3.1): in pieces of `pad_piece_m` along the leg and layers of `pad_layer_mm`, one layer more per round while the limit is exceeded, never removing a pad once placed. The lower-friction run SHALL raise a pad's thickness where its largest lateral movement would compress it beyond `pad_max_compression` by the isoplus pad curve. A pad thicker than `pad_max_thickness_mm` SHALL be a finding that names prestressed legs or a longer leg.

#### Scenario: Pads at an L bend
- **WHEN** an L bend's leg presses 0.35 MPa onto the PUR without pads
- **THEN** the leg gets pads in 40 mm layers and whole metres until the PUR compressive stress is at most 0.15 MPa

#### Scenario: Pad too thick
- **WHEN** a leg would need more than 120 mm to bring the PUR compressive stress below 0.15 MPa
- **THEN** a finding says to prestress the legs or lengthen the leg

### Requirement: Checks and limits
The EN checks SHALL use the factored run and γ_m = `gamma_m` (EN 13941-1 Table 17): A1 membrane σ_j,m ≤ σ_d from the force-controlled actions only (temperature differences are not included, 7.2.2.2); A2 ratcheting (eq. 79); C1 local buckling (uniform strain and strain range); C2 global buckling N ≤ N_cr (eq. 37, 38, γ_s = `gamma_s`); PUR compressive stress ≤ `pur_compression_max_n7mm2` (7.3.1) and PUR axial shear ≤ `tau_pur_max_n7mm2` (7.3.2); cushion stress ≤ `cushion_stress_max_kpa`; kink angle ≤ Table 7. The manufacturer check SHALL compare the axial stress of the characteristic upper-friction run with the series' allowed axial stress, only for pipes whose series gives one. Minimum cover, pad thickness, cold laying, leg movement and pressure SHALL be checked as before. Each check SHALL give a verdict only when its limit has a value and a source not marked "to be confirmed", and SHALL report its clause.

#### Scenario: A1 membrane from pressure
- **WHEN** a P235GH pipe at 130 °C has a factored hoop stress of 180 N/mm²
- **THEN** the A1 check fails against σ_d ≈ 174 N/mm² and names EN 13941-1 Table 17

#### Scenario: Thermal bend stress not in A1
- **WHEN** a bend carries a high pseudo-elastic thermal stress and a small pressure stress
- **THEN** A1 passes and the report says the thermal stresses of bends and tees are left to fatigue (B1)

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
After a calculation the plugin SHALL show a report with the edition of EN 13941-1, the parameters used and their sources, the counts of pipes, elements and parts, the project class per section (Figure 1), the skipped lines, the parts not converged, the findings by rule with their clause, the pads, and the note "fatigue not checked". Report texts SHALL be translated (de/en).

#### Scenario: Report after a run
- **WHEN** a calculation finishes with two findings
- **THEN** the report lists both with their limits and clauses, names EN 13941-1:2019+A1:2021 and says fatigue was not checked
