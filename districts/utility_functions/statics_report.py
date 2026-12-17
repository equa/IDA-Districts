"""HTML report of the last statics calculation of the loaded version: overview, pipes, flexible pipes, findings, pads,
fatigue and the parameters with their sources; built from the stored run and result tables, so it can be written at
any time after a calculation."""
import json

from . import statics_db as sdb
from . import statics_result_layers as srl
from . import statics_solve_db as ssd
from .iteration_report import Report, esc, header, table
from .translations import staticsBetaNote, tr_msg


def _summary(run):
    summary = run['summary'] or {}
    return json.loads(summary) if isinstance(summary, str) else summary


def _num(value, decimals=2):
    return None if value is None else round(float(value), decimals)


def flexibleRows(cur, schema):
    cur.execute("""SELECT line_id, model_pipe_id, carrier, system_type, t_max_c, t_source, pressure_bar, p_max_bar, lifetime_a,
            extrapolated, run_length_m, sigma_ax_n7mm2, sigma_max_n7mm2, utilisation, governing_check
        FROM ({}) f ORDER BY utilisation DESC NULLS LAST, line_id, model_pipe_id, carrier;""".format(ssd.flexibleSql(schema)))  # nosec B608
    return [dict(r) for r in cur.fetchall()]


def staticsReport(cur, config):
    schema = config['versionName']
    run = ssd.lastRun(cur, schema)
    if run is None:
        raise ValueError(tr_msg('The version has no statics results yet; calculate them first.'))
    summary = _summary(run)
    state = ssd.resultState(cur, schema)
    findings = ssd.findingRows(cur, schema)
    pipes = ssd.pipeRows(cur, schema)
    rigid = [r for r in pipes if r['kind'] == 'elements']
    flexible = flexibleRows(cur, schema)
    pads = ssd.padRows(cur, schema)
    errors = sum(1 for f in findings if f['severity'] == 'error')
    report = Report(*header(config, tr_msg('Pipe statics – report')))

    worst = next((r for r in rigid if r['utilisation'] is not None), None)
    fatigue = [r['fatigue_utilisation'] for r in rigid if r['fatigue_utilisation'] is not None]
    timing = summary.get('timing') or {}
    overview = [
        [tr_msg('Calculated'), run['run_at'].strftime('%Y-%m-%d %H:%M')],
        [tr_msg('Results'), tr_msg('out of date: the model or the inputs changed since') if state == sdb.STATE_OUT_OF_DATE else tr_msg('current')],
        [tr_msg('Standard'), summary.get('standard', ssd.EN)],
        [tr_msg('Parts'), summary.get('parts')],
        [tr_msg('Pipe rows'), summary.get('members')],
        [tr_msg('Element results'), summary.get('elements')],
        [tr_msg('Findings'), tr_msg('{} errors, {} warnings').format(errors, len(findings) - errors)],
        [tr_msg('Highest utilisation'), '{:.2f} ({})'.format(worst['utilisation'], ssd.ruleLabel(worst['governing_check'])) if worst else ''],
        [tr_msg('Highest fatigue utilisation'), '{:.2f}'.format(max(fatigue)) if fatigue else ''],
        [tr_msg('Expansion pads'), tr_msg('{} pads, {:.1f} m').format(len(pads), sum(p['length_m'] or 0.0 for p in pads))],
        [tr_msg('Calculation time'), '{:.0f} s'.format(timing['total_s']) if timing.get('total_s') is not None else ''],
    ]
    text = ssd.formatReport(summary, [])[0]
    params = summary.get('parameters') or {}
    info = summary.get('assumptions') or {}
    assumptions = ssd.assumptionRows({k: v.get('value') for k, v in params.items()},
                                     {k: v.get('source') for k, v in params.items()}, info.get('simulated'))
    report.section(tr_msg('Overview'), '<p class="note"><b>{}</b></p>'.format(esc(staticsBetaNote())) + table([tr_msg('Assumption'), tr_msg('Value'), tr_msg('Source')], [list(r) for r in assumptions]) +
                   '<p class="note">{}</p>'.format(esc(ssd.overridesText(info.get('section_overrides', 0), info.get('point_overrides', 0)))) +
                   table([tr_msg('Item'), tr_msg('Value')], overview) +
                   ''.join('<p class="note">{}</p>'.format(esc(line)) for line in text.split('\n')))

    ends = summary.get('building_ends') or {}
    if ends.get('held') or ends.get('free'):
        force = ends.get('largest_force')
        rows = [[tr_msg('Line ends at buildings'), tr_msg('{} held, {} free').format(ends.get('held', 0), ends.get('free', 0))],
                [tr_msg('Largest axial force on a held end'),
                 tr_msg('{:.0f} kN (node {}, line {})').format(force['kn'], force['model_node_id'], force['line_id']) if force else '']]
        limit = ends.get('movement_limit') or {}
        html = table([tr_msg('Item'), tr_msg('Value')], rows)
        if ends.get('free_ends'):
            html += table([tr_msg('Node'), tr_msg('Line'), tr_msg('Axial [mm]'), tr_msg('Lateral [mm]'), tr_msg('Limit [mm]'),
                           tr_msg('Source'), tr_msg('Verdict')],
                          [[e['model_node_id'], e['line_id'], _num(e['axial_mm'], 0), _num(e['lateral_mm'], 0), _num(limit.get('value'), 0),
                            limit.get('source') or '',
                            ssd.verdictLabel(e['verdict']) if e['axial_mm'] is not None else tr_msg('movement not calculated')]
                           for e in ends['free_ends']])
        report.section(tr_msg('Line ends at buildings'), html, 3)

    classes = summary.get('project_classes') or {}
    report.section(tr_msg('Project classes (EN 13941-1 Figure 1)'), table(
        [tr_msg('Class'), tr_msg('Lines'), tr_msg('Line ids')],
        [[c, len(v), ', '.join(str(x) for x in v)] for c, v in classes.items()]), 3)

    report.section(tr_msg('Rigid steel pipes'), table(
        [tr_msg('Line'), tr_msg('Pipe row'), tr_msg('Carrier pipe'), tr_msg('Check'), tr_msg('Load step'), tr_msg('Friction case'),
         tr_msg('Utilisation'), tr_msg('Fatigue utilisation'), tr_msg('Cycles'), tr_msg('Cycles from')],
        [[r['line_id'], r['model_pipe_id'], r['carrier'], ssd.ruleLabel(r['governing_check']),
          srl.stepLabel(r['load_step']) if r['load_step'] else '', srl.caseLabel(r['friction_case']) if r['friction_case'] else '',
          _num(r['utilisation']), _num(r['fatigue_utilisation']), _num(r['fatigue_cycles'], 0),
          srl.cyclesSourceLabel(r['fatigue_cycles_source'])] for r in rigid]) +
        '<p class="note">{}</p>'.format(esc(tr_msg('Per pipe row and carrier the element with the highest utilisation over all load steps and friction cases.'))))

    if flexible or (summary.get('flexible') or {}).get('transitions'):
        report.section(tr_msg('Flexible and plastic pipes'), table(
            [tr_msg('Line'), tr_msg('Pipe row'), tr_msg('Carrier pipe'), tr_msg('System type'), tr_msg('Highest temperature [°C]'),
             tr_msg('Temperature from'), tr_msg('Pressure [bar]'), tr_msg('Pressure limit [bar]'), tr_msg('Lifetime [a]'),
             tr_msg('Extrapolated'), tr_msg('Run length [m]'), tr_msg('Axial stress [N/mm²]'), tr_msg('Axial stress limit [N/mm²]'),
             tr_msg('Utilisation'), tr_msg('Check')],
            [[r['line_id'], r['model_pipe_id'], r['carrier'], tr_msg(r['system_type'] or ''), _num(r['t_max_c'], 1),
              srl.valueMaps()['t_source'].get(r['t_source'], r['t_source'] or ''), _num(r['pressure_bar']), _num(r['p_max_bar']),
              _num(r['lifetime_a'], 1), bool(r['extrapolated']), _num(r['run_length_m'], 1), _num(r['sigma_ax_n7mm2'], 0),
              _num(r['sigma_max_n7mm2'], 0), _num(r['utilisation']), ssd.ruleLabel(r['governing_check'])] for r in flexible]), 3)
        transitions = (summary.get('flexible') or {}).get('transitions') or []
        report.section(tr_msg('Transitions to rigid pipes'), table(
            [tr_msg('Node'), tr_msg('Axial [mm]'), tr_msg('Lateral [mm]'), tr_msg('Verdict')],
            [[t['model_node_id'], _num(t['axial_mm'], 0), _num(t['lateral_mm'], 0),
              ssd.verdictLabel(t['verdict']) if t['axial_mm'] is not None else tr_msg('movement not calculated')] for t in transitions]), 3)

    report.section(tr_msg('Findings'), table(
        [tr_msg('Severity'), tr_msg('Rule'), tr_msg('Line'), tr_msg('Node'), tr_msg('Text')],
        [[ssd.severityLabel(f['severity']), ssd.ruleLabel(f['rule']), f['line_id'], f['model_node_id'], f['text'] or ''] for f in findings]))

    sums = ssd.padSums(pads)
    report.section(tr_msg('Expansion pads'), table(
        [tr_msg('Line'), tr_msg('Pipe row'), tr_msg('Start (m)'), tr_msg('Length (m)'), tr_msg('Thickness (mm)'), tr_msg('Movement (mm)')],
        [[p['line_id'], p['model_pipe_id'], _num(p['start_m'], 1), _num(p['length_m'], 1), _num(p['thickness_mm'], 0),
          _num(p['movement_mm'], 1)] for p in pads]) +
        ('<p class="note">{}</p>'.format(esc(tr_msg('Pad lengths: {}').format(', '.join('{:.0f} mm: {:.1f} m'.format(t, length) for t, length in sums))))
         if sums else ''), 3)

    if summary.get('fatigue'):
        report.section(tr_msg('Fatigue (B1)'), '<pre>{}</pre>'.format(esc('\n'.join(ssd.fatigueReport(summary['fatigue'])).strip())), 3)

    problems = [[tr_msg('skipped'), s['line_id'], s['reason']] for s in summary.get('skipped_lines') or []]
    problems += [[tr_msg('not converged'), ', '.join(str(m) for m in p['members'][:10]), p['message']] for p in summary.get('not_converged') or []]
    if problems:
        report.section(tr_msg('Lines not calculated'), table([tr_msg('Reason'), tr_msg('Lines / pipe rows'), tr_msg('Message')], problems), 3)

    report.section(tr_msg('Parameters'), table(
        [tr_msg('Parameter'), tr_msg('Value'), tr_msg('Source')],
        [[sdb.parameterLabel(k), sdb.parameterValueText(k, v['value']), v['source'] or ''] for k, v in (summary.get('parameters') or {}).items()]), 3)
    return report
