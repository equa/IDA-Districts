# coding=utf-8
"""Cost data of the network: pipe cost columns, economic scenarios and their example values
(OpenSpec change network-cost-data).

Example values (research of 2026-11-16, all labelled `example`):
- KWW-Technikkatalog Wärmeplanung 08/2026, Tab 36 (KMR steel bonded pipe, single pipes, 2026 €, per trench metre and
  pipe pair): material ≈ 23 + 3.05·DN, civil works (minimum) unpaved ≈ 120 + 5.5·DN, paved ≈ 155 + 9.4·DN;
  DN175 and DN225 interpolated. https://www.kww-halle.de/angebote/infothek/detail/kww-technikkatalog-waermeplanung-begleitdokument
- Service life of pipes 40 a (VDI 2067-1), pumps 15 a; maintenance about 1 %/a pipes, 2.5 %/a pumps (unconfirmed).
- EN 13941: up to PN25, 120 °C; the common series is PN16.
- Pump 500 €/kW of peak electric power, installed (pump, frequency converter, fittings, installation); 100 €/kW
  (arXiv 2205.12019, Table 1) covered the pump alone (review of the cost report, 2026-11-24).
- Large air-source heat pump: SPF 2.5 at 70 °C, 1.8 at 95 °C (KWW Tab 24/25) -> heat price = electricity / SPF.
- Components (change economic-scenario-ui D4, review of 2026-12-01): breakpoints of the specific investment from the
  technology data of the Danish Energy Agency (Energistyrelsen), licensed CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/); 2025 euros unless noted, total investment (installed); changed:
  the investment per unit converted to €/kW or €/m³, the 2025 column taken:
  - Technology Data for Individual Heating Plants, data sheets April 2026 (ens.dk/media/8518): 202 gas boiler,
    203 indirect district heating substation, 207 heat pumps air-to-water and ground source, each for a
    single-family house and an apartment complex;
  - Technology Data for Generation of Electricity and District Heating, data sheets August 2026 (ens.dk/media/8615):
    40 compression heat pumps air source and waste heat 1/3/10 MW, 41 electric boilers, 44 natural gas DH only
    (price years 2015/2020);
  - Technology Data for Energy Storage, data sheet (ens.dk/media/6589): 140 pit thermal energy storage (cost formula,
    2020 prices);
  - Technology Data for Transport of Energy, data sheets (ens.dk/media/7681): 3.1 district heating transmission, heat
    exchanger station 140 €/kW (2025; range 77-168 €/kW).
- District heating substations: KWW-Technikkatalog (below), Wärmenetze Hausstationen 10-1000 kW, indirect, incl.
  smallest control, shut-off valves and expansion vessel, 30 % installation, price year 2026.
- Buffer tanks and tank (container) storage: Deutsche Energie-Agentur (dena, 2026): KWW-Technikkatalog Wärmeplanung.
  Version 1.1. Berlin. Rights holder: Bundesministerium für Wirtschaft und Energie; licensed CC BY 4.0. Total
  investment incl. installation, price year 2026; changed: the total investment per tank converted to €/m³, both
  series in one tank type. Tab "Technologiedaten Wärmespeicher": Pufferspeicher 150-5000 l, Saisonalspeicher Behälter
  1000-20000 m³ (the Danish Energy Agency gives 240-280 €/m³ for 4500-45000 m³ tanks).
  nPro (npro.energy) served as a benchmark only; its tables are not used (no licence for reuse).
  Pumps: 500 €/kW, an own estimate (above). Chillers, expansion vessels and valves: no example values.
"""
import math

from .db import addMissingColumns

EXAMPLE_SOURCE = 'example values: KWW-Technikkatalog Wärmeplanung 08/2026 Tab 36, VDI 2067-1, EN 13941'

PIPE_COST_COLUMNS = {'maintenance_pct': 'numeric', 'lifetime_a': 'numeric', 'p_max_bar': 'numeric', 'example': 'boolean DEFAULT false'}

# KWW 2026 Tab 36: material per trench metre and pipe pair [€/m]
KWW_MATERIAL_PAIR = {20: 71, 25: 87, 32: 111, 40: 137, 50: 169, 65: 217, 80: 265, 100: 328, 125: 406, 150: 483,
                     175: 560, 200: 636, 225: 712, 250: 787, 300: 937, 350: 1086}
EXAMPLE_PIPE = {'maintenance_pct': 1.0, 'lifetime_a': 40, 'p_max_bar': 16}

# columns of public.pipe_bundle_types removed by the upgrade (and skipped when resources of older projects are imported)
BUNDLE_COST_COLUMNS = ('invest_costs', 'operation_costs')

COST_GROUPS = ('electricity', 'heat', 'cold', 'maintenance', 'investment', 'fuel', 'purchased_heat', 'ambient')
# the carriers of the energy-use list (plant-energy-costs D4); added to every scenario without a price
CARRIER_GROUPS = (('fuel', 'price of fuel (boilers)'), ('purchased_heat', 'price of purchased heat (waste heat)'))
SYSTEM_BOUNDARIES = ('operator', 'system')
DEFAULT_MARGINAL_THRESHOLD_PCT = 5.0
# empty system boundary: 'system' when a customer template has an electricity entry in the energy-use list
SCENARIO_COLUMNS = {'system_boundary': 'text', 'marginal_threshold_pct': 'numeric DEFAULT 5', 'active': 'boolean DEFAULT false'}
# the settings a copy takes over (not the name, not 'active')
SCENARIO_SETTINGS = ('interest_pct', 'period_a', 'residual_value', 'default_surface', 'el_profile_file', 'example', 'description',
                     'system_boundary', 'marginal_threshold_pct')
# moved into public.component_costs (change economic-scenario-ui D4), dropped after the move
OLD_PUMP_COLUMNS = ('pump_costs_eur7kw', 'pump_maintenance_pct', 'pump_lifetime_a')
COMPONENT_COLUMNS = ('component', 'size_variable', 'size_unit', 'cost_form', 'a_eur', 'b_eur', 'n_exp', 'size_min', 'size_max',
                     'maintenance_pct', 'lifetime_a', 'price_year', 'scope', 'vat', 'confidence', 'source', 'license', 'description')
# columns added to component_costs after its first form (economic-scenario-ui D4: breakpoints and metadata)
COMPONENT_META_COLUMNS = {'cost_form': "text DEFAULT 'power'", 'size_min': 'numeric', 'size_max': 'numeric', 'price_year': 'integer',
                          'scope': 'text', 'vat': 'text', 'confidence': 'text', 'source': 'text', 'license': 'text'}
COST_FORMS = ('points', 'power')
SCOPES = ('installed', 'equipment', 'unknown')
VAT_BASES = ('net', 'gross', 'unknown')
CONFIDENCES = ('indicative', 'estimate', 'quotation')
SURFACES = ('paved', 'unpaved')

ECONOMIC_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS public.economic_scenarios
(
  id serial,
  name text,
  interest_pct numeric, --discount rate, %/a
  period_a integer, --amortization period, years
  residual_value boolean DEFAULT true, --linear residual value of the items at the end of the period
  default_surface text, --surface of trench parts not on a street
  el_profile_file text, --hourly electricity price profile in <project>\\prices (normalized to mean 1); empty = flat
  example boolean DEFAULT false,
  description text,
  system_boundary text, --operator, system; empty: system if a customer template has an electricity entry (energyUse.json)
  marginal_threshold_pct numeric DEFAULT 5, --a plant runs above this share of its peak heat flow (marginal price)
  active boolean DEFAULT false, --the project's active scenario: the default of the cost optimization and the reports
  CONSTRAINT economic_scenarios_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.price_groups
(
  id serial,
  scenario_id integer,
  cost_group text, --electricity, heat, cold, maintenance, investment
  start_price numeric, --electricity €/kWh in year 0; heat and cold: price curves; maintenance and investment: escalation only
  escalation_pct numeric, --%/a, level(t) = (1 + escalation)^t unless price_levels has year t
  description text,
  CONSTRAINT price_groups_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.price_levels
(
  id serial,
  scenario_id integer,
  cost_group text,
  year integer,
  factor numeric, --level of the year relative to year 0
  CONSTRAINT price_levels_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.price_curves
(
  id serial,
  scenario_id integer,
  mode text, --heat, cold
  t_supply numeric, --supply temperature of the plant, °C
  price_eur7kwh numeric, --price of year 0; linear between the rows, constant outside
  CONSTRAINT price_curves_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.trench_costs
(
  id serial,
  scenario_id integer,
  surface text,
  a_eur7m numeric, --civil works per trench metre: a + b * DN of the largest pipe of the bundle
  b_eur7m_dn numeric,
  description text,
  CONSTRAINT trench_costs_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.component_costs
(
  id serial,
  scenario_id integer,
  component text, --type key, e.g. pumps
  size_variable text, --what the size is, e.g. peak electric power
  size_unit text,
  a_eur numeric, --investment of one component: a + b * size^n
  b_eur numeric,
  n_exp numeric DEFAULT 1,
  maintenance_pct numeric, --%/a of the investment
  lifetime_a numeric,
  description text,
  cost_form text DEFAULT 'power', --points: interpolated specific cost of component_cost_points; power: a + b * size^n
  size_min numeric, --validity range of the cost data; outside it the nearest point's specific cost holds, with a warning
  size_max numeric,
  price_year integer,
  scope text, --installed, equipment, unknown
  vat text, --net, gross, unknown
  confidence text, --indicative, estimate, quotation
  source text,
  license text,
  CONSTRAINT component_costs_pkey PRIMARY KEY (id),
  CONSTRAINT component_costs_scenario_component UNIQUE (scenario_id, component)
);
CREATE TABLE IF NOT EXISTS public.component_cost_overrides
(
  id serial,
  scenario_id integer,
  component_name text, --the name of an entry of the project's component list (components.json)
  feature_id integer, --one customer or plant; empty: every feature of the entry
  investment_eur numeric, --replaces the cost of the component type; empty: the type's cost
  maintenance_pct numeric,
  lifetime_a numeric,
  description text,
  CONSTRAINT component_cost_overrides_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.component_cost_points
(
  id serial,
  scenario_id integer,
  component text,
  size numeric, --in the unit of the component type
  eur_per_unit numeric, --specific investment at this size, linear between the points
  CONSTRAINT component_cost_points_pkey PRIMARY KEY (id)
);
"""

BASE_SCENARIO = {'name': 'base', 'interest_pct': 3.0, 'period_a': 40, 'residual_value': True, 'default_surface': 'paved',
                 'el_profile_file': '', 'example': True, 'description': EXAMPLE_SOURCE}
# a carrier the energy-use list detects needs a price, or its energy counts as free (the evaluation falls back to
# priced pipe losses then, cost-sensitivity D10): fuel and purchased heat with example prices too
BASE_PRICE_GROUPS = [('electricity', 0.25, 2.0, 'example: 0.25 €/kWh, +2 %/a'), ('heat', None, 2.0, 'price curve heat'),
                     ('cold', None, 2.0, 'price curve cold'), ('maintenance', None, 2.0, 'escalation of maintenance'),
                     ('investment', None, 2.0, 'escalation of replacements'),
                     ('fuel', 0.10, 2.0, 'example: 0.10 €/kWh fuel (natural gas incl. CO2 price) for boilers, +2 %/a'),
                     ('purchased_heat', 0.04, 2.0, 'example: 0.04 €/kWh purchased heat (waste heat), +2 %/a')]
# electricity 0.25 €/kWh / SPF of a large air-source heat pump (KWW 2026); cold: chiller EER 4
BASE_PRICE_CURVES = [('heat', 70, 0.10), ('heat', 95, 0.139), ('cold', 6, 0.0625)]
NO_EXAMPLE = 'no example value: enter the costs'
INCLUDED = 'no example value: included in the substation and plant prices; enter costs only for a separately costed unit'
CC_BY = 'CC BY 4.0, https://creativecommons.org/licenses/by/4.0/'
DEA_INDIVIDUAL = 'Danish Energy Agency, Technology Data for Individual Heating Plants (data sheets April 2026)'
DEA_GENERATION = 'Danish Energy Agency, Technology Data for Generation of Electricity and District Heating (data sheets August 2026)'
DEA_STORAGE = 'Danish Energy Agency, Technology Data for Energy Storage (data sheet)'
DEA_TRANSPORT = 'Danish Energy Agency, Technology Data for Transport of Energy (data sheets)'
KWW = ('Deutsche Energie-Agentur (dena, 2026): KWW-Technikkatalog Wärmeplanung. Version 1.1. Berlin; rights holder: Bundesministerium für '
       'Wirtschaft und Energie')


def _component(key, size_variable, unit, form='power', a=None, b=None, n=1.0, points=(), size_range=(None, None), maintenance=None,
               lifetime=None, year=None, scope='unknown', vat='unknown', confidence='indicative', source=None, license=None, description=NO_EXAMPLE):
    return {'component': key, 'size_variable': size_variable, 'size_unit': unit, 'cost_form': form, 'a_eur': a, 'b_eur': b, 'n_exp': n,
            'size_min': size_range[0], 'size_max': size_range[1], 'maintenance_pct': maintenance, 'lifetime_a': lifetime, 'price_year': year,
            'scope': scope, 'vat': vat, 'confidence': confidence, 'source': source, 'license': license, 'description': description,
            'points': list(points)}


# the example costs of a new scenario (D4, D5); points: (size, € per unit of size)
BASE_COMPONENTS = [
    _component('pumps', 'peak electric power', 'kW', a=0.0, b=500.0, maintenance=2.5, lifetime=15.0, year=2026, scope='installed',
               confidence='estimate', source='own estimate, review of the cost report 2026-11-24',
               description='example: 500 €/kW installed (pump, frequency converter, fittings, installation)'),
    _component('heat_exchanger', 'rated heat transfer (QRat)', 'kW', 'points',
               points=[(10, 500.0), (30, 250.0), (60, 160.0), (100, 120.0), (200, 80.0), (500, 40.0), (1000, 30.0)], size_range=(10, 1000),
               lifetime=25.0, year=2026, scope='installed', source=KWW + ', Wärmenetze Hausstationen 10-1000 kW', license=CC_BY,
               description='example: indirect district heating substation incl. control, shut-off valves and expansion vessel, 5 k€ at 10 kW to 30 k€ at 1 MW'),
    _component('heat_exchanger_station', 'rated heat transfer (QRat)', 'kW', 'power', a=0.0, b=140.2, n=1.0, size_range=(1000, 500000),
               year=2025, scope='unknown', source=DEA_TRANSPORT + ', 3.1 district heating transmission, heat exchanger station', license=CC_BY,
               description='example: heat exchanger station of a plant or a transmission line, 140 €/kW (range 77 to 168 €/kW)'),
    _component('heat_pump_brine', 'condenser heat at the dimensioning point', 'kW', 'points', points=[(5, 3010.7), (160, 1148.3)],
               size_range=(3, 200), lifetime=22.0, year=2025, scope='installed', source=DEA_INDIVIDUAL + ', 207 heat pump ground source', license=CC_BY,
               description='example: ground-source heat pump incl. ground loop, 15.1 k€ at 5 kW, 184 k€ at 160 kW'),
    _component('heat_pump_air', 'condenser heat at the dimensioning point', 'kW', 'points',
               points=[(5, 2180.0), (160, 918.7), (1000, 1150.0), (3000, 1100.0), (10000, 1020.0)], size_range=(3, 20000), lifetime=20.0, year=2025,
               scope='installed', source=DEA_INDIVIDUAL + ', 207 heat pump air-to-water; ' + DEA_GENERATION + ', 40 compression heat pump air source',
               license=CC_BY, description='example: air-source heat pump, 2180 €/kW at 5 kW to 1020 €/kW at 10 MW (district heating plants incl. building and air cooler)'),
    _component('heat_pump_water', 'condenser heat at the dimensioning point', 'kW', 'points', points=[(1000, 1130.0), (3000, 950.0), (10000, 950.0)],
               size_range=(200, 20000), lifetime=25.0, year=2025, scope='installed', source=DEA_GENERATION + ', 40 compression heat pump waste heat',
               license=CC_BY, description='example: water-source (waste heat) heat pump for district heating, 1130 €/kW at 1 MW, 950 €/kW at 3 to 10 MW'),
    _component('boiler', 'maximum heating capacity (QMax)', 'kW', 'points', points=[(14, 310.8), (160, 158.1), (500, 63.8), (10000, 63.8)],
               size_range=(10, 10000), lifetime=25.0, year=2025, scope='installed',
               source=DEA_INDIVIDUAL + ', 202 natural gas boiler; ' + DEA_GENERATION + ', 44 natural gas DH only (price years 2015/2020)',
               license=CC_BY, description='example: natural gas boiler, 311 €/kW at 14 kW, 158 €/kW at 160 kW, 64 €/kW for district heating boilers'),
    _component('electric_boiler', 'maximum heating capacity', 'kW', 'points', points=[(5000, 154.6), (20000, 70.0)], size_range=(1000, 40000),
               lifetime=20.0, year=2025, scope='installed', source=DEA_GENERATION + ', 41 electric boiler small and large', license=CC_BY,
               description='example: electric boiler for district heating, 155 €/kW at 5 MW, 70 €/kW at 20 MW'),
    _component('chiller', 'maximum cooling capacity (QMax)', 'kW'),
    # no source covers 5-1000 m³: the log-log interpolation bridges it (about 950 €/m³ at 100 m³, Q16)
    _component('tank', 'volume', 'm³', 'points',
               points=[(0.15, 6666.7), (0.3, 5000.0), (0.5, 4000.0), (1.0, 3000.0), (1.5, 2533.3), (3.0, 1900.0), (5.0, 1540.0),
                       (1000, 650.0), (5000, 560.0), (10000, 530.0), (20000, 500.0)],
               size_range=(0.15, 20000), lifetime=20.0, year=2026, scope='installed',
               source=KWW + ', Technologiedaten Wärmespeicher, Pufferspeicher 150-5000 l and Saisonalspeicher Behälter 1000-20000 m³', license=CC_BY,
               description='example: buffer tank 1000 € at 150 l to 7700 € at 5 m³; tank storage 650 €/m³ at 1000 m³ to 500 €/m³ at 20000 m³; 5 to 1000 m³ interpolated'),
    _component('seasonal_storage', 'volume', 'm³', 'power', a=1840000.0, b=42.0, n=1.0, size_range=(10000, 200000), lifetime=30.0, year=2020,
               scope='installed', source=DEA_STORAGE + ', 140 pit thermal energy storage', license=CC_BY,
               description='example: pit thermal energy storage, 1.84 M€ + 42 €/m³ (69 €/m³ at 70000 m³)'),
    # no licensed source; the substation and plant prices include them, so a separate entry would count them twice
    _component('expansion_vessel', 'volume', 'm³', description=INCLUDED),
    _component('valve', 'flow factor at full opening (Kvs)', 'm³/h', description=INCLUDED),
]
# shown names of the component keys and size variables (translated with tr_msg)
COMPONENT_LABELS = {'pumps': 'pumps', 'heat_exchanger': 'heat exchanger (substation)', 'heat_exchanger_station': 'heat exchanger station', 'heat_pump_brine': 'heat pump brine-to-brine',
                    'heat_pump_air': 'heat pump air-source', 'heat_pump_water': 'heat pump water-source', 'boiler': 'boiler',
                    'electric_boiler': 'electric boiler', 'chiller': 'chiller', 'tank': 'tank', 'seasonal_storage': 'seasonal storage',
                    'expansion_vessel': 'expansion vessel', 'valve': 'valve', 'points': 'breakpoints', 'power': 'a + b · size^n',
                    'installed': 'installed', 'equipment': 'equipment only', 'unknown': 'unknown', 'net': 'net', 'gross': 'gross',
                    'indicative': 'indicative', 'estimate': 'estimate', 'quotation': 'quotation'}
# the description of the pump rows moved from the scenario columns, and its earlier wordings
MOVED_PUMPS = 'pump costs of this scenario: €/kW of the peak electric pump power'
OLD_MOVED_PUMPS = ('moved from the scenario', 'pump costs of this scenario: €/kW of the peak electric pump power, taken over from the former scenario settings')
BASE_TRENCH_COSTS = [('paved', 155, 9.4, 'KWW 2026 Tab 36, civil works minimum, paved'),
                     ('unpaved', 120, 5.5, 'KWW 2026 Tab 36, civil works minimum, unpaved')]


def examplePipeCosts(dn):
    """Material and laying per pipe [€/m]: half the KWW pair value, the fitted line outside the table."""
    pair = KWW_MATERIAL_PAIR.get(dn, 23 + 3.05 * dn)
    return round(pair / 2, 1)


def ensurePipeCostColumns(cur):
    """Adds maintenance, lifetime, p_max and example to public.pipes of projects created before (values stay empty)."""
    addMissingColumns(cur, 'pipes', PIPE_COST_COLUMNS)


def dropBundleCostColumns(cur):
    """Removes invest_costs and operation_costs of public.pipe_bundle_types: never used, the costs are per pipe
    (pipes.costs) and per scenario. One ALTER TABLE and only if a column exists (see addMissingColumns)."""
    cur.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'pipe_bundle_types'
                   AND column_name = ANY(%s);""", (list(BUNDLE_COST_COLUMNS),))
    existing = [row['column_name'] for row in cur.fetchall()]
    if existing:
        cur.execute('ALTER TABLE public.pipe_bundle_types {};'.format(', '.join('DROP COLUMN IF EXISTS {}'.format(col) for col in existing)))  # nosec B608


def ensureEconomicTables(cur):
    """Creates the scenario tables if missing and the scenario 'base' with example values if there is none; older
    projects get the columns and the carrier groups of change plant-energy-costs, their pump columns moved into
    component_costs and an active scenario (change economic-scenario-ui)."""
    cur.execute(ECONOMIC_TABLES_SQL)
    addMissingColumns(cur, 'economic_scenarios', SCENARIO_COLUMNS)
    addMissingColumns(cur, 'component_costs', COMPONENT_META_COLUMNS)
    movePumpColumns(cur)
    # rows of a deleted scenario would attach to a new scenario that gets its id again (serial after a table rebuild)
    for table in ('component_costs', 'component_cost_points', 'component_cost_overrides'):
        cur.execute('DELETE FROM public.{} WHERE scenario_id IS NULL OR scenario_id NOT IN (SELECT id FROM public.economic_scenarios);'.format(table))  # nosec B608
    cur.execute('UPDATE public.component_costs SET description = %s WHERE description = ANY(%s);', (MOVED_PUMPS, list(OLD_MOVED_PUMPS)))
    # rows written while this change was developed: the heat pump split into brine and air, the valve sized by its Kvs
    cur.execute("""UPDATE public.component_costs SET component = 'heat_pump_air' WHERE component = 'heat_pump'
        AND NOT EXISTS (SELECT 1 FROM public.component_costs c WHERE c.scenario_id = component_costs.scenario_id AND c.component = 'heat_pump_air');""")
    cur.execute("""UPDATE public.component_costs SET size_variable = 'flow factor at full opening (Kvs)', size_unit = 'm³/h'
        WHERE component = 'valve' AND size_unit = 'pcs';""")
    cur.execute('SELECT count(*) AS n FROM public.economic_scenarios;')
    if not cur.fetchone()['n']:
        createScenario(cur, BASE_SCENARIO['name'])
    ensureCarrierGroups(cur)
    ensureComponentTypes(cur)
    cur.execute('SELECT 1 FROM public.economic_scenarios WHERE active LIMIT 1;')
    if cur.fetchone() is None:
        cur.execute('UPDATE public.economic_scenarios SET active = true WHERE id = (SELECT min(id) FROM public.economic_scenarios);')


def movePumpColumns(cur):
    """the pump costs of projects created before change economic-scenario-ui: a pumps row per scenario (a = 0,
    b = €/kW, n = 1), then the columns dropped (D4)"""
    cur.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'economic_scenarios'
                   AND column_name = ANY(%s);""", (list(OLD_PUMP_COLUMNS),))
    if len(cur.fetchall()) < len(OLD_PUMP_COLUMNS):
        return
    cur.execute("""INSERT INTO public.component_costs (scenario_id, component, size_variable, size_unit, a_eur, b_eur, n_exp, maintenance_pct, lifetime_a, description)
        SELECT s.id, 'pumps', 'peak electric power', 'kW', 0, s.pump_costs_eur7kw, 1, s.pump_maintenance_pct, s.pump_lifetime_a, %s
        FROM public.economic_scenarios s
        WHERE NOT EXISTS (SELECT 1 FROM public.component_costs c WHERE c.scenario_id = s.id AND c.component = 'pumps');""", (MOVED_PUMPS,))
    cur.execute('ALTER TABLE public.economic_scenarios {};'.format(', '.join('DROP COLUMN IF EXISTS {}'.format(c) for c in OLD_PUMP_COLUMNS)))  # nosec B608


def createScenario(cur, name):
    """a scenario with the example values of a new project (D5): settings, price groups, price curves, trench costs and
    the components; returns its id"""
    values = dict(BASE_SCENARIO, name=name)
    cols = list(values)
    cur.execute('INSERT INTO public.economic_scenarios ({}) VALUES ({}) RETURNING id;'.format(','.join(cols), ','.join(['%s'] * len(cols))),  # nosec B608
                [values[c] for c in cols])
    sid = cur.fetchone()['id']
    for group, price, escalation, description in BASE_PRICE_GROUPS:
        cur.execute('INSERT INTO public.price_groups (scenario_id,cost_group,start_price,escalation_pct,description) VALUES (%s,%s,%s,%s,%s);',
                    (sid, group, price, escalation, description))
    for mode, t, price in BASE_PRICE_CURVES:
        cur.execute('INSERT INTO public.price_curves (scenario_id,mode,t_supply,price_eur7kwh) VALUES (%s,%s,%s,%s);', (sid, mode, t, price))
    for surface, a, b, description in BASE_TRENCH_COSTS:
        cur.execute('INSERT INTO public.trench_costs (scenario_id,surface,a_eur7m,b_eur7m_dn,description) VALUES (%s,%s,%s,%s,%s);',
                    (sid, surface, a, b, description))
    for component in BASE_COMPONENTS:
        cur.execute('INSERT INTO public.component_costs (scenario_id,{}) VALUES (%s,{});'.format(','.join(COMPONENT_COLUMNS), ','.join(['%s'] * len(COMPONENT_COLUMNS))),  # nosec B608
                    [sid] + [component[c] for c in COMPONENT_COLUMNS])
        for size, eur in component['points']:
            cur.execute('INSERT INTO public.component_cost_points (scenario_id, component, size, eur_per_unit) VALUES (%s,%s,%s,%s);',
                        (sid, component['component'], size, eur))
    return sid


CHILD_TABLES = {'price_groups': 'cost_group,start_price,escalation_pct,description', 'price_levels': 'cost_group,year,factor',
                'price_curves': 'mode,t_supply,price_eur7kwh', 'trench_costs': 'surface,a_eur7m,b_eur7m_dn,description',
                'component_costs': ','.join(COMPONENT_COLUMNS), 'component_cost_points': 'component,size,eur_per_unit',
                'component_cost_overrides': 'component_name,feature_id,investment_eur,maintenance_pct,lifetime_a,description'}


def copyScenario(cur, scenario_id, name):
    """a copy of a scenario with all its rows, components included; the copy is not active (D5); returns its id"""
    cols = ','.join(SCENARIO_SETTINGS)
    cur.execute('INSERT INTO public.economic_scenarios (name,{c}) SELECT %s,{c} FROM public.economic_scenarios WHERE id = %s RETURNING id;'.format(c=cols),  # nosec B608
                (name, scenario_id))
    new_id = cur.fetchone()['id']
    for table, child in CHILD_TABLES.items():
        cur.execute('INSERT INTO public.{t} (scenario_id,{c}) SELECT %s,{c} FROM public.{t} WHERE scenario_id = %s;'.format(t=table, c=child),  # nosec B608
                    (new_id, scenario_id))
    return new_id


def deleteScenario(cur, scenario_id):
    """deletes a scenario with its rows; refuses the last one (ValueError); the first remaining one becomes active if
    the deleted one was (D5)"""
    cur.execute('SELECT count(*) AS n FROM public.economic_scenarios;')
    if cur.fetchone()['n'] <= 1:
        raise ValueError('last scenario')
    for table in CHILD_TABLES:
        cur.execute('DELETE FROM public.{} WHERE scenario_id = %s;'.format(table), (scenario_id,))  # nosec B608
    cur.execute('DELETE FROM public.economic_scenarios WHERE id = %s;', (scenario_id,))
    cur.execute('SELECT 1 FROM public.economic_scenarios WHERE active LIMIT 1;')
    if cur.fetchone() is None:
        cur.execute('UPDATE public.economic_scenarios SET active = true WHERE id = (SELECT min(id) FROM public.economic_scenarios);')


def activeScenario(cur):
    """the id of the project's active scenario, or of the first one when none is marked; None without scenarios (D2)"""
    cur.execute("SELECT to_regclass('public.economic_scenarios') IS NOT NULL AS ok;")
    if not cur.fetchone()['ok']:
        return None
    cur.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'economic_scenarios'
                   AND column_name = 'active';""")
    order = 'active DESC NULLS LAST, id' if cur.fetchone() else 'id'
    cur.execute('SELECT id FROM public.economic_scenarios ORDER BY {} LIMIT 1;'.format(order))  # nosec B608
    row = cur.fetchone()
    return row['id'] if row else None


def setActiveScenario(cur, scenario_id):
    cur.execute('UPDATE public.economic_scenarios SET active = (id = %s);', (scenario_id,))


def scenarioName(cur, scenario_id):
    """the name of a scenario, or None when it was deleted"""
    cur.execute('SELECT name FROM public.economic_scenarios WHERE id = %s;', (scenario_id,))
    row = cur.fetchone()
    return row['name'] if row else None


def specificCost(points, size):
    """the specific cost at a size between the breakpoints [(size, € per unit)], interpolated on a log-log scale (a power
    law between two points: cost curves are close to power laws, and the points are sparse, Q16); linear where a value
    is not positive; outside the points the nearest point's value (no extrapolation, D4)"""
    points = sorted(points)
    if size <= points[0][0]:
        return points[0][1]
    if size >= points[-1][0]:
        return points[-1][1]
    for (s0, c0), (s1, c1) in zip(points, points[1:]):
        if s0 <= size <= s1:
            if s1 <= s0:
                return c1
            if min(s0, c0, c1) > 0:
                share = math.log(size / s0) / math.log(s1 / s0)
                return math.exp(math.log(c0) + share * math.log(c1 / c0))
            return c0 + (c1 - c0) * (size - s0) / (s1 - s0)
    return points[-1][1]


def componentCost(component, size):
    """investment of one component of a component_costs row (as loadScenario gives it): size times the interpolated
    specific cost of its breakpoints, or a + b * size^n"""
    size = max(size, 0.0)
    if component.get('cost_form') == 'points':
        return size * specificCost(component['points'], size) if component.get('points') else 0.0
    return component['a_eur'] + component['b_eur'] * size ** component['n_exp']


def outsideRange(component, size):
    """'below' or 'above' the validity range of a component's cost data, else None"""
    low, high = component.get('size_min'), component.get('size_max')
    if low is not None and size < low:
        return 'below'
    if high is not None and size > high:
        return 'above'
    return None


def pumpCosts(scenario):
    """the pumps row of a loaded scenario (zeros when the scenario has none)"""
    return (scenario.get('components') or {}).get('pumps') or {'cost_form': 'power', 'a_eur': 0.0, 'b_eur': 0.0, 'n_exp': 1.0, 'maintenance_pct': 0.0,
                                                               'lifetime_a': 0.0, 'points': []}


def ensureComponentTypes(cur):
    """every component type in every scenario that lacks it, without costs: existing scenarios keep their values
    (the example costs are only for new scenarios)"""
    for component in BASE_COMPONENTS:
        cur.execute("""INSERT INTO public.component_costs (scenario_id, component, size_variable, size_unit, cost_form, n_exp, description)
            SELECT s.id, %s, %s, %s, %s, 1, %s FROM public.economic_scenarios s
            WHERE NOT EXISTS (SELECT 1 FROM public.component_costs c WHERE c.scenario_id = s.id AND c.component = %s);""",
                    (component['component'], component['size_variable'], component['size_unit'], component['cost_form'], NO_EXAMPLE, component['component']))


def ensureCarrierGroups(cur):
    """the price groups fuel and purchased heat in every scenario that lacks them, without a price (the evaluation names
    a carrier in use without a price)"""
    for group, description in CARRIER_GROUPS:
        cur.execute("""INSERT INTO public.price_groups (scenario_id, cost_group, start_price, escalation_pct, description)
            SELECT s.id, %s, NULL, NULL, %s FROM public.economic_scenarios s
            WHERE NOT EXISTS (SELECT 1 FROM public.price_groups g WHERE g.scenario_id = s.id AND g.cost_group = %s);""",
                    (group, description, group))


def systemBoundary(scenario, energy_list):
    """'operator' or 'system' of a loaded scenario: its setting, or 'system' when a customer template has an
    electricity entry in the energy-use list (decentral heat pumps)"""
    value = (scenario.get('scenario') or {}).get('system_boundary')
    if value in SYSTEM_BOUNDARIES:
        return value
    entries = (energy_list or {}).get('entries', [])
    return 'system' if any(e['feature'] == 'customer' and e.get('carrier') == 'electricity' and not e.get('missing') for e in entries) else 'operator'


def trenchSurfaces(cur, extra=()):
    """The surfaces with trench costs in any scenario, plus the given values (e.g. those already in use), sorted.
    The trench costs define the surfaces; the dropdowns of the streets and the default surface offer them."""
    cur.execute("SELECT to_regclass('public.trench_costs') IS NOT NULL AS ok;")
    surfaces = set()
    if cur.fetchone()['ok']:
        cur.execute("SELECT DISTINCT surface FROM public.trench_costs WHERE surface IS NOT NULL AND surface <> '';")
        surfaces = {row['surface'] for row in cur.fetchall()}
    return sorted(surfaces | {value for value in extra if value})


def loadScenario(cur, scenario_id):
    """{'scenario': row, 'groups': {group: row}, 'levels': {group: {year: factor}}, 'curves': {mode: [(t, price)]},
    'trench': {surface: (a, b)}, 'components': {component: row}, 'overrides': [row]} of one scenario."""
    cur.execute('SELECT * FROM public.economic_scenarios WHERE id = %s;', (scenario_id,))
    scenario = cur.fetchone()
    if not scenario:
        return None
    cur.execute('SELECT * FROM public.price_groups WHERE scenario_id = %s;', (scenario_id,))
    groups = {row['cost_group']: row for row in cur.fetchall()}
    cur.execute('SELECT cost_group, year, factor FROM public.price_levels WHERE scenario_id = %s;', (scenario_id,))
    levels = {}
    for row in cur.fetchall():
        levels.setdefault(row['cost_group'], {})[int(row['year'])] = float(row['factor'])
    cur.execute('SELECT mode, t_supply, price_eur7kwh FROM public.price_curves WHERE scenario_id = %s ORDER BY t_supply;', (scenario_id,))
    curves = {}
    for row in cur.fetchall():
        curves.setdefault(row['mode'], []).append((float(row['t_supply']), float(row['price_eur7kwh'])))
    cur.execute('SELECT surface, a_eur7m, b_eur7m_dn FROM public.trench_costs WHERE scenario_id = %s;', (scenario_id,))
    trench = {row['surface']: (float(row['a_eur7m'] or 0), float(row['b_eur7m_dn'] or 0)) for row in cur.fetchall()}
    components = {}
    cur.execute("SELECT to_regclass('public.component_costs') IS NOT NULL AS ok;")
    if cur.fetchone()['ok']:
        cur.execute('SELECT * FROM public.component_costs WHERE scenario_id = %s;', (scenario_id,))
        for row in cur.fetchall():
            components[row['component']] = dict(row, **{k: float(row[k] or 0) for k in ('a_eur', 'b_eur', 'maintenance_pct', 'lifetime_a')},
                                                n_exp=float(row['n_exp'] if row['n_exp'] is not None else 1), points=[],
                                                size_min=None if row.get('size_min') is None else float(row['size_min']),
                                                size_max=None if row.get('size_max') is None else float(row['size_max']))
        cur.execute("SELECT to_regclass('public.component_cost_points') IS NOT NULL AS ok;")
        if cur.fetchone()['ok']:
            cur.execute('SELECT component, size, eur_per_unit FROM public.component_cost_points WHERE scenario_id = %s ORDER BY size;', (scenario_id,))
            for row in cur.fetchall():
                if row['component'] in components and row['size'] is not None and row['eur_per_unit'] is not None:
                    components[row['component']]['points'].append((float(row['size']), float(row['eur_per_unit'])))
    overrides = []
    cur.execute("SELECT to_regclass('public.component_cost_overrides') IS NOT NULL AS ok;")
    if cur.fetchone()['ok']:
        cur.execute('SELECT component_name, feature_id, investment_eur, maintenance_pct, lifetime_a FROM public.component_cost_overrides '
                    'WHERE scenario_id = %s ORDER BY id;', (scenario_id,))
        overrides = [{k: (float(v) if k in ('investment_eur', 'maintenance_pct', 'lifetime_a') and v is not None else v) for k, v in row.items()}
                     for row in cur.fetchall()]
    return {'scenario': scenario, 'groups': groups, 'levels': levels, 'curves': curves, 'trench': trench, 'components': components,
            'overrides': overrides}
