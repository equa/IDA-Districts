# coding=utf-8
"""Plant concepts (OpenSpec change plant-concepts): storage, validation of a concept (missing plant, template with
another connection layout), the templates offered, the mapped parameters and the replace dict (no database)."""
from types import SimpleNamespace  # noqa: F401

from districts.utility_functions.plant_concepts import (
    conceptFeature, conceptProblems, conceptReplaceDict, copiedConcept, fittingTemplates, loadConcepts, newConcept,
    offeredParameters, saveConcepts,
)


def test_storage_round_trip(tmp_path):
    config = {'pathProjects': str(tmp_path) + '\\', 'projectName': 'p', 'versionName': 'v1'}
    assert loadConcepts(config) == []
    concept = newConcept('Air heat pump', 'instead of the boiler')
    concept['features'].append(conceptFeature(3, 5, {'HP.QRat': 800000}))
    saveConcepts(config, [concept])
    loaded = loadConcepts(config)
    assert loaded == [{'name': 'Air heat pump', 'description': 'instead of the boiler', 'checked': True,
                       'features': [{'type': 'energy_plant', 'id': 3, 'template': 5, 'parameters': {'HP.QRat': 800000.0}}]}]
    assert copiedConcept(loaded[0], {'Air heat pump', 'Air heat pump (2)'})['name'] == 'Air heat pump (3)'


def test_problems_of_a_concept():
    """spec: a deleted plant makes the concept invalid; a template without a connection of the plant is refused"""
    layouts = {1: [(6, 1), (6, 2)], 2: [(6, 1), (6, 2), (6, 3)], 3: [(6, 1)]}
    plant_layouts = {3: [(6, 1), (6, 2)]}
    concept = newConcept('c')
    concept['features'] = [conceptFeature(3, 2)]
    assert conceptProblems(concept, {3}, plant_layouts, layouts) == []
    concept['features'] = [conceptFeature(3, 3)]
    assert conceptProblems(concept, {3}, plant_layouts, layouts) == [('layout', 3, [(6, 2)])]
    concept['features'] = [conceptFeature(4, 2)]
    assert conceptProblems(concept, {3}, plant_layouts, layouts) == [('missing_plant', 4, None)]
    concept['features'] = [conceptFeature(3, 9)]
    assert conceptProblems(concept, {3}, plant_layouts, layouts) == [('missing_template', 3, 9)]
    fits, reasons = fittingTemplates([(6, 1), (6, 2)], layouts)
    assert set(fits) == {1, 2} and reasons == {3: [(6, 2)]}


def test_offered_parameters_and_replace_dict():
    template = {'HP_B2B_substation': {'Q_cond_1': 10500.0, 'nUnits': 1.0, '@model': 'X'}, 'tank': {'VOL': 2.0}}
    mappings = [('hp_b2b_substation', 'Q_COND_1'), ('tank', 'height'), ('boiler', 'QMax')]
    assert offeredParameters(template, mappings) == [('HP_B2B_substation', 'Q_cond_1', 10500.0)]
    feature = conceptFeature(3, 2, {'HP_B2B_substation.Q_cond_1': 20000})
    assert conceptReplaceDict(feature) == {':FEATURE': {'HP_B2B_substation': {'Q_cond_1': 20000.0}}}


def test_deviation_check():
    """spec: a heat pump 3 K below the base supply temperature in 8 % of the hours is flagged; the start-up is skipped"""
    import numpy as np
    from districts.utility_functions.plant_concepts import deviation
    n = 100
    base = ({1: np.full(n, 70.0)}, np.full(n, 1000.0))
    low = np.full(n, 70.0)
    low[:8] = 67.0
    result = deviation(base, ({1: low}, np.full(n, 1000.0)))
    assert result['hours_pct'] == 8.0 and result['heat_pct'] == 0.0 and result['flag']
    startup = np.zeros(n, dtype=bool)
    startup[:8] = True
    assert not deviation(base, ({1: low}, np.full(n, 1000.0)), startup_mask=startup)['flag']
    less = deviation(base, ({1: np.full(n, 70.0)}, np.full(n, 970.0)))
    assert round(less['heat_pct'], 6) == 3.0 and less['flag']
    assert not deviation(base, ({1: low}, np.full(n, 1000.0)), thresholds={'hours_pct': 10})['flag']
    # a supply without flow: its temperature is not the plant's, so it does not count
    flows = {1: np.full(n, 50.0), 2: np.full(n, 0.004)}
    two = ({1: np.full(n, 70.0), 2: np.full(n, 10.0)}, np.full(n, 1000.0))
    assert not deviation(two, ({1: np.full(n, 70.0), 2: np.full(n, 0.1)}, np.full(n, 1000.0)), flows=flows)['flag']
    assert deviation(two, ({1: low, 2: np.full(n, 10.0)}, np.full(n, 1000.0)), flows=flows)['hours_pct'] == 8.0


def test_outputs_of_a_standalone_run():
    import numpy as np
    from districts.utility_functions.plant_concepts import plantDelivery, plantEnergy, runList
    data = np.array([[0, 2.0, -2.0, 70, 40, 500, 100], [1, 1.0, -1.0, 72, 41, 400, 50]])
    columns = {'time': 0, 'mdot_1': 1, 'mdot_2': 2, 'temp_1': 3, 'temp_2': 4, 'e1': 5, 'e2': 6}
    energy = plantEnergy((columns, data), [({'carrier': 'electricity'}, 'E1'), ({'carrier': 'electricity'}, 'E2'),
                                           ({'carrier': 'delivered'}, 'E3')])
    assert list(energy) == ['electricity'] and list(energy['electricity'][1]) == [600, 450]
    hours, supply, heat = plantDelivery((columns, data), [{'conn_seq': 1, 'type': 1}, {'conn_seq': 2, 'type': 2}])
    assert list(supply[1]) == [70, 72] and heat[0] == 4186.0 * (2 * 70 - 2 * 40)
    concepts = [newConcept('a'), dict(newConcept('b'), checked=False), newConcept('c')]
    assert runList(concepts, [1, 2]) == [(1, 1), (1, 2), (3, 1), (3, 2)]


def test_concepts_crossed_with_the_variants():
    """spec: the heat pump wins the base variant, the boiler at + 30 % electricity price: one flip, win shares below 100 %"""
    from districts.utility_functions.plant_concepts import conceptStatistics
    npvs = {'base': [100.0, 105.0, 95.0], 'heat pump': [90.0, 112.0, 85.0], 'boiler': [101.0, 103.0, 99.0]}
    stats = conceptStatistics(npvs, ['base', '+30 % electricity', '-30 % electricity'])
    rows = {r['name']: r for r in stats['rows']}
    assert stats['flips'] == [('+30 % electricity', 'boiler', 'heat pump')]
    assert round(rows['heat pump']['wins_pct'], 3) == 66.667 and round(rows['boiler']['wins_pct'], 3) == 33.333
    assert rows['heat pump']['median'] == 90.0 and rows['base']['wins_pct'] == 0.0


def test_concept_only_mark():
    """spec: a template picked only by a concept is marked; the mark goes once a plant uses it"""
    from districts.utility_functions.plant_concepts import markConceptOnly
    data: dict = {'entries': [{'feature': 'energy_plant', 'template': '5_hp'}, {'feature': 'energy_plant', 'template': '1_boiler', 'concept_only': True},
                        {'feature': 'customer', 'template': '5_hp'}]}
    markConceptOnly(data, {'5_hp', '1_boiler'}, {'1_boiler'})
    assert [e.get('concept_only') for e in data['entries']] == [True, None, None]


def test_energy_and_components_swapped_for_a_concept():
    """the replaced plant's energy comes from the concept's run, interpolated to the steps; its components from the
    concept template with the concept's parameters over the mapped ones; other features keep theirs"""
    import datetime
    import numpy as np
    from districts.utility_functions.component_costs import conceptFeatures
    from districts.utility_functions.network_economics import conceptSeries
    times = [datetime.datetime(2026, 1, 1, h) for h in range(3)]
    series = {('energy_plant', 3, 'fuel'): np.array([5.0, 5.0, 5.0]), ('energy_plant', 4, 'fuel'): np.array([1.0, 1.0, 1.0]),
              ('customer', 7, 'electricity'): np.array([2.0, 2.0, 2.0])}
    swapped = conceptSeries(series, {3: {'electricity': ([0.0, 2.0], [100.0, 300.0])}}, times)
    assert set(swapped) == {('energy_plant', 3, 'electricity'), ('energy_plant', 4, 'fuel'), ('customer', 7, 'electricity')}
    assert list(swapped[('energy_plant', 3, 'electricity')]) == [100.0, 200.0, 300.0]
    assert conceptSeries(series, None, times) is series
    features = {('energy_plant', '1_boiler'): [3, 4], ('customer', '1_sub'): [7]}
    mapped = {'energy_plant': {3: {'HP': {'QRat': 1.0, 'X': 2.0}}}, 'customer': {}}
    moved, merged = conceptFeatures(features, mapped, {3: {'template': '5_hp', 'parameters': {'HP': {'QRat': 9.0}}}})
    assert moved == {('energy_plant', '1_boiler'): [4], ('customer', '1_sub'): [7], ('energy_plant', '5_hp'): [3]}
    assert merged['energy_plant'][3] == {'HP': {'QRat': 9.0, 'X': 2.0}} and mapped['energy_plant'][3]['HP']['QRat'] == 1.0


def concept_analysis():
    variants = [{'name': 'base', 'result': {'concepts': {'base design': 100.0, 'hp': 90.0}}},
                {'name': 'el +', 'result': {'concepts': {'base design': 105.0, 'hp': 112.0}}},
                {'name': 'el -', 'result': {}}]
    return {'variants': variants, 'concepts': [{'name': 'hp', 'features': [{'id': 3, 'template': 5}],
                                                'check': {'hours_pct': 8.0, 'heat_pct': 0.5, 'flag': True}}],
            'concept_validations': [{'concept': 'hp', 'variant': 'base', 'version': 'v1_v1', 'npv_estimate': 90.0, 'npv_simulated': 93.0,
                                     'error_eur': 3.0, 'error_pct': 3.333}]}


def test_analysis_report_and_validation_of_concepts():
    from districts.utility_functions.iteration_report import conceptSection
    from districts.utility_functions.plant_concepts import analysisConcepts, conceptValidation
    stats, info = analysisConcepts(concept_analysis())
    assert stats['flips'] == [('el +', 'base design', 'hp')] and info['hp']['check']['flag']
    assert analysisConcepts({'variants': concept_analysis()['variants']}) is None  # an analysis without concepts

    class Report:
        def __init__(self):
            self.sections = []

        def section(self, title, html='', level=2):
            self.sections.append((title, html))
    report = Report()
    conceptSection(report, concept_analysis())
    title, html = report.sections[0]
    assert 'hp' in html and 'v1_v1' in html and 'el +' in html
    check = conceptValidation('hp', concept_analysis()['variants'][0], {'npv': 93.0}, 'v1_v1')
    assert check['error_eur'] == 3.0 and round(check['error_pct'], 3) == 3.333
