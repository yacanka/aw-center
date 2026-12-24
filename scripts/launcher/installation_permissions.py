"""Owner-only installation storage without localized ACL command parsing."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import stat

from .model import LauncherError
from .windows_security import AccessAce, AclSize, FileInformation, dword, permission_apis, pointer, volume_api


_maintenance_scope = ContextVar('maintenance_acl_scope', default=None)


@contextmanager
def repair_profile_permissions(home, profile, progress):
    """Only checks reached by this profile's offline repair may fix inheritance."""
    backups = home / 'backups'
    roots = (home / 'config', backups / profile, home / 'recovery' / profile)
    token = _maintenance_scope.set((home, backups, roots, progress))
    try:
        yield
    finally:
        _maintenance_scope.reset(token)


PERMISSION_CHECK_LABELS = {
    'media_foreign': 'Özel dosya alanında başka bir hesaba veya gruba erişim verilmiş',
    'media_unsupported': 'Özel dosya alanında desteklenmeyen bir izin türü bulundu',
    'path_open': 'Dosya / klasör izin denetimi için açılamadı',
    'path_information': 'Dosya / klasör türünü okuma',
    'path_reparse': 'Bağlantı / reparse noktası kurulum alanı olarak kullanılamaz',
    'path_links': 'Birden fazla hard link içeren dosyanın izinleri otomatik değiştirilemez',
    'path_type_changed': 'İzin kontrolü sırasında dosya / klasör türü değişti',
    'directory_type': 'Kurulum klasörü gereken yerde normal bir klasör bulunamadı',
    'path_scope': 'Klasör yönetilen kurulum alanının dışında',
    'path_identity': 'Açılan dosya / klasör beklenen kurulum yoluyla eşleşmiyor',
    'token_open': 'Windows işlem kimliğini açma', 'token_read': 'Windows işlem kimliğini okuma',
    'sid_read': 'Windows kullanıcı kimliğini okuma', 'acl_build': 'Özel izin tanımını oluşturma',
    'acl_apply': 'Özel erişim izinlerini uygulama', 'acl_read': 'Mevcut erişim izinlerini okuma',
    'owner_mismatch': 'Dosya / klasör sahibi mevcut kullanıcıyla eşleşmiyor',
    'acl_control': 'İzin kalıtım bilgisini okuma', 'acl_inheritance': 'Üst klasörden gelen izinler yalıtılmamış',
    'acl_recovery_unsafe': 'Yapılandırma dosyasındaki erişim kayıtları otomatik düzeltmeye uygun değil',
    'configuration_file_type': 'Normal bir yapılandırma dosyası bekleniyor',
    'acl_information': 'Erişim listesi bilgisini okuma', 'acl_entries': 'Yalnız mevcut kullanıcıya ait tek izin kaydı bekleniyor',
    'ace_read': 'Erişim kaydını okuma', 'ace_permissions': 'Erişim kapsamı kullanıcıya özel değil',
    'ace_owner': 'Erişim kaydının sahibi mevcut kullanıcıyla eşleşmiyor',
}


class PermissionCheckError(LauncherError):
    """An allowlisted check identifier and optional numeric Windows API error."""

    def __init__(self, permission_code, *, winerror=None):
        self.permission_code = permission_code if permission_code in PERMISSION_CHECK_LABELS else 'permission_failed'
        self.code = 'storage_' + self.permission_code
        self.winerror = winerror if type(winerror) is int and winerror > 0 else None
        label = PERMISSION_CHECK_LABELS.get(self.permission_code, 'Sahiplik veya erişim izinleri doğrulanamadı')
        message = 'Özel kurulum alanı izin kontrolü: ' + label + '.'
        if self.winerror is not None:
            message += f' WinError: {self.winerror}.'
        self.remedy = ('Kurulumu oluşturan Windows hesabıyla açın. %LOCALAPPDATA%\\AWCenter sahiplik ve yalnız kullanıcıya açık izinlerini BT ile kontrol edin; mevcut profil veya veritabanını silmeyin.'
                       if self.permission_code in {'owner_mismatch', 'ace_owner'} else
                       'Kendi Windows hesabınızla açın. %LOCALAPPDATA%\\AWCenter erişimini, izin politikasını ve güvenlik yazılımının engellemesini BT ile kontrol edin; rapordaki izin ve sistem kodunu kullanın.')
        super().__init__(message)


def require_unlinked(path: Path) -> None:
    """Reject links and Windows reparse points in every existing ancestor."""
    path = Path(os.path.abspath(path))
    for ancestor in (*reversed(path.parents), path):
        try:
            information = ancestor.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(information.st_mode) or getattr(information, 'st_file_attributes', 0) & 0x400:
            raise LauncherError('Installation paths must not contain symlinks or reparse points')


def require_local_ntfs(path: Path) -> None:
    """USB is transport media; mutable application state stays on local NTFS."""
    require_unlinked(path)
    if os.name != 'nt':
        return
    path = Path(path).absolute()
    for key in ('OneDrive', 'OneDriveCommercial', 'OneDriveConsumer'):
        if os.environ.get(key) and path.is_relative_to(Path(os.environ[key]).absolute()):
            raise LauncherError('Çalışma dizini OneDrive dışında yerel NTFS üzerinde olmalı.')
    existing = path
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    kernel = volume_api()
    volume, filesystem = ctypes.create_unicode_buffer(32768), ctypes.create_unicode_buffer(256)
    valid = kernel.GetVolumePathNameW(str(existing), volume, len(volume))
    valid = valid and kernel.GetDriveTypeW(volume.value) == 3
    valid = valid and kernel.GetVolumeInformationW(volume.value, None, 0, None, None, None, filesystem, len(filesystem))
    if not valid or filesystem.value.upper() != 'NTFS':
        raise LauncherError('Kurulum klasörünü USB/ağ sürücüsünden yerel NTFS diske kopyalayın.')


def secure_path(path: Path, *, file_descriptor: int | None = None) -> None:
    """Set exactly current-owner access on a newly created file or directory."""
    require_unlinked(path)
    if os.name == 'nt':
        _windows_permissions(path, apply=True, file_descriptor=file_descriptor)
    else:
        if file_descriptor is not None and not os.path.samestat(os.fstat(file_descriptor), path.stat()):
            raise PermissionCheckError('path_identity')
        if path.stat().st_uid != os.getuid():
            raise LauncherError('Installation storage belongs to a different user')
        path.chmod(0o700 if path.is_dir() else 0o600)
    require_private(path)


def uses_windows_data_permissions(profile_name: str | None) -> bool:
    """Only Local live data uses Windows access directly. Manager-owned copies stay private."""
    return os.name == 'nt' and profile_name == 'dev'


def create_database_file(path: Path, profile_name: str | None) -> None:
    """Create a new live database without changing an existing file or its permissions."""
    require_unlinked(path)
    path.touch(mode=0o600, exist_ok=False)
    if not uses_windows_data_permissions(profile_name):
        secure_path(path)


def require_private(path: Path) -> None:
    """Verify existing storage without silently repairing unsafe permissions."""
    require_unlinked(path)
    if os.name == 'nt':
        scope = _maintenance_scope.get()
        if scope:
            home, backups, roots, progress = scope
            if path in (home, backups) or any(path.is_relative_to(root) for root in roots):
                ensure_maintenance_private(path, progress)
                return
        _windows_permissions(path, apply=False)
        return
    information = path.stat()
    if information.st_uid != os.getuid() or information.st_mode & 0o077:
        raise LauncherError('Installation storage must be owned by and accessible only to the current user')
    if not (stat.S_ISREG(information.st_mode) or stat.S_ISDIR(information.st_mode)):
        raise LauncherError('Installation storage must be a regular file or directory')


def require_private_media_entry(path: Path, *, root=False) -> None:
    """Read live media ACLs without changing them. Only children may inherit."""
    if os.name != 'nt':
        require_private(path)
        information = path.stat()
        if stat.S_ISREG(information.st_mode) and information.st_nlink != 1:
            raise PermissionCheckError('path_links')
        return
    require_unlinked(path)
    acl = _WindowsAcl(configuration_file=False, maintenance=False, live_media=True)
    with acl.open(path, apply=False, repair_inheritance=False, file_descriptor=None) as information:
        acl.require_single_target(path, information)
        dacl, protected = acl.read_acl()
        if acl.ace_count(dacl) > 1:
            acl.verify_media_grants(dacl, protected, root=root)
        else:
            acl.verify_private(dacl, protected, media_entry=not root)


def ensure_maintenance_private(path, progress, *, include_path=True):
    """Verify first; request WRITE_DAC only for an inherited Windows ACL."""
    require_unlinked(path)
    if os.name != 'nt':
        require_private(path)
        return
    try:
        try:
            _windows_permissions(path, apply=False)
            return
        except PermissionCheckError as error:
            if error.permission_code != 'acl_inheritance':
                raise
        if _windows_permissions(path, apply=False, repair_inheritance=True, maintenance=True):
            progress('Devralınan izinler kullanıcıya özel olarak düzenlendi.' + (f' {path}' if include_path else ''))
    except PermissionCheckError as error:
        if not include_path:
            raise
        raise LauncherError(f'{error} Dosya veya klasör: {path}') from None


def prepare_private(path: Path, *, file_descriptor: int | None = None) -> bool:
    """Tighten current-user inherited ACLs on managed directories/inert locks only.

    Use prepare_private_configuration for explicitly managed configuration files.
    Protected unexpected ACLs and ownership/API failures remain terminal.
    Returns whether Windows inheritance was repaired; POSIX checks stay strict.
    """
    require_unlinked(path)
    if os.name == 'nt':
        return _windows_permissions(path, apply=False, repair_inheritance=True,
                                    file_descriptor=file_descriptor)
    if file_descriptor is not None and not os.path.samestat(os.fstat(file_descriptor), path.stat()):
        raise PermissionCheckError('path_identity')
    require_private(path)
    return False


def prepare_private_configuration(path: Path) -> bool:
    """Recover inheritance on an existing, explicitly selected managed file."""
    if os.name != 'nt':
        return False
    require_unlinked(path)
    try:
        information = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(information.st_mode):
        raise PermissionCheckError('configuration_file_type')
    return _windows_permissions(path, apply=False, repair_inheritance=True, configuration_file=True)


def _require_windows_handle_path(kernel, handle, path: Path) -> None:
    """Reject ancestor-junction substitution, allowing normal DOS long names."""
    actual, expected = ctypes.create_unicode_buffer(32768), ctypes.create_unicode_buffer(32768)
    actual_length = kernel.GetFinalPathNameByHandleW(handle, actual, len(actual), 0)
    expected_length = kernel.GetLongPathNameW(str(Path(os.path.abspath(path))), expected, len(expected))
    if not actual_length or not expected_length:
        raise PermissionCheckError('path_identity', winerror=ctypes.get_last_error())
    if actual_length >= len(actual) or expected_length >= len(expected):
        raise PermissionCheckError('path_identity')

    def normalized(value):
        if value.startswith('\\\\?\\UNC\\'):
            value = '\\\\' + value[8:]
        elif value.startswith('\\\\?\\'):
            value = value[4:]
        return os.path.normcase(os.path.normpath(value))

    if normalized(actual.value) != normalized(expected.value):
        raise PermissionCheckError('path_identity')


def _checked(value, code, *, api=True):
    if not value:
        raise PermissionCheckError(code, winerror=ctypes.get_last_error() if api else None)


class _WindowsAcl:
    """Own one token, one file handle and their native buffers for a single permission check."""

    def __init__(self, *, configuration_file, maintenance, live_media=False):
        self.advapi, self.kernel = permission_apis(check_well_known_sids=configuration_file or maintenance or live_media)
        self.configuration_file = configuration_file
        self.maintenance = maintenance
        self.token = wintypes.HANDLE()
        self.handle = None
        self.owned = []

    @contextmanager
    def open(self, path, *, apply, repair_inheritance, file_descriptor):
        try:
            self._load_identity()
            yield self._open_file(path, apply, repair_inheritance, file_descriptor)
        finally:
            for allocation in reversed(self.owned):
                self.kernel.LocalFree(allocation)
            if self.handle not in (None, pointer(-1).value):
                self.kernel.CloseHandle(self.handle)
            if self.token:
                self.kernel.CloseHandle(self.token)

    def _load_identity(self):
        # user_sid points into token_buffer and must remain valid until the final ACL read.
        _checked(self.advapi.OpenProcessToken(self.kernel.GetCurrentProcess(), 0x0008, ctypes.byref(self.token)), 'token_open')
        size = dword()
        self.advapi.GetTokenInformation(self.token, 1, None, 0, ctypes.byref(size))
        self.token_buffer = ctypes.create_string_buffer(size.value)
        _checked(self.advapi.GetTokenInformation(self.token, 1, self.token_buffer, size, ctypes.byref(size)), 'token_read')
        self.user_sid = ctypes.cast(self.token_buffer, ctypes.POINTER(pointer))[0]
        self.sid_text = wintypes.LPWSTR()
        _checked(self.advapi.ConvertSidToStringSidW(self.user_sid, ctypes.byref(self.sid_text)), 'sid_read')
        self.owned.append(ctypes.cast(self.sid_text, pointer))

    def _open_file(self, path, apply, repair_inheritance, file_descriptor):
        self.directory = path.is_dir()
        # MAXIMUM_ALLOWED on directories prevents SetSecurityInfo propagating
        # ACL changes to existing children. Files have no children and use exact
        # rights so open lock streams need not share DELETE access.
        # https://learn.microsoft.com/windows/win32/api/aclapi/nf-aclapi-setsecurityinfo
        access = 0x20000 | (0x40000 if apply or repair_inheritance else 0) | (0x80000 if apply else 0)
        if self.directory and (apply or repair_inheritance):
            access = 0x02000000
        self.handle = self.kernel.CreateFileW(str(path), access, 7, None, 3, 0x02200000, None)
        _checked(self.handle not in (None, pointer(-1).value), 'path_open')
        file_information = FileInformation()
        _checked(self.kernel.GetFileInformationByHandle(self.handle, ctypes.byref(file_information)), 'path_information')
        _checked(not file_information.attributes & 0x400, 'path_reparse', api=False)
        _checked(self.directory == bool(file_information.attributes & 0x10), 'path_type_changed', api=False)
        _checked(not self.configuration_file or not self.directory, 'configuration_file_type', api=False)
        if file_descriptor is not None:
            import msvcrt
            original = FileInformation()
            _checked(self.kernel.GetFileInformationByHandle(msvcrt.get_osfhandle(file_descriptor), ctypes.byref(original)), 'path_information')
            _checked((original.volume, original.index_high, original.index_low) ==
                    (file_information.volume, file_information.index_high, file_information.index_low),
                    'path_identity', api=False)
        return file_information

    def read_acl(self, *, initializing=False):
        owner, dacl, descriptor = pointer(), pointer(), pointer()
        status = self.advapi.GetSecurityInfo(self.handle, 1, 5, ctypes.byref(owner), None, ctypes.byref(dacl), None, ctypes.byref(descriptor))
        if status:
            raise PermissionCheckError('acl_read', winerror=status)
        self.owned.append(descriptor)
        _checked(owner and dacl, 'owner_mismatch', api=False)
        owner_matches = self.advapi.EqualSid(owner, self.user_sid)
        if not owner_matches and initializing:
            # An elevated token may default newly created objects to its owner
            # group. Preserve initialization without authorizing foreign SIDs
            # or accepting that group during recovery/read-only verification.
            needed = dword()
            self.advapi.GetTokenInformation(self.token, 4, None, 0, ctypes.byref(needed))
            default_owner = ctypes.create_string_buffer(needed.value)
            _checked(self.advapi.GetTokenInformation(self.token, 4, default_owner, needed, ctypes.byref(needed)), 'token_read')
            owner_matches = self.advapi.EqualSid(owner, ctypes.cast(default_owner, ctypes.POINTER(pointer))[0])
        _checked(owner_matches, 'owner_mismatch', api=False)
        control, revision = wintypes.WORD(), dword()
        _checked(self.advapi.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)), 'acl_control')
        return dacl, bool(control.value & 0x1000)

    def set_acl(self, *, include_owner):
        descriptor = pointer()
        inheritance = 'OICI' if self.directory else ''
        owner = f'O:{self.sid_text.value}' if include_owner else ''
        sddl = f'{owner}D:P(A;{inheritance};FA;;;{self.sid_text.value})'
        _checked(self.advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None), 'acl_build')
        self.owned.append(descriptor)
        present, defaulted, dacl = wintypes.BOOL(), wintypes.BOOL(), pointer()
        _checked(self.advapi.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)), 'acl_build')
        _checked(present.value and dacl, 'acl_build', api=False)
        status = self.advapi.SetSecurityInfo(self.handle, 1, 0x80000005 if include_owner else 0x80000004,
                                       self.user_sid if include_owner else None, None, dacl, None)
        if status:
            raise PermissionCheckError('acl_apply', winerror=status)

    def ace_count(self, dacl):
        information = AclSize()
        _checked(self.advapi.GetAclInformation(dacl, ctypes.byref(information), ctypes.sizeof(information), 2), 'acl_information')
        return information.count

    def read_ace(self, dacl, index):
        ace_pointer = pointer()
        _checked(self.advapi.GetAce(dacl, index, ctypes.byref(ace_pointer)), 'ace_read')
        ace = ctypes.cast(ace_pointer, ctypes.POINTER(AccessAce)).contents
        return ace, ace_pointer.value + AccessAce.sid.offset

    def check_configuration_acl(self, dacl):
        # A shared writer could have changed the configuration before recovery.
        # Local System and built-in Administrators already control the host.
        privileged_sid_types = (22, 26)  # WinLocalSystemSid, WinBuiltinAdministratorsSid
        for index in range(self.ace_count(dacl)):
            ace, sid = self.read_ace(dacl, index)
            # Directories can inherit object/container propagation flags as well.
            allowed_flags = 0x1f if self.maintenance and self.directory else 0x10
            _checked(ace.kind == 0 and not ace.flags & ~allowed_flags, 'acl_recovery_unsafe', api=False)
            trusted = self.advapi.EqualSid(sid, self.user_sid) or any(
                self.advapi.IsWellKnownSid(sid, sid_type) for sid_type in privileged_sid_types
            )
            # Read/execute grants cannot modify the stored data. Remove these
            # along with inheritance during maintenance, while refusing other writers.
            read_only = self.maintenance and not (ace.mask & ~0x1200a9)
            _checked(trusted or read_only, 'acl_recovery_unsafe', api=False)

    def require_single_target(self, path, information):
        _checked(self.directory or information.links == 1, 'path_links', api=False)
        _require_windows_handle_path(self.kernel, self.handle, path)

    def verify_media_grants(self, dacl, protected, *, root):
        """Accept one owner grant plus only the built-in principals that control the host."""
        _checked(protected or not root, 'acl_inheritance', api=False)
        owner_grants = 0
        for index in range(self.ace_count(dacl)):
            ace, sid = self.read_ace(dacl, index)
            allowed_flags = 0x13 if self.directory else 0x10
            _checked(ace.kind == 0 and not ace.flags & ~allowed_flags, 'media_unsupported', api=False)
            if self.advapi.EqualSid(sid, self.user_sid):
                flags = (3 if self.directory else 0) | (0 if protected else 0x10)
                _checked(ace.flags == flags and ace.mask == 0x1f01ff, 'media_unsupported', api=False)
                owner_grants += 1
            else:
                # WinLocalSystemSid and WinBuiltinAdministratorsSid, independent of Windows language.
                _checked(any(self.advapi.IsWellKnownSid(sid, kind) for kind in (22, 26)), 'media_foreign', api=False)
        _checked(owner_grants == 1, 'acl_entries', api=False)

    def verify_private(self, dacl, protected, *, media_entry=False):
        _checked(protected or media_entry, 'acl_inheritance', api=False)
        _checked(self.ace_count(dacl) == 1, 'acl_entries', api=False)
        ace, sid = self.read_ace(dacl, 0)
        flags = 3 if self.directory else 0
        if not protected:
            flags |= 0x10  # INHERITED_ACE
        _checked(ace.kind == 0 and ace.flags == flags and ace.mask == 0x1f01ff, 'ace_permissions', api=False)
        _checked(self.advapi.EqualSid(sid, self.user_sid), 'ace_owner', api=False)


def _windows_permissions(path: Path, *, apply: bool, repair_inheritance: bool = False,
                         file_descriptor: int | None = None, configuration_file: bool = False,
                         maintenance: bool = False) -> bool:
    """Verify/secure the same non-reparse handle; recovery never changes owner."""
    acl = _WindowsAcl(configuration_file=configuration_file, maintenance=maintenance)
    with acl.open(path, apply=apply, repair_inheritance=repair_inheritance,
                  file_descriptor=file_descriptor) as information:
        dacl, protected = acl.read_acl(initializing=apply)
        if apply:
            acl.require_single_target(path, information)
            acl.set_acl(include_owner=True)
            dacl, protected = acl.read_acl()
        repaired = repair_inheritance and not protected
        if repaired:
            acl.require_single_target(path, information)
            if configuration_file or maintenance:
                acl.check_configuration_acl(dacl)
            acl.set_acl(include_owner=False)
            dacl, protected = acl.read_acl()
        acl.verify_private(dacl, protected)
        return repaired
