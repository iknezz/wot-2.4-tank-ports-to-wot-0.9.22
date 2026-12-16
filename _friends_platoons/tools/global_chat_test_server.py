import argparse
import importlib.util
import json
import os
import socketserver
import sys
import threading
import types

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
EXTENSION = os.path.join(os.path.dirname(HERE), 'server', 'ported_ext_friends_platoons.py')
GLOBAL_METHODS = ('on_global_chat', 'on_global_chat_history')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def reply(value):
    sys.stdout.write('@@' + json.dumps(value) + '\n')
    sys.stdout.flush()


class State(object):

    def __init__(self):
        self.lock = threading.RLock()
        self.phase = 'waiting'
        self.players = {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--stock', action='store_true')
    args = parser.parse_args()
    extension = load('ported_ext_friends_platoons', EXTENSION)
    if args.stock:
        for name in GLOBAL_METHODS:
            delattr(extension.Service, name)
    tables = types.SimpleNamespace(credit_coefficients=types.SimpleNamespace(VEHICLE_TIERS={}))
    service = extension.Service(tables)
    state = State()

    class Handler(socketserver.BaseRequestHandler):

        def handle(self):
            hello = extension.peek_hello(self.request)
            if hello is not None:
                service.serve(self, hello)

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    server = Server(('127.0.0.1', args.port), Handler)
    server.game_server = types.SimpleNamespace(state=state)
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
    thread.start()
    reply({'port': server.server_address[1], 'global_chat': hasattr(extension.Service, 'on_global_chat')})
    for line in sys.stdin:
        command = json.loads(line) if line.strip() else {}
        if command.get('cmd') == 'quit':
            break
        if command.get('cmd') == 'rows':
            with state.lock:
                reply({'rows': list(getattr(service, 'global_chat', None) or [])})
    with state.lock:
        for link in list(service.links.values()):
            service.drop(link)
    server.shutdown()
    server.server_close()
    reply({'closed': True})


if __name__ == '__main__':
    main()
