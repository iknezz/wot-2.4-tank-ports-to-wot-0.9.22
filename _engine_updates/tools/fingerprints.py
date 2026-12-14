import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests'))

import host


def targets(loaded):
    diagnostics = loaded['worker_diagnostics']
    inputs = loaded['native_input_diagnostics']
    query = loaded['native_engine_query'].EngineQuery
    sensor = loaded['destructibles_sensor']
    runtime = loaded['bot_runtime'].BotRuntime
    battle = loaded['battle_runtime'].BattleRuntime.__dict__
    batch = loaded['support_queries'].SupportQueries.__dict__
    return (
        ('observed', diagnostics.observed), ('timed', diagnostics.timed),
        ('detailed_observed', diagnostics.detailed_observed), ('current', diagnostics.current),
        ('count', diagnostics.count), ('observed_call', diagnostics.observed_call),
        ('observed_ray', diagnostics.observed_ray),
        ('begin_frame', diagnostics.WorkerCombatDiagnostics.__dict__['begin_frame']),
        ('detailed_enabled', inputs.detailed_enabled),
        ('query_init', query.__dict__['__init__']), ('query_ray', query.__dict__['_ray']),
        ('query_live', query.__dict__['_live']), ('query_remember', query.__dict__['_remember']),
        ('spatial_revision', sensor._spatial_revision_1513),
        ('planning_detail_tier', runtime.__dict__['_planning_detail_tier']),
        ('detail_tier', runtime.__dict__['_detail_tier']),
        ('lane_budget', runtime.__dict__['_supplemental_shot_lane_budget']),
        ('ground_y', battle['_suspension_ground_y']), ('ground_y_impl', battle['_suspension_ground_y_impl']),
        ('collide_down', battle['_collide_down']), ('stack_ground_hit', battle['_stack_ground_hit']),
        ('stack_ground_hit_impl', battle['_stack_ground_hit_impl']), ('support_get', batch['get']),
        ('support_call', batch['call']), ('support_count', batch['count']))


def main(argv):
    host.setup(host.client_root(argv))
    loaded, failed = host.import_client(('worker_diagnostics', 'native_input_diagnostics', 'native_engine_query',
                                         'destructibles_sensor', 'bot_runtime', 'battle_runtime', 'support_queries'))
    if failed:
        raise SystemExit('could not import: %s' % failed)
    module = host.addon({})
    rows = [(name, module.fingerprint(function)) for name, function in targets(loaded)]
    differing = [name for name, value in rows if module.EXPECTED.get(name) != value]
    for name, value in rows:
        print("    '%s': '%s'," % (name, value))
    print('%d of %d differ from the table in the add-on%s'
          % (len(differing), len(rows), ': ' + ', '.join(differing) if differing else ''))
    return 1 if differing else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
