"""Operator messages for migration failures. Receipts contain codes, never exception text."""
import errno
import sqlite3
import subprocess

from .installation_permissions import PermissionCheckError
from .model import LauncherError


class MigrationCommandError(LauncherError):
    """A reviewed message safe to display, including sanitized Django diagnostics."""

    def __init__(self, message, *, code='unknown'):
        self.code = code if code in _DETAILS else 'unknown'
        super().__init__(message)


STAGES = {
    'lock': 'SQLite yazma kilidi',
    'database_read': 'SQLite dosyasının denetimi',
    'media_read': 'Özel dosyaların denetimi',
    'database_copy': 'SQLite yedeği',
    'media_copy': 'Özel dosyaların yedeklenmesi',
    'backup_check': 'Yedek doğrulaması',
    'record': 'Yedek kaydının yazılması',
    'rehearsal': 'Kopyada migration provası',
    'confirmation': 'Onay sonrası son denetim',
    'flush': 'Yedeğin diske kaydedilmesi',
    'apply': 'Asıl veritabanına migration uygulama',
    'postcheck': 'Güncelleme sonrası şema ve migration denetimi',
    'complete': 'Güncelleme kaydının kapatılması',
}

_DETAILS = {
    'locked': 'SQLite kullanımda ve kilitli. Profili durdurun, açık SQLite bağlantılarını ve araçlarını kapatın.',
    'busy': 'Dosya başka bir işlemde açık. Dosyayı kullanan uygulamaları kapatın.',
    'full': 'Yeterli disk alanı yok. Veri ve yedek sürücülerinde boş alanı ve kullanıcı kotasını kontrol edin.',
    'access': 'Dosya veya klasöre erişim engellendi. Profil hesabının okuma ve yazma izinlerini kontrol edin.',
    'missing': 'Dosya veya klasör bulunamadı. Profilin veri yolunu ve kaynağın erişilebilirliğini kontrol edin.',
    'length': 'Dosya yolu Windows sınırını aşıyor. Veri klasörünün ve dosya adlarının uzunluğunu kontrol edin.',
    'io': 'Disk işlemi başarısız. Yerel sürücüyü, boş alanı ve klasör izinlerini kontrol edin.',
    'sqlite': 'SQLite işlemi başarısız. Dosyanın bütünlüğünü ve klasör izinlerini kontrol edin.',
    'corrupt': 'SQLite dosyası bozuk veya geçersiz. Dosyayı ve günlüklerini koruyun, doğrulanmış yedeği inceleyin.',
    'relation': 'Bir kayıt, bulunmayan bir kayda başvuruyor. Yedek kopyada tablo ilişkilerini kontrol edin.',
    'timeout': 'İşlem için ayrılan süre doldu. Açık bağlantıları ve yerel diskin yanıt süresini kontrol edin.',
    'link': 'Bağlantı veya geçersiz dosya türü bulundu. Bağlantısız yerel dosya ve klasörleri kullanın.',
    'permissions': 'Özel dosya izinleri doğrulanamadı. Sahipliği ve yalnız profil hesabına verilen izinleri kontrol edin.',
    'changed': 'Denetim sırasında veri değişti. Dosya yazan diğer işlemleri durdurun ve güncellemeyi yeniden başlatın.',
    'inputs': 'Ayarlar veya migration planı değişti. Seçili .env ve kaynak sürümünü sabitleyip yeniden deneyin.',
    'backup': 'Yedek içeriği doğrulanamadı. Yedeği kullanmayın. Kaynak dosyaları ve diski kontrol edin.',
    'receipt': 'İşlem kaydı geçersiz. Yedek klasörünü koruyun, receipt.json ve manifest.json dosyalarını inceleyin.',
    'publish': 'Yedek güvenle kaydedilemedi. Klasör izinlerini, açık dosyaları ve boş disk alanını kontrol edin.',
    'result': 'Güncel şema veya dosya kimliği doğrulanamadı. Veri yolunu ve uygulanan migration kayıtlarını inceleyin.',
    'django': 'Django komutu başarısız oldu. İlk hatadaki migration adımını ve uygulama sürümünü kontrol edin.',
    'unknown': 'Neden kesinleştirilemedi. Yedeği koruyun ve işlem çıktısındaki son adımı destek ekibine iletin.',
}

_SQLITE_CODES = {
    sqlite3.SQLITE_BUSY: 'locked', sqlite3.SQLITE_LOCKED: 'locked', sqlite3.SQLITE_FULL: 'full',
    sqlite3.SQLITE_CANTOPEN: 'access', sqlite3.SQLITE_READONLY: 'access', sqlite3.SQLITE_PERM: 'access',
    sqlite3.SQLITE_NOTADB: 'corrupt', sqlite3.SQLITE_CORRUPT: 'corrupt', sqlite3.SQLITE_IOERR: 'io',
}
_SYSTEM_CODES = {
    errno.ENOSPC: 'full', errno.EACCES: 'access', errno.EPERM: 'access', errno.EROFS: 'access',
    errno.ENOENT: 'missing', errno.ENAMETOOLONG: 'length', errno.EBUSY: 'busy',
}
_WINDOWS_CODES = {2: 'missing', 3: 'missing', 5: 'access', 32: 'busy', 33: 'busy', 112: 'full', 206: 'length'}


class MigrationCheckError(LauncherError):
    """A failed invariant with an allowlisted, durable explanation."""

    def __init__(self, code):
        self.code = code
        super().__init__(_DETAILS[code])


def migration_error_code(error):
    if isinstance(error, (MigrationCheckError, MigrationCommandError)):
        return error.code
    if isinstance(error, PermissionCheckError):
        return 'permissions'
    if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
        return 'timeout'
    if isinstance(error, sqlite3.Error):
        return _SQLITE_CODES.get(getattr(error, 'sqlite_errorcode', 0) & 255, 'sqlite')
    if isinstance(error, OSError):
        default = 'access' if isinstance(error, PermissionError) else 'io'
        return _WINDOWS_CODES.get(getattr(error, 'winerror', None), _SYSTEM_CODES.get(error.errno, default))
    if isinstance(error, LauncherError) and str(error) == 'Installation paths must not contain symlinks or reparse points':
        return 'link'
    return 'unknown'


def migration_error_detail(error):
    """Never include arbitrary OS messages, Django stderr, file names or SQL."""
    if isinstance(error, MigrationCommandError):
        return str(error)
    if isinstance(error, PermissionCheckError):
        return f'{error} Sahipliği ve yalnız profil hesabına verilen erişim izinlerini kontrol edin.'
    message = _DETAILS[migration_error_code(error)]
    for label, field in (('WinError', 'winerror'), ('SQLite', 'sqlite_errorcode'), ('errno', 'errno')):
        number = getattr(error, field, None)
        if type(number) is int and number > 0:
            return f'{message} ({label} {number})'
    return message


def previous_failure_detail(receipt):
    """Show only known labels from a prior attempt, including older receipts without diagnostics."""
    stage = STAGES.get(str(receipt.get('failure_stage')), 'Güncelleme hazırlığı')
    code = str(receipt.get('failure_code'))
    if code not in _DETAILS or code == 'unknown':
        return f'{stage}. İlk denemenin hata ayrıntılarını ve yedek klasörünü inceleyin.'
    return f'{stage}. {_DETAILS[code]}'
