#isoplus tables used by the pipe statics (change statics-steel-solver); source: isoplus planning manual, 6th
#edition ("PHB chapter/page"), copy only with isoplus' permission, therefore only the values needed here
import bisect

SOURCE_EKO = 'isoplus PHB 7/2'
SOURCE_PAD = 'isoplus PHB 7/9'
SOURCE_MIN_COVER = 'isoplus PHB 9/11'

#steel outer diameter (mm) per DN of the rigid isoplus pipes (PHB 12/4)
DN_OUTER_MM = {20: 26.9, 25: 33.7, 32: 42.4, 40: 48.3, 50: 60.3, 65: 76.1, 80: 88.9, 100: 114.3, 125: 139.7, 150: 168.3,
               200: 219.1, 250: 273.0, 300: 323.9, 350: 355.6, 400: 406.4, 450: 457.2, 500: 508.0, 600: 610.0,
               700: 711.0, 800: 813.0, 900: 914.0, 1000: 1016.0}

#one-time compensator type TC, PN 25: DN -> (maximum travel u_m mm, axial spring rate N/mm, bellows area cm2) (PHB 7/2)
EKO = {20: (50, 176, 9.7), 25: (50, 176, 9.7), 32: (50, 204, 15.1), 40: (50, 177, 16.3), 50: (50, 224, 25.9),
       65: (70, 219, 42.1), 80: (70, 180, 67.8), 100: (80, 212, 109.9), 125: (80, 226, 159.9), 150: (100, 261, 230.5),
       200: (120, 361, 383.9), 250: (120, 362, 594.0), 300: (140, 353, 834.2), 350: (140, 617, 1004.3),
       400: (140, 505, 1310.0), 450: (150, 528, 1656.1), 500: (150, 537, 2042.8), 600: (150, 864, 2937.8)}

#expansion pad: (compression, stress N/mm2) at 20 degC (PHB 7/9); the curve ends at 50 %
PAD_CURVE = ((0.0, 0.0), (0.25, 0.045), (0.50, 0.110))

#minimum cover (m) by traffic class (PHB 9/11); single pipes: upper DN of each column
_COVER_SINGLE_DN = (125, 150, 200, 250, 300, 350, 400, 450, 500, 550, 1000)
_COVER_SINGLE = {'SLW 12': (0.40, 0.40, 0.40, 0.40, 0.40, 0.50, 0.50, 0.50, 0.60, 0.80, 1.00),
                 'SLW 30': (0.40, 0.40, 0.40, 0.40, 0.50, 0.50, 0.50, 0.60, 0.70, 0.90, 1.10),
                 'SLW 60': (0.40, 0.50, 0.50, 0.60, 0.60, 0.60, 0.70, 0.80, 0.90, 1.00, 1.20)}
_COVER_TWIN_DN = (80, 100, 125, 150, 200)
_COVER_TWIN = {'SLW 12': (0.40, 0.40, 0.40, 0.40, 0.40),
               'SLW 30': (0.40, 0.40, 0.40, 0.40, 0.50),
               'SLW 60': (0.40, 0.50, 0.50, 0.60, 0.60)}
#equivalent area load of the traffic classes, kN/m2 (PHB 9/11)
TRAFFIC_CLASSES = (('SLW 12', 6.7), ('SLW 30', 16.7), ('SLW 60', 33.3))


# ---------------------------------------------------------------- isoplus flexible systems (change statics-plastic-flexible)
#catalogue chapter 3 "Flexible Verbundsysteme" (Stand 15.12.2011, Korr. 2402); not committed, cited by section and page
FLEX = 'Kapitel 3 Flexible Verbundsysteme (15.12.2011)'
SOURCE_ISO13760 = 'ISO 13760 (Miner), as isoplus ' + FLEX + ' 3.5.1 p. 6 cites it'
SOURCE_RATINGS = 'pressure ratings of the series (DIN 16893, safety factor included)'


# ---------------------------------------------------------------- EN 13941-1:2019+A1:2021
EN = 'EN 13941-1:2019+A1:2021'
SOURCE_KQ = EN + ' Figure 10 (read from the chart, about 10 %)'
SOURCE_VU = EN + ' Table 12'
SOURCE_RP02 = 'EN 10216-2/10217-2 P235GH (t <= 16 mm), to be checked against the material standard'
SOURCE_TABLE7 = EN + ' Table 7'

#K_q by phi' (deg) and Z/D = (H + D/2)/D, Figure 10 (p. 51)
KQ_Z = (0.0, 2.0, 5.0, 10.0, 15.0, 20.0)
KQ = {15: (1.6, 2.0, 2.5, 2.9, 3.0, 3.1), 20: (2.3, 3.1, 4.0, 4.7, 5.0, 5.0), 25: (3.5, 4.8, 6.5, 7.5, 7.8, 8.0),
      30: (4.8, 7.3, 9.7, 12.2, 13.2, 13.6), 35: (7.0, 10.5, 15.0, 19.0, 22.0, 24.0), 40: (11.0, 16.0, 25.0, 33.0, 38.0, 42.0),
      45: (18.0, 25.0, 37.0, 52.0, 65.0, 78.0)}
#v_u in % of Z by casing diameter (mm), Table 12 (p. 52)
VU_DC = (75.0, 120.0, 300.0)
VU_LOOSE = (4.5, 3.0, 2.0)
VU_DENSE = (2.7, 2.0, 1.5)
#R_p0.2 of P235GH (degC, N/mm2); up to 50 degC the value at 20 degC (EN 13941-1 5.2.3.1)
RP02_P235GH = ((20.0, 235.0), (50.0, 235.0), (100.0, 198.0), (150.0, 187.0), (200.0, 170.0), (250.0, 150.0))
#largest small angular deviation 2 theta (deg) by axial stress E alpha dT (N/mm2), Table 7 (p. 33)
TABLE7 = ((150.0, 4.0), (228.0, 2.0), (252.0, 1.0), (280.0, 0.5))
#equivalent full cycles at m = 4 and 110 K, (lower, upper) for 30 and 50 years of operation, Table 14 (p. 77)
SOURCE_TABLE14 = EN + ' Table 14'
TABLE14 = {'transmission': ((100.0, 250.0), (170.0, 420.0)), 'distribution': ((250.0, 500.0), (420.0, 840.0)),
           'house_connection': ((1000.0, 2500.0), (1700.0, 4200.0))}
#partial safety factor for fatigue by project class, Table 15 (p. 78)
GAMMA_FAT = {'A': 5.0, 'B': 6.67, 'C': 10.0}
SOURCE_TABLE15 = EN + ' Table 15'
#S-N curves S = k N^(-1/m) (MPa): curve 1 eq. (81); curve 2 has no formula in the standard. Traced from the scanned
#Figure 29 it is flatter (about 3090 N^(-1/4.58)); m = 4 keeps eq. (70) and Table 14 valid, k is the lower envelope
#between N = 100 and 10 000 (touches at N = 100, up to 14 % below at 10 000)
SN_CURVES = {'butt_weld': (5000.0, 4.0, EN + ' 7.2.3.2 eq. (81), Figure 29 curve 1'),
             'fillet_weld': (3570.0, 4.0, EN + ' Figure 29 curve 2 (p. 85), traced, lower envelope with m = 4')}


def _interp(x, xs, ys):
    if x <= xs[0]:
        return ys[0]
    for x0, x1, y0, y1 in zip(xs, xs[1:], ys, ys[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return ys[-1]


def soilPressureCoefficient(phi_deg, z_over_d):
    """K_q of Figure 10, linear in phi' and Z/D, clamped to the chart."""
    phis = sorted(KQ)
    rows = [_interp(z_over_d, KQ_Z, KQ[p]) for p in phis]
    return _interp(phi_deg, [float(p) for p in phis], rows)


def ultimateLateralDisplacement(z, casing_d, dense):
    """v_u (m) of Table 12: % of Z by casing diameter, linear between the rows."""
    pct = _interp(casing_d * 1000.0, VU_DC, VU_DENSE if dense else VU_LOOSE)
    return pct / 100.0 * z


def proofStrengthP235GH(t_c):
    """R_p0.2(T) of P235GH, N/mm2."""
    return _interp(t_c, [p[0] for p in RP02_P235GH], [p[1] for p in RP02_P235GH])


def maxAngularDeviation(delta_sigma):
    """Largest small angular deviation (deg) for this axial stress range; above the last row 0."""
    for stress, angle in TABLE7:
        if delta_sigma <= stress:
            return angle
    return 0.0


def nominalDiameter(d_outer_m):
    """DN of the rigid isoplus pipe with this steel outer diameter (nearest within 2 mm), else None."""
    d = d_outer_m * 1000.0
    dn = min(DN_OUTER_MM, key=lambda k: abs(DN_OUTER_MM[k] - d))
    return dn if abs(DN_OUTER_MM[dn] - d) <= 2.0 else None


def oneTimeCompensator(dn):
    """(maximum travel m, spring rate N/m, bellows area m2) of the isoplus one-time compensator of this DN, else None."""
    row = EKO.get(dn)
    if row is None:
        return None
    return row[0] / 1000.0, row[1] * 1000.0, row[2] / 1e4


def trafficClass(load_kn_m2):
    """The lightest traffic class whose area load is at least the given load; above SLW 60 still SLW 60."""
    for name, load in TRAFFIC_CLASSES:
        if load_kn_m2 <= load + 1e-9:
            return name
    return TRAFFIC_CLASSES[-1][0]


def minimumCover(dn, twin, load_kn_m2):
    """Minimum cover (m) of PHB 9/11, or None when the DN is outside the table."""
    cls = trafficClass(load_kn_m2)
    limits, values = (_COVER_TWIN_DN, _COVER_TWIN[cls]) if twin else (_COVER_SINGLE_DN, _COVER_SINGLE[cls])
    if dn is None or dn > limits[-1]:
        return None
    return values[bisect.bisect_left(limits, dn)]


def padStrain(stress_n_mm2):
    """Compression of an expansion pad under this pressure; beyond 50 % the last slope of the curve is extended."""
    s = abs(stress_n_mm2)
    for (e0, s0), (e1, s1) in zip(PAD_CURVE, PAD_CURVE[1:]):
        if s <= s1:
            return e0 + (s - s0) * (e1 - e0) / (s1 - s0)
    (e0, s0), (e1, s1) = PAD_CURVE[-2], PAD_CURVE[-1]
    return e1 + (s - s1) * (e1 - e0) / (s1 - s0)
