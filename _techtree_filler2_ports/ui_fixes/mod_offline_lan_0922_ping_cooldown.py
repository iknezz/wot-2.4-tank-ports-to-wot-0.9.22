import math
import sys

TAG = '[Ping Cooldown] '
COOLDOWN_SECONDS = 10.0
REFUSAL_CODE = 'cooldown'
RUNTIME_MODULE = 'gui.mods.offline_lan_0922.battle_runtime'
MARK = '_ping_cooldown_hook'
_state = {'installed': False, 'ready_at': 0.0, 'refused': None, 'reported': False}


def log(text):
    try:
        sys.stdout.write(TAG + text + '\n')
    except Exception:
        pass


def _now():
    import BigWorld
    return BigWorld.time()


def remaining(now):
    left = _state['ready_at'] - now
    if _state['ready_at'] <= 0.0:
        left = COOLDOWN_SECONDS
    return int(max(1, min(COOLDOWN_SECONDS, math.ceil(left))))


def _hooked(function):
    return getattr(function, MARK, False)


def _mark(function):
    setattr(function, MARK, True)
    return function


def hook_runtime(runtime_class):
    original = runtime_class.__dict__['on_team_command_ack']
    if _hooked(original):
        return

    def on_team_command_ack(self, message):
        refused = None
        try:
            if message.get('accepted') is False and message.get('code') == REFUSAL_CODE:
                refused = remaining(_now())
        except Exception:
            refused = None
        _state['refused'] = refused
        try:
            result = original(self, message)
        finally:
            _state['refused'] = None
        try:
            if result and message.get('accepted') is True and message.get('recipient_bot_ids'):
                _state['ready_at'] = _now() + COOLDOWN_SECONDS
        except Exception:
            pass
        return result
    runtime_class.on_team_command_ack = _mark(on_team_command_ack)
    if not _state['reported']:
        _state['reported'] = True
        log('command refusals now show their cooldown')


def hook_radio(radio, cooldown_error_id):
    adapter = radio.BattleRadioAdapter
    original_init = adapter.__dict__['__init__']
    original_publish = adapter.__dict__['_publish_response']
    if _hooked(original_init):
        return

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        _state['ready_at'] = 0.0
        try:
            module = sys.modules.get(RUNTIME_MODULE)
            if module is not None:
                hook_runtime(module.BattleRuntime)
        except Exception as error:
            log('cooldown reason not available: %s' % error)

    def _publish_response(self, request_id, accepted):
        if accepted or _state['refused'] is None:
            return original_publish(self, request_id, accepted)
        self._publish_action(radio.RESPONSE_FAILURE_ACTION_ID, request_id,
                             radio._message_args(int32_arg=cooldown_error_id))
    adapter.__init__ = _mark(__init__)
    adapter._publish_response = _mark(_publish_response)


def hook_error(error_class):
    original = error_class.__dict__['__init__']
    if _hooked(original):
        return

    def __init__(self, command):
        original(self, command)
        if _state['refused'] is not None:
            self._coolDown = _state['refused']
    error_class.__init__ = _mark(__init__)


def install():
    if _state['installed']:
        return
    from messenger_common_chat2 import MESSENGER_ERRORS
    from messenger.proto.bw_chat2 import errors
    from gui.mods.offline_lan_0922 import tactical_radio
    hook_error(errors._BattleCommandCoolDownError)
    hook_radio(tactical_radio, MESSENGER_ERRORS.IN_COOLDOWN)
    _state['installed'] = True
    log('battle command cooldown messages are active')


def init():
    try:
        install()
    except Exception as error:
        log('not active: %s' % error)


def fini():
    pass
