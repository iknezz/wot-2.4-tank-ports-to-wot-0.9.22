import argparse
import json
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import test_server


def reply(value):
    sys.stdout.write('@@' + json.dumps(value) + '\n')
    sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--server', default=test_server.DEFAULT_SERVER)
    parser.add_argument('--fixtures', required=True)
    args = parser.parse_args()
    test_server.prepare(os.path.abspath(args.server), os.path.abspath(args.fixtures))
    room = test_server.Room()
    room.worker()
    players = {}
    reply({'port': room.port})
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        command = json.loads(line)
        kind = command.get('cmd')
        if kind == 'quit':
            break
        if kind == 'vehicle':
            reply({'vehicle': test_server.vehicle_of(command['tier'], command.get('tag', test_server.MEDIUM))})
        elif kind == 'join':
            control = type('Control', (), {'name': command['name'], 'vehicle': command['vehicle']})()
            peer = room.player(control, command.get('team'))
            players[command['name']] = peer
            reply({'player_id': peer.id})
        elif kind == 'start':
            start = players[command['name']].expect('battle_start', seconds=15.0)
            reply({'round_id': start['round_id'], 'players': start['players'], 'bots': start['bots'],
                   'bot_lineup': start['bot_lineup'], 'bot_tier_mode': start['bot_tier_mode']})
        elif kind == 'reset':
            with room.state.lock:
                room.state._reset_round()
            reply({'phase': room.state.phase})
        else:
            reply({'error': 'unknown command'})
    room.close()


if __name__ == '__main__':
    main()
