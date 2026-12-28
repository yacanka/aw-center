"""Expose actionable build and Django failures without forwarding subprocess output."""
import json
from pathlib import Path
import re


_CHECK_SETTINGS = {
    1: 'DATABASE_URL seçili dağıtımın veritabanı türüyle eşleşmeli', 2: 'Container için Redis CACHE_URL gerekli',
    3: 'SECRET_KEY en az 50 karakterlik üretim anahtarı olmalı',
    4: 'SESSION_COOKIE_SECURE=True ve CSRF_COOKIE_SECURE=True gerekli',
    5: 'SESSION_COOKIE_SAMESITE Lax veya Strict olmalı', 6: 'ALLOWED_HOSTS içinde * kullanılamaz',
    7: 'TRUST_PROXY_HEADERS ve TRUSTED_PROXY_COUNT dağıtım türüyle eşleşmeli',
    8: 'STATIC_ROOT backend kaynak klasöründen ayrı olmalı',
    9: 'PRIVATE_MEDIA_ROOT, STATIC_ROOT dışında olmalı', 10: 'JIRA_URL HTTPS olmalı', 11: 'DOCPROOF_URL HTTPS olmalı',
    12: 'TEAMCENTER_BASE_URL HTTPS olmalı',
    20: 'DOCPROOF_VERIFY_SSL', 21: 'TEAMCENTER_VERIFY_SSL',
    24: 'SMTP için EMAIL_USE_TLS veya EMAIL_USE_SSL açılmalı',
    25: 'Parola sıfırlama bağlantısı için sunucunun HTTPS adresini ve portunu kontrol edin',
    26: 'Davet bağlantısı için sunucunun HTTPS adresini ve portunu kontrol edin',
    27: 'NUMARATOR_BASE_URL HTTPS olmalı',
    28: 'Etkin bir projeye Numarator formatı tanımlayın',
    41: 'INTEGRATION_CREDENTIAL_ENCRYPTION_KEY geçerli Fernet anahtarı olmalı',
    29: 'Numaratör TLS doğrulaması veya CA dosyası gerekli',
    30: 'AWCENTER_DEPLOYMENT_MODE windows-native veya container olmalı',
    31: 'SQLite DATABASE_URL kaynak dışında mutlak bir yol ve DATABASE_CONN_MAX_AGE=0 olmalı',
    32: 'PRIVATE_MEDIA_ROOT kaynak dışında olmalı', 33: 'Windows-native dağıtım Windows gerektirir',
    34: 'DOORS hedefi için Windows worker gerekli',
    35: 'CACHE_DIRECTORY kaynak ağacı dışında paylaşılan dosya önbelleği olmalı',
    36: 'STATIC_ROOT, MEDIA_ROOT ve CUSTOM_TEMPLATE_DIR kaynak dışında mutlak yollar olmalı',
    37: 'JIRA TLS doğrulaması veya CA dosyası gerekli', 38: 'Merkezi AI sağlayıcı ayarları eksik veya geçersiz',
    39: 'DOCPROOF_CERTIFICATE_FILE mevcut bir mutlak yol olmalı', 40: 'Üretim için DEBUG=False gerekli',
}


_MIGRATION_ERRORS = {
    'no such column': 'Beklenen sütun eksik. Yedek kopyadaki şemayı son migration adımıyla karşılaştırın.',
    'no such table': 'Beklenen tablo eksik. Seçili veri yolunu ve şemanın migration sırasıyla uyumunu kontrol edin.',
    'database disk image is malformed': 'SQLite bütünlük hatası verdi. Dosya ve günlükleri koruyup yedeği kontrol edin.',
    'Conflicting migrations detected': 'Migration geçmişi dallanmış. Çakışmayı gideren uygulama sürümünü kullanın.',
    'InconsistentMigrationHistory': 'Tutarsız migration geçmişi. Yedekle eşleşen proje sürümünü ve bağımlılık sırasını kontrol edin.',
    'NodeNotFoundError': 'Bir migration bağımlılığı eksik. Aynı sürümün eksiksiz kaynak paketini kullanın.',
    'UNIQUE constraint failed': 'Benzersiz olması gereken alanda yinelenen kayıtlar var. Yedek kopyada tekrarları inceleyin.',
    'FOREIGN KEY constraint failed': 'Bir kaydın başvurduğu ilişkili kayıt eksik. Yedek kopyada ilişkileri kontrol edin.',
    'NOT NULL constraint failed': 'Zorunlu bir alan boş. Yedek kopyada veri doldurma adımını inceleyin.',
    'database is locked': 'SQLite başka bir bağlantıda kilitli. Veritabanını kullanan uygulamaları kapatın.',
    'unable to open database file': 'SQLite dosyası açılamadı. Veritabanı klasörünün yolunu ve yazma iznini kontrol edin.',
    'readonly database': 'SQLite dosyası veya klasörü için yazma izni gerekiyor.',
    'database or disk is full': 'SQLite yazamadı. Boş disk alanını ve kullanıcı kotasını kontrol edin.',
    'disk I/O error': 'SQLite disk erişim hatası verdi. Yerel sürücüyü ve klasör izinlerini kontrol edin.',
}


def _locked_import(frontend, output):
    """Only display a package name if the project lock confirms it."""
    match = re.search(r"(?:failed to resolve import|cannot find (?:package|module)) ['\"]"
                      r"((?:@[\w.-]{1,212}/)?[\w.-]{1,214})['\"]", output, re.I | re.ASCII)
    if not match or len(match[1]) > 214:
        return ''
    try:
        lock = json.loads((frontend / 'package-lock.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        # An unreadable lock must not obscure the original build failure.
        return ''
    packages = lock.get('packages') if isinstance(lock, dict) else None
    if isinstance(packages, dict) and f'node_modules/{match[1]}' in packages:
        return match[1]
    return ''


def _build_reason(frontend, output):
    if code := re.search(r'\b(EPERM|EACCES|EBUSY)\b', output):
        return (f'{code[1]} hatası. Dosya kilitlerini ve klasör izinlerini kontrol edin. '
                'Kurumsal cihazda uygulama çalıştırma izinlerini BT ile doğrulayın.')
    if 'ENOSPC' in output:
        return 'Diskte yeterli alan yok. Boş alanı ve kullanıcı kotasını kontrol edin.'
    if 'heap out of memory' in output.lower():
        return 'Node.js bellek sınırına ulaştı. Kullanılabilir belleği ve 64 bit Node.js kurulumunu kontrol edin.'
    if 'Cannot find native binding' in output or 'ERR_DLOPEN_FAILED' in output:
        return ('Windows için yerel Node.js modülü yüklenemedi. Kaynaklar → Paketleri kur ile kurulumu '
                'yenileyin. Sorun sürerse modülün çalıştırma iznini BT ile kontrol edin.')
    if package := _locked_import(frontend, output):
        return (f'{package} paketi çözümlenemedi. Kaynaklar → Eksik paketleri listele ile kontrol edin. '
                'Eksik veya farklı sürüm varsa seçili kaynaktan Paketleri kur işlemini çalıştırın.')
    if re.search(r'cannot find (package|module)|failed to resolve import|MODULE_NOT_FOUND|'
                 r"['\"]vite['\"] is not recognized", output, re.I):
        return ('Bir modül veya kaynak dosyası bulunamadı. Kaynaklar → Eksik paketleri listele ile '
                'kontrol edin. Paketler tamamsa kaynak dosyalarının aynı sürümden geldiğini doğrulayın.')
    return 'Neden belirlenemedi. Kaynaklar → Eksik paketleri listele ile paketleri ve Node.js kurulumunu kontrol edin.'


def frontend_build_failure(frontend, outcome):
    reason = _build_reason(frontend, f'{outcome.stderr}\n{outcome.stdout}')
    return f'{reason} Çıkış kodu: {outcome.returncode}.'


def migration_failure(outcome, settings):
    """Share safe diagnostics between live migrations and the backup rehearsal."""
    steps = re.findall(r'^\s*Applying ([A-Za-z0-9_]+\.\d{4}_[A-Za-z0-9_]+)\.\.\.', outcome.stdout, re.M)
    detail = django_failure('migrate', outcome.stderr, settings)
    step = f' Son adım: {steps[-1]}.' if steps else ''
    return f'{detail}{step} Çıkış kodu: {outcome.returncode}.'


def _startup_failure(stderr):
    field = re.search(r'ImproperlyConfigured: ((?:TEAMCENTER|DOORS|EMAIL_HOST)_(?:USERNAME|USER|PASSWORD)) '
                      r'must contain a Base64-encoded UTF-8 value\.', stderr)
    if field:
        return f'{field.group(1)} ayarı geçersiz. UTF-8 metnin Base64 karşılığını kullanın.'
    if 'ValueError: Unknown level:' in stderr:
        return 'LOG_LEVEL için DEBUG, INFO, WARNING, ERROR veya CRITICAL kullanın.'
    if 'ImproperlyConfigured: INTEGRATION_CREDENTIAL_ENCRYPTION_KEY' in stderr:
        return 'JIRA_URL ayarlandığında INTEGRATION_CREDENTIAL_ENCRYPTION_KEY geçerli bir Fernet anahtarı olmalıdır.'
    if 'DLL load failed while importing _sqlite3' in stderr:
        return 'SQLite modülü yüklenemedi. Seçili Python 3.11 x64 kurulumunu ve DLL dosyalarını kontrol edin.'
    if 'DLL load failed' in stderr or 'ImportError:' in stderr:
        return 'Python bağımlılığı yüklenemedi. Python 3.11 x64 seçimini ve Kaynaklar sekmesindeki paketleri kontrol edin.'
    return ''


def django_failure(command, stderr, settings):
    missing = re.search(r"ModuleNotFoundError: No module named '([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)'", stderr)
    if missing:
        return 'Eksik Python modülü: ' + missing.group(1) + '. Kaynaklar sekmesinden Python paketlerini kurun.'
    if reason := _startup_failure(stderr):
        return reason
    codes = dict.fromkeys(re.findall(r'\(([a-z][a-z0-9_]*\.[EW][0-9]{3})\)', stderr))
    if codes:
        details = [f'{code} ({_CHECK_SETTINGS[int(code[-3:])]})'
                   if code.startswith('awcenter.E') and int(code[-3:]) in _CHECK_SETTINGS else code for code in codes]
        return 'Kontrol edin: ' + ', '.join(details)
    if command == 'verify_frontend_artifact':
        if 'Frontend entry file is missing:' in stderr:
            return 'Eksik giriş dosyası: ' + str(Path(settings.get('FRONTEND_DIST_DIR', 'frontend/dist')) / 'index.html')
        match = re.search(r'(?:[Aa]rtifact|[Aa]sset) is missing or empty: ((?:/?(?:assets|app|core)/)[A-Za-z0-9_.@/-]+)\s*$',
                          stderr, flags=re.M)
        if match:
            return 'Eksik veya boş frontend dosyası: ' + match.group(1)
        return 'Frontend derlemesini ve toplanmış statik dosyaları kontrol edin.'
    if command == 'collectstatic':
        return 'STATIC_ROOT yolunu ve yazma iznini kontrol edin.'
    if command in ('migrate', 'showmigrations'):
        for marker, message in _MIGRATION_ERRORS.items():
            if marker in stderr:
                return message
        if 'IntegrityError' in stderr:
            return 'Mevcut veriler migration kısıtını karşılamıyor. Yedek kopyada ilgili veri migration’ını inceleyin.'
        if 'already exists' in stderr or 'duplicate column name' in stderr:
            return 'Tablo veya sütun zaten mevcut. Fiziksel şemayı migration geçmişiyle karşılaştırın.'
        if 'ImproperlyConfigured:' in stderr:
            return 'Django ayarları geçersiz. Seçili .env dosyasını ve ortam değişkenlerini kontrol edin.'
        return 'Hatanın nedeni belirlenemedi. Python paketlerini ve seçili profil ayarlarını kontrol edin.'
    return ''
