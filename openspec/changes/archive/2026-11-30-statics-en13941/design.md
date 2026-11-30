## Context

The archived change `statics-steel-solver` (D1–D14) calculates rigid steel pipes with plugin defaults where the
standard was not at hand. The standard is now available: SN EN 13941-1+A1:2022 (= EN 13941-1:2019+A1:2021),
cited as "EN 13941-1" with clause, table, formula and printed page. The PDF is licensed and not committed.

A review (2026-11-27) confirmed the choices with three refinements adopted here: R_p0.2(T) from the material
standard instead of eq. (1) for P235GH (EN 13941-1 5.2.3.1), material strength and design stress named apart, and
the edition recorded. Its doubt about the start-up/shut-down factor is answered by Table 9 (p. 40: 1.2 in LC3 and
LC4).

QGIS versions 3.44 and 4.2; no Qt or enum change. Project DB: parameter rows only (upgrade by
`upgrade.upgradeProjectDB`).

## Goals / Non-Goals

**Goals:**
- Soil, steel, components, load factors and limit states as EN 13941-1 prescribes them, each limit with its
  clause.
- Verdicts for bends, tees, kinks, hoop stress and buckling, which so far gave a utilisation only.
- The manufacturer check kept apart and limited to the product it belongs to.

**Non-Goals:**
- Fatigue B1 (S-N curve, Palmgren-Miner, Table 14): change `statics-fatigue`.
- Ovalisation D and implosion (need the top load from soil and traffic, not modelled); reducers (need the cone
  angle); stiff street cover (factor 3.8 of 6.5.4.2, no input for it yet).
- Partial factors for soil uncertainty (Annex B, only with a geotechnical study).

## Decisions

### E1 Steel properties (5.2.3)
- E(T) = (21.4 − T/175)·10⁴ N/mm² and α(T) = (11.4 + T/129)·10⁻⁶ /K (eq. 2, 3) for steels (Young's modulus above
  150 000 N/mm² in `materials`) up to 140 °C; α at the state temperature is the mean coefficient from the
  stress-free temperature.
- Strength: R_p0.2(T) of P235GH from EN 10216-2/10217-2: 235 / 198 / 187 / 170 / 150 N/mm² at 20 / 100 / 150 / 200 /
  250 °C, R_e(20) up to 50 °C (5.2.3.1), linear between. These values come from the review, not from the licensed
  text at hand: their source reads "EN 10216-2 P235GH (t ≤ 16 mm), to be checked against the material standard".
- Other steels: eq. (1) R_eT = R_m·(720 − T)/1400 with parameter `steel_rm_n7mm2` (360, P235GH minimum), never above
  `materials.yield_strength_n7mm2`.
- Design stress σ_d = R_p0.2(T)/γ_m, γ_m = 1.1 (Table 17); the names R_m, R_p0.2(T) and σ_d are kept apart in code
  and report.
- The templates' steel material of the isoplus rigid pipes is named P235GH (isoplus PHB 12/4: P235GH, 1.0345)
  instead of P235TR1, so the table applies; its values stay.

### E2 Axial friction (6.5.3)
- F = μ·((1 + K0)/2·σ_v·π·D_c + G − γ_s·π·(D_c/2)²) (eq. 8), K0 = 1 − sin φ′, σ_v by eq. (9)–(11) with the
  groundwater depth.
- μ 0.4 (Table 11, normal movement) for the upper case, 0.2 (slow, design of expansion facilities) for the lower.
- Slip u_u = 1 mm (6.5.3.1: 1 to 3 mm for sand), parameter between 1 and 3 mm.
- Twin pipes: the same with Z to the casing centre (Annex E.3.2); task 8.5 of `statics-steel-solver` is closed:
  the level of the isoplus twin table is manufacturer-specific.
- Eq. (8) gives 2 % (DN 20) to 25 % (DN 1000) less friction than the FW 401-based isoplus tables; the Lmax
  comparison with PHB 12/4 becomes a documented deviation, the solver is tested against the EN hand formula.

### E3 Lateral soil (6.5.4, 6.5.5)
- Soil curve p/p_u = (v/v_u)/(0.15 + 0.85·v/v_u) (eq. 14), constant beyond v_u; p_u = γ·Z·K_q (eq. 16) per metre
  times D_cu; K_q from Figure 10, read from the chart at φ′ 15–45° and Z/D 0–20 (`statics_catalog.KQ`, ±10 %),
  interpolated linearly in φ′ and Z/D.
- v_u by Table 12 (% of Z; D_c 75 / 120 / ≥ 300 mm, linear between, constant outside): dense sand for the upper case,
  loose sand for the lower case, parameters `sand_dense_upper` / `sand_dense_lower` (1 = dense, 0 = loose).
- Springs in series (eq. 22): PUR k1 = E_PUR/t_PUR·d_o with E_PUR 6.5 MPa (long term 140 °C, 5.3) and t_PUR the foam
  thickness; cushion by its curve over D_c (isoplus PHB 7/9, inside the EN band of Figure 3); soil over
  D_cu = D_c + 2·t_cu.
- Vertical: upward capacity Q = Gw + G + 2·S_F (eq. 40–42) per metre; downwards the lateral curve (no separate value
  in the clauses read).

### E3a Pads by the PUR compressive stress (decided 2026-11-30, replaces the v_u trigger of D8)
With the EN soil the PUR limit of 7.3.1 is exceeded at about 1 mm lateral movement, long before v_u (16–26 mm)
(DN 100 L bend, factored: 0.35 MPa without pads, 0.12 MPa with 120 mm). Pads are therefore placed on the factored
run where the lateral reaction per metre exceeds `pur_compression_max_n7mm2` × Σd_o: the stretch in whole pieces, one
layer more per round while exceeded, never removed (no oscillation), growth stopping one layer above
`pad_max_thickness_mm` (then "pad too thick"). The lower-friction run then raises a pad where its largest movement
would compress it beyond `pad_max_compression` (isoplus curve), and both runs are repeated once.

### E4 Components (Annex C)
- Bends: k_b = c·d_m²/(4·t·R) ≥ 1 with c 1.24 at R ≤ 1.5·d_o, 1.65 at R ≥ 2.5·d_o, linear between (C.1–C.3), reduced
  linearly for angles below 90°; i_a1 = 1, i_a2 = 0.9·(d_m²/(4·t·R))^(2/3), i_a5 = 1.8·(…)^(2/3) for resulting
  stresses, i_ap = (R − 0.25·d_i)/(R − 0.5·d_m) (Table C.1). Pressure stiffening (C.4, C.9) is not used (safe side).
- T-pieces, directly welded (5.2.4.3.1 allows set-on branches only), point B (Table C.4): run i_a1 = 1.2·k2,
  i_a2 = k1; branch k; k1, k2, k by (C.17). The run is the pair of members with the largest steel diameter at the
  node, the branch the other.
- Small angular deviations (kinks): i_a1 = i_a2 = k = 1 + 1.65·√(d_o/t)·tan Θ, Θ half the deviation (C.20), never
  below 1.
- Stresses per element and fibre (eq. 58, 59): σ_a = i_a1·N/A + i_a2·M/W, σ_t = i_ap·p·d_i/(2t) + i_a5·M/W;
  equivalent stress by Tresca. Membrane stresses (A1 membrane) use i_a5 = 0.

### E5 Three runs per part (Table 9)
1. Lower friction, characteristic actions: displacements, legs, pads (the pad loop as before).
2. Upper friction, factored actions: pressure × 1.25 (operating pressure, LC2–4), temperature difference from the
   stress-free temperature × 1.2 (start-up/shut-down cycles, LC3); the EN checks.
3. Upper friction, characteristic actions: the manufacturer check (isoplus 190 N/mm², FW 401, unfactored).
Factors as parameters `gamma_pressure` 1.25 and `gamma_temperature` 1.2; result rows carry the run.

### E6 Limit states (Table 17, γ_m = 1.1)
- A1 membrane: σ_j,m ≤ σ_d, σ_j,m from the factored pressure (hoop p_d·d_o/(2·t), eq. 78, with the axial share).
- A1 resulting: force-controlled actions only. 7.2.2.2 (p. 81): "Deformation controlled actions, such as temperature
  differences are normally not included." The model has no bending from force-controlled actions (no top load, no
  free spans), so σ_j,res equals σ_j,m and A1 membrane covers it. The pseudo-elastic thermal stresses of bends and
  T-pieces are checked by fatigue B1 (`statics-fatigue`); the report says they are not checked yet. (First applied
  with the thermal stresses included: every bend of the template failed with up to 6964 N/mm², which contradicts
  the text and practice.)
- A2 ratcheting (eq. 79, γ = 0.7): the mechanical axial strain of straight elements ≤ R_p0.2(T)/E·(√(1 − ¾·(σ_p/R)²) +
  √(0.49 − ¾·(σ_p/R)²)).
- C1 local buckling: uniform strain ≤ ½·(0.25·t/r_m − 0.0025); axial strain range Δε ≤ 0.16 % for r_m/t ≤ 28.7, else
  (4.58·t/r_m + 0.003) %.
- C2 global buckling (6.5.9.2.2): effective compressive force N (wall force minus p·A_p) ≤ N_cr (eq. 37, 38) with Q of
  E3, γ_s 1.1; for a twin the force of both carriers against the casing's Q.
- PUR: compressive stress from the lateral spring force / (d_o per metre) ≤ 0.15 MPa (7.3.1); axial shear F/(π·Σd_o)
  ≤ 0.04 MPa (7.3.2: EN 253 aged at 140 °C with γ_m 2; isoplus PHB 9/12).
- Cushion stress ≤ 200 kPa (5.6.3); the pad sizing keeps the isoplus 50 % compression, which stays below it.
- Small angular deviations: the kink angle ≤ Table 7 by Δσ = E·α·ΔT (150 / 228 / 252 / 280 MPa: 4 / 2 / 1 / 0.5°,
  above 0°).
- Project class (Figure 1) per section reported: A for Δσ ≤ R_eT and r_g/t ≤ 28.7, B up to 330 MPa, C above or
  r_g/t > 28.7.
- Manufacturer: the series' allowed axial stress (isoplus 190 N/mm²) on run 3 only where the series gives it.
- Removed: `stress_range_allow_n7mm2`, `hoop_stress_allow_n7mm2`, `buckling_safety`, `lateral_slip_m`,
  `sigma_ax_allow_n7mm2` (deleted by the upgrade); kept with their sources: minimum cover, pad thickness, cold
  laying, leg movement, pressure PN 25 (isoplus).

### E7 Parameters and sources
New: `gamma_m` 1.1, `gamma_s` 1.1, `gamma_pressure` 1.25, `gamma_temperature` 1.2, `steel_rm_n7mm2` 360,
`e_pur_mpa` 6.5, `pur_compression_max_n7mm2` 0.15, `cushion_stress_max_kpa` 200, `sand_dense_upper` 1,
`sand_dense_lower` 0; changed: `axial_slip_m` 0.001, `friction_max`/`friction_min` with source Table 11,
`tau_pur_max_n7mm2` with source 7.3.2. Every source names "EN 13941-1:2019+A1:2021" and the clause; the report
header names the edition.

### E8 Validation
- Hand formulas (EN): friction length and restrained stress with eq. (8); E.6 twin stress split; eq. (37)–(42) on a
  restrained run; Annex C factors on given dimensions; Table 7 lookups.
- Isoplus comparisons kept with their deviations: Lmax PHB 12/4 against eq. (8) (2–19 % lower friction), maximum
  cover PHB 9/12 (PUR shear), twin trend PHB 12/5.

## Risks / Trade-offs

- [K_q read from a chart] → ±10 %, stated in the source; the table sits in `statics_catalog.py` with its page.
- [R_p0.2(T) of P235GH not from the licensed text] → source says so; projects may enter certificate values through
  the material's yield strength and the table can be replaced.
- [Three runs: about 50 % more run time] → accepted for correct actions per check (decision 2026-11-27).
- [Eq. (8) lowers the friction against FW 401 / isoplus (up to 25 %)] → that is the standard; the manufacturer
  check on run 3 uses the same friction, its deviation to the isoplus tables is documented.
- [Many template lines may now fail A1 or C1 at 120 °C] → a result; the report names the limit and its clause.

## Migration Plan

`upgradeProjectDB` deletes the removed keys and adds the new ones; the solver fingerprint changes, so earlier
results become out of date. Templates: material renamed. Rollback: older plugin versions add the removed keys back
with their old defaults.

## Open Questions

None.
