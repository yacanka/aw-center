"""Desktop profile actions over the Manager's existing private worker pipe."""
from contextlib import ExitStack, contextmanager
import threading

from scripts.launcher.model import LauncherError
from scripts.launcher.process import OperationCancelled, check_cancelled, operation_control
from .paths import worker_directory
from .transport import WorkerSession


def start_task(action, values, notify, ask):
    """Run outside the Tk thread. Deliver completion after process-tree cleanup."""
    completion = ''

    def event(message):
        nonlocal completion
        kind = message['type']
        if kind == 'input' and message.get('kind') == 'reset':
            answer = action == 'reset' and ask(reset=message['reset']) is True
            session.send({'type': 'reset', 'value': answer})
        elif kind == 'input' and message.get('kind') == 'migration':
            answer = action in ('run', 'repair') and ask(migration=message['migration']) is True
            session.send({'type': 'migration', 'value': answer})
        elif kind == 'input':
            session.send({'type': 'admin', 'value': ask()})
        elif kind == 'done':
            completion = 'Durduruldu.' if message.get('cancelled') else (
                'Tamamlandı.' if message.get('ok') else 'İşlem başarısız.')
        elif kind == 'profile':
            notify('tls', message['paths'])
        elif kind in {'archive-history', 'archive-result'}:
            notify(kind, message['result'])
        else:
            notify(kind, message.get('message', ''))

    session = WorkerSession(event)

    def work():
        try:
            session.run({'profile_action': action, 'values': dict(values)})
        finally:
            notify('done', completion)

    threading.Thread(target=work, name='awcenter-profile-action', daemon=True).start()
    return session


@contextmanager
def profile_locks(home, claims):
    from scripts.launcher.resource_locks import resource_locks
    from .desktop import profile_lock_setup

    # The other profile must not observe the interval between creation and
    # hardening of the shared lock directory/files on a new Windows install.
    with ExitStack() as leases:
        with profile_lock_setup(home):
            leases.enter_context(resource_locks(home, claims))
        yield


def execute_profile(request, emit, ask, stop):
    from scripts.launcher.installation_profiles import installation_home
    from scripts.launcher.resource_locks import path_claims
    from . import archive
    from .operations import _system_failure

    def notify(kind, text):
        check_cancelled()
        emit({'type': 'status' if kind == 'phase' else kind, 'message': text})

    try:
        action = request['profile_action']
        values = dict(request['values'])
        source = worker_directory()
        values['source_root'] = str(source)
        profile = values['profile']
        if profile not in {'dev', 'prod'}:
            raise LauncherError('Geçersiz çalışma profili.')
        archive_action = action in archive.ARCHIVE_ACTIONS
        if archive_action:
            execute = archive.execute
        elif action in {'check', 'install'}:
            from .profile_resources import execute
        elif action in {'run', 'build', 'tls', 'repair', 'reset'}:
            from .profile_runtime import execute
        else:
            raise LauncherError('Geçersiz Manager işlemi.')
        claims = path_claims(source, write=action in {'install', 'build', 'reset'})
        claims.update({'runtime': action == 'install',
                       'profile:' + profile: action != 'check' and not archive_action})
        with operation_control(stop, hide_server_window=True), profile_locks(installation_home(), claims):
            check_cancelled()
            if archive_action:
                result = execute(action, source, values, notify)
                event = 'archive-history' if action == 'archive-history' else 'archive-result'
                emit({'type': event, 'result': result})
            else:
                result = execute(action, values, notify, ask)
                if action == 'tls' and result:
                    emit({'type': 'profile', 'paths': result})
    except OperationCancelled:
        emit({'type': 'done', 'ok': True, 'cancelled': True})
        return
    except Exception as error:
        if isinstance(error, LauncherError):
            reason = str(error)
        elif isinstance(error, OSError):
            reason = _system_failure(error)[1]
        else:
            reason = f'Manager işlemi tamamlanamadı ({type(error).__name__}).'
        emit({'type': 'error', 'message': reason})
        emit({'type': 'done', 'ok': False})
        return
    emit({'type': 'done', 'ok': True})
