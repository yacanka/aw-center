# AW Center ortam değişkenleri

Windows için **35 kurulum ayarı**, **15 isteğe bağlı ayar** ve **10 gizli değer** desteklenir. Yalnızca kullandığınız özelliklerin alanlarını doldurun. Manager seçtiğiniz dosyayı değiştirmez. Mevcut veritabanının anahtarlarını ve özel dosya yollarını koruyun.

| Bölüm | Adet | Nerede yönetilir? |
| --- | ---: | --- |
| [Kurulum](#kurulum) | 35 | [Local](../backend/.env.example) veya [Prod](../backend/.env.production) ve Manager |
| [İsteğe bağlı ayarlar](#isteğe-bağlı-ayarlar) | 15 | Varsayılan yeterliyse satırı eklemeyin |
| [Gizli değerler](#gizli-değerler) | 10 | Özel profil veya yetkili süreç |
| [Compose](#compose) | 11 | Yalnız [kök şablon](../.env.example) için ek girdiler |
| [Taşınan ayarlar](#taşınan-ayarlar) | 6 | Özel JSON, servis hesabı veya tek seferlik komut |
| [Otomatik değerler](#otomatik-değerler) | 37 | Profil, başlatıcı, derleme veya diğer girdiler |
| [Kod sabitleri](#kod-sabitleri) | 61 | Uygulama kodu |
| **Toplam** | **175** | Her ad yalnızca bir satırda yer alır |

**Varsayılan**, alan verilmediğinde geçerli olan değerdir. **Boş** boş metin, **tanımsız** ise değişkenin hiç verilmemesi anlamına gelir. Sayısal değerler birim eki olmadan yazılır. 1 MiB = 1.048.576 bayt. `<backend>` kaynak ağacındaki backend klasörünün mutlak yoludur.

## Kurulum

[Manager](windows-manager.md) profil seçimini ve başlatma ayarlarını yönetir. [Bağımsız üretim komutunda](deployment.md) IP, port ve TLS için komut satırı geçerlidir. [Geliştirme şablonunda](../backend/.env.development) örnek anahtar bulunmaz. [Özel dosya oluşturma adımlarını](private-environment.md) izleyin.

| Değişken | İşlev | Birim / biçim | Varsayılan |
| --- | --- | --- | --- |
| `IPV4_ADDRESS` | Uygulamanın ağ adresi. Windows üretiminde sabit IP gerekir. Başlatıcının `--host` değeri önceliklidir. | IPv4 | `127.0.0.1` |
| `PORT` | Backend portu. Windows Prod şablonu ve Manager Prod 443 kullanır. `--port` verilirse önceliklidir. | TCP portu | `8000` |
| `DEV_FRONTEND_PORT` | Vite portunu, yerel tarayıcı adreslerini ve davet bağlantılarını belirler. | TCP portu | `5173` |
| `DATABASE_URL` | Ana veritabanını seçer. Windows üretiminde kaynak klasörü dışında mutlak SQLite yolu gerekir. | Bağlantı URL’si | `sqlite:///<backend>/db.sqlite3` |
| `PRIVATE_MEDIA_ROOT` | Yetkiyle indirilen iş dosyalarını saklar. Üretimde ayrı ve özel dizin gerekir. | Klasör yolu | `backend/private_media` |
| `JIRA_URL` | JIRA bağlantısını etkinleştirir. Geçerli entegrasyon anahtarı gerekir. | URL | Boş |
| `JIRA_DEFAULT_PROJECT_KEY` | İş taslağında proje belirtilmediğinde kullanılacak JIRA projesini seçer. | Proje kodu | `CHN` |
| `JIRA_CERTIFICATE_FILE` | JIRA için kullanılacak sertifika zincirini gösterir. | CA dosyası | `backend/certificates/JIRA_Chain.crt` |
| `DOCPROOF_URL` | DocProof hizmet adresi. Kullanıcılar kendi oturumlarıyla bağlanır. | URL | Boş |
| `DOCPROOF_CERTIFICATE_FILE` | Kurumsal CA dosyasının mutlak yolu. Belirtilirse dosya mevcut olmalıdır. | CA dosyası | Boş, sistem güven deposu |
| `NUMARATOR_BASE_URL` | Belge numarası tahsis hizmetini etkinleştirir. Proje eşlemesi de gerekir. | URL | Boş |
| `NUMARATOR_CERTIFICATE_FILE` | Dosya mevcutsa Numarator doğrulamasında kullanılır. | CA dosyası | `backend/certificates/numarator.crt` |
| `TEAMCENTER_BASE_URL` | Teamcenter sunucusunun uygulama kökü. Bağlantıyı etkinleştirir. | URL | Boş |
| `TEAMCENTER_AUTH_MODE` | Kimlik doğrulama yöntemini seçer. `password` veya `cookie` kullanılır. | Seçenek | `password` |
| `TEAMCENTER_GROUP` | Teamcenter oturumunun çalışma grubunu seçer. | Grup adı | Boş |
| `TEAMCENTER_ROLE` | Teamcenter oturumunun çalışma rolünü seçer. | Rol adı | Boş |
| `TEAMCENTER_CERTIFICATE_FILE` | Teamcenter doğrulaması için kurumsal CA dosyasını seçer. | CA dosyası | `backend/certificates/teamcenter.crt` |
| `DOORS_EXECUTABLE` | Windows DOORS istemcisini seçer. Bu yol veya veritabanı adresi bağlantıyı etkinleştirir. | Dosya yolu | Boş |
| `DOORS_DATABASE` | DOORS veritabanının bağlantı adresi. | port@sunucu | Boş |
| `AI_API_URL` | Sohbet ve belge değerlendirme servisi. AI kapalıyken hiçbir `AI_API_` değişkeni tanımlamayın. | HTTPS URL’si | Tanımsız |
| `AI_API_MODEL_ID` | AI hizmetinde kullanılacak modeli seçer. Hizmet etkinse zorunludur. | Model kimliği | Tanımsız |
| `AI_API_ALLOWED_HOSTS` | İzin verilen AI sunucu adları. Hizmetin alan adı listede olmalıdır. | Virgüllü liste | Tanımsız |
| `MODEL_RUNTIME_DIR` | Yerel model dosyalarının kökü. Manager seçili varlık kümesini kullanır. | Klasör yolu | `.runtime/ai-models` |
| `CUSTOM_TEMPLATE_DIR` | Özel belge şablonlarının kökü. Üretimde kaynak ağacı dışında olmalıdır. | Klasör yolu | `.runtime/document-templates` |
| `PROJECT_CONFIGURATION_FILE` | Proje alanlarını, Numarator biçimlerini ve güvenilen ağ dizinlerini okur. | JSON yolu | Boş |
| `DDF_ASSESSMENT_POLICY_FILE` | DDF değerlendirmesinde kullanılacak onaylı açıklama ve kuralları yükler. | JSON yolu | Boş |
| `GOKBEY_DCC_POLICY_FILE` | Gökbey imzacı kurallarını ve isteğe bağlı yazılım imzacısını okur. | JSON yolu | Boş |
| `AWCENTER_MAIL_TRANSPORT` | `disabled` gönderimi kapatır. `django` seçildiğinde bildirim worker’ı e-posta gönderir. | Seçenek | `disabled` |
| `EMAIL_HOST` | Giden posta için SMTP sunucusu. | Sunucu adı | `localhost` |
| `EMAIL_PORT` | SMTP sunucusunun bağlantı portu. | TCP portu | `25` |
| `EMAIL_USE_TLS` | STARTTLS kullanır. Üretimde TLS ve SSL seçeneklerinden yalnız birini açın. | True / False | `False` |
| `EMAIL_USE_SSL` | Bağlantıyı doğrudan TLS ile kurar. `EMAIL_USE_TLS` ile birlikte açılamaz. | True / False | `False` |
| `DEFAULT_FROM_EMAIL` | Giden iletilerdeki varsayılan gönderen adresi. | E-posta adresi | `awcenter@localhost` |
| `TLS_CERT_FILE` | Manager Prod için TLS sertifikası. Bağımsız başlatıcıda `--tls-cert-file` ile seçilir. | PEM dosyası | `%LOCALAPPDATA%/AWCenter/tls/prod/server.crt` |
| `TLS_KEY_FILE` | Manager Prod özel anahtarı. Bağımsız prod komutunda `--tls-key-file` kullanılır. | PEM dosyası | `%LOCALAPPDATA%/AWCenter/tls/prod/server.key` |

## İsteğe bağlı ayarlar

Bu değerler standart Windows şablonlarında yer almaz. Gerekiyorsa özel dosyaya ekleyin. AI hizmeti kapalıyken okuma süresini de tanımlamayın.

| Değişken | İşlev | Birim / biçim | Varsayılan |
| --- | --- | --- | --- |
| `LOG_LEVEL` | Günlüklere yazılacak en düşük olay düzeyini seçer. | Günlük düzeyi | `INFO` |
| `SESSION_COOKIE_AGE` | Oturum çerezinin ömrü. Standart süre 12 saattir. | Saniye | `43200` |
| `TEAMCENTER_SERVICE_ROOT` | Teamcenter REST servislerinin uygulama altındaki yolunu belirtir. | Yol | `RestServices` |
| `DOORS_OLE_PROG_ID` | Windows otomasyonunun bağlanacağı DOORS uygulamasını tanımlar. | OLE kimliği | `DOORS.Application` |
| `DOORS_PREFER_ACTIVE_INSTANCE` | Yeni istemci açmadan önce çalışan DOORS oturumunu kullanmayı dener. | True / False | `True` |
| `DOORS_AUTO_START_CLIENT` | Uygun oturum bulunmadığında istemciyi otomatik başlatır. | True / False | `True` |
| `DOORS_STARTUP_TIMEOUT_SECONDS` | DOORS istemcisinin hazır olması için beklenecek süre. | Saniye | `90` |
| `DOORS_RUN_TIMEOUT_SECONDS` | DOORS betiğinin çalışmasına ayrılan süre. | Saniye | `120` |
| `MAX_DOORS_COLUMNS` | DOORS dışa aktarımı, belge içe aktarımı ve kalite raporları için ortak sınır. En az 1 olmalıdır. | Sütun | `50` |
| `DOORS_RESULT_MODE` | Sonuç kanalı. Dosya kullanan eski kurulumda `file` değerini açıkça koruyun. | Seçenek | `application_result` |
| `AI_API_READ_TIMEOUT_SECONDS` | Yanıt okuma süresi. Sıfırdan büyük ve en fazla 300 olabilir. | Saniye | `60` |
| `FFMPEG_EXECUTABLE` | Medya dönüştürmek için FFmpeg çalıştırılabilir dosyasını seçer. | Komut veya yol | `ffmpeg` |
| `SOFFICE_BIN` | Sunum dönüşümünde LibreOffice çalıştırılabilir dosyasını seçer. | Komut veya yol | `soffice` |
| `PDFTOPPM_BIN` | PDF sayfalarını görüntüye dönüştüren Poppler aracını seçer. | Komut veya yol | `pdftoppm` |
| `JOB_ARTIFACT_RETENTION_DAYS` | İş dosyalarının temizleme işlemi öncesinde saklandığı süre. | Gün | `30` |

## Gizli değerler

Teamcenter, DOORS ve SMTP kullanıcı adlarını ve parolalarını UTF-8 metninin Base64 karşılığı olarak verin. Base64 gizlilik sağlamaz. SMTP hesabını yalnız bildirim worker’ına verin. Teamcenter oturum değerlerini kalıcı dosyada tutmaktan kaçının.

| Değişken | İşlev | Birim / biçim | Varsayılan |
| --- | --- | --- | --- |
| `SECRET_KEY` | Django oturumlarını ve imzalı bağlantıları korur. Üretimde en az 50 karakter gerekir. | Gizli metin | Zorunlu, varsayılan yok |
| `INTEGRATION_CREDENTIAL_ENCRYPTION_KEY` | Kişisel bağlantıları şifreler. JIRA, AI, DocProof ve Numarator için profile özel anahtar kullanın. | Fernet anahtarı | Boş |
| `TEAMCENTER_USERNAME` | Parolayla girişte kullanılan Teamcenter hesabı. | Base64 UTF-8 | Boş |
| `TEAMCENTER_PASSWORD` | Teamcenter hesabının parolası. | Base64 UTF-8 | Boş |
| `TEAMCENTER_JSESSIONID` | `cookie` modundaki Teamcenter oturumu. Gizli tutulur. | Oturum kimliği | Boş |
| `TEAMCENTER_XSRF_TOKEN` | `cookie` modunda oturumla birlikte gönderilen XSRF değeri. | Gizli metin | Boş |
| `TEAMCENTER_CSRF_TOKEN` | [Teamcenter bağlantısı](teamcenter-integration.md) için aynı oturumun isteğe bağlı `_csrf` çerezi. | Gizli metin | Boş |
| `DOORS_USERNAME` | DOORS istemcisine giriş için kullanıcı adı. | Base64 UTF-8 | Boş |
| `DOORS_PASSWORD` | DOORS istemcisine giriş için parola. | Base64 UTF-8 | Boş |
| `EMAIL_HOST_USER` | SMTP kullanıcı adı. Kimlik bilgisini yalnız bildirim worker’ına verin. | Base64 UTF-8 | Boş |
| `EMAIL_HOST_PASSWORD` | SMTP parolası. Kimlik bilgisini yalnız bildirim worker’ına verin. | Base64 UTF-8 | Boş |

## Compose

[Compose](../docker-compose.yml) için ek 11 girdi aşağıdadır. Ortak girdiler yukarıdaki tablolarda bir kez listelenir. Kök şablondaki örnek değerleri değiştirin. Container profilinde PostgreSQL bağlantısı zorunludur ve `DATABASE_URL` içeriği `POSTGRES_*` değerleriyle eşleşmelidir.

| Değişken | İşlev | Birim / biçim | Varsayılan |
| --- | --- | --- | --- |
| `AWCENTER_RELEASE` | Yayın kanıtlarıyla eşleştirilecek sürümü belirtir. | Sürüm kimliği | Zorunlu |
| `AWCENTER_IMAGE` | Yayın imajını `repository@sha256:<özet>` biçiminde belirtir. | İmaj adresi | Zorunlu |
| `AWCENTER_HOST` | Dış erişim alan adını, HTTPS bağlantılarını ve izinli adresleri belirler. | Alan adı | Zorunlu |
| `POSTGRES_DB` | PostgreSQL veritabanı adı. `DATABASE_URL` ile eşleşmelidir. | Veritabanı adı | `awcenter` |
| `POSTGRES_USER` | PostgreSQL kullanıcı adı. `DATABASE_URL` ile eşleşmelidir. | Hesap adı | `awcenter` |
| `POSTGRES_PASSWORD` | PostgreSQL parolası. `DATABASE_URL` içindeki çözümlenmiş parola ile eşleşmelidir. | Gizli metin | Zorunlu |
| `REDIS_PASSWORD` | Redis kimlik doğrulama parolası. 24 ile 128 URL uyumlu karakter gerekir. | Gizli metin | Zorunlu |
| `AI_MODEL_DIRECTORY` | Salt okunur bağlanan model klasörünü sunucuda seçer. | Klasör yolu | Zorunlu |
| `DOCUMENT_TEMPLATE_DIRECTORY` | Şablon ve özel politika dosyalarının sunucudaki klasörü. | Klasör yolu | Zorunlu |
| `TLS_CERTIFICATE_FILE` | Nginx’in HTTPS bağlantıları için okuyacağı sertifika. | Dosya yolu | Zorunlu |
| `TLS_PRIVATE_KEY_FILE` | Nginx’in sertifikayla eşleşen özel anahtarı. Yalnız sahibine okuma izni verin. | Dosya yolu | Zorunlu |

## Taşınan ayarlar

| Eski ad | Yeni yer | Geçiş |
| --- | --- | --- |
| `DB_OLD_URL` | `copy_users` | Yalnız komutu çalıştıran sürecin ortamına verin. |
| `AWCENTER_DASHBOARD_SHARES` | `PROJECT_CONFIGURATION_FILE` | `dashboard_shares` alanına UNC köklerini JSON listesi olarak yazın. |
| `AWCENTER_USERNAME` | Servis hesapları | `DOORS_USERNAME`, `TEAMCENTER_USERNAME`, `EMAIL_HOST_USER` kullanın. |
| `AWCENTER_PASSWORD` | Servis hesapları | Her servisin kendi parola alanını kullanın. Ortak hesaptan devralma kaldırıldı. |
| `NUMARATOR_PROJECT_FORMATS` | `PROJECT_CONFIGURATION_FILE` | Her proje kaydına `numarator_formats` alanını tek kod veya kod listesi olarak ekleyin. |
| `GOKBEY_SOFTWARE_AS_NAME` | `GOKBEY_DCC_POLICY_FILE` | İsteğe bağlı `software_as_name` alanına taşıyın. |

[Proje dosyası](private-workflow-configuration.md) ve [Gökbey politikası](dcc-private-policy.md) kaynak ağacı dışında saklanır.

## Otomatik değerler

Aşağıdaki adları profil dosyasına eklemeyin. Süreçler arası aktarımlar korunur. `AWCENTER_ENV_FILE` yalnızca süreçte veya yerel yönlendirme dosyasında kullanılabilir. Eski Windows Prod dizinleri hesaplanan yollarla çakışıyorsa başlatma durur. Statik dizini doğrulamadan eski yol ayarını kaldırmayın.

| Değişken | İşlev | Birim / biçim | Kaynak / değer |
| --- | --- | --- | --- |
| `DEBUG` | Hata ayıklamayı yalnız geliştirme profilinde açar. | True / False | Local `True`, diğerleri `False` |
| `AWCENTER_DEPLOYMENT_MODE` | Manager ve başlatıcı profili süreçte seçer. Dosyadaki değer yok sayılır. | Profil adı | `development`, `windows-native` veya `container` |
| `DEV_BACKEND_PORT` | Yerel backend portunun tek kaynağı `PORT` olur. | TCP portu | `PORT` |
| `DATABASE_CONN_MAX_AGE` | Bağlantının açık tutulma süresi. Windows üretiminde sıfır gerekir. | Saniye | SQLite için `0`, diğerlerinde `60` |
| `CACHE_DIRECTORY` | Web ve worker için ortak dosya önbelleği. Windows üretiminde kaynak dışında olmalıdır. | Klasör yolu | Windows Prod SQLite dizininde `cache/`, Local bellek |
| `CACHE_URL` | Compose, Redis parolasından üretir. Windows üretiminde kullanılmaz. | Redis URL’si | Compose Redis DB 1 |
| `MEDIA_ROOT` | Django medya dosyalarını saklar. Windows üretiminde kaynak dışına alınır. | Klasör yolu | Windows Prod SQLite dizininde `media/`, diğerleri `backend/media` |
| `STATIC_ROOT` | `collectstatic` çıktısını tutar. Başlatıcı bu dizini temizleyebilir. Başka veri koymayın. | Klasör yolu | Windows Prod SQLite dizininde `staticfiles/`, Local `backend/static`, container `/app/static` |
| `FRONTEND_DIST_DIR` | Derlenmiş Vue arayüzünün giriş dosyasını ve varlıklarını bulur. | Klasör yolu | `frontend/dist`, container `/app/frontend-dist` |
| `ALLOWED_HOSTS` | Sunucu adları adres ve profilden hesaplanır. | Virgüllü liste | Local döngü adresleri ve seçilen host, Prod IP, Compose dış host ve iç servisler |
| `DEV_SERVER_ORIGINS` | Geliştirme ortamında izin verilen tarayıcı kaynakları. | Virgüllü URL’ler | Local izinli hostlar ve iki port |
| `CORS_ALLOWED_ORIGINS` | İzinli tarayıcı kaynakları. | Virgüllü URL’ler | Local geliştirme adresleri, üretimde `[]` |
| `CSRF_TRUSTED_ORIGINS` | CSRF denetimi için güvenilen kaynaklar. Windows TLS adresi izinli hostlar arasında olmalıdır. | Virgüllü URL’ler | Local geliştirme adresleri, üretimde dış HTTPS adresi |
| `FRONTEND_RESET_URL` | Parola sıfırlama bağlantısının hedefi. Üretimde izin verilen HTTPS adresinde olmalıdır. | URL | Yerel Vite veya HTTPS adresi + `/app/login` |
| `FRONTEND_INVITATION_URL` | Hesap davet bağlantısının hedefi. Üretimde izin verilen HTTPS adresinde olmalıdır. | URL | Yerel Vite veya HTTPS adresi + `/app/invite` |
| `SESSION_COOKIE_SECURE` | Oturum çerezini yalnız HTTPS üzerinden gönderir. | True / False | `DEBUG` açıkken `False`, kapalıyken `True` |
| `CSRF_COOKIE_SECURE` | CSRF çerezini yalnız HTTPS üzerinden gönderir. | True / False | `DEBUG` açıkken `False`, kapalıyken `True` |
| `SECURE_SSL_REDIRECT` | HTTP isteklerini HTTPS adresine yönlendirir. | True / False | `DEBUG` açıkken `False`, kapalıyken `True` |
| `SECURE_HSTS_SECONDS` | Tarayıcının HTTPS zorunluluğunu hatırlama süresi. | Saniye | `DEBUG` açıkken `0`, kapalıyken `31536000` |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | HTTPS zorunluluğunu alt alan adlarına genişletir. Windows Prod şablonu `False` kullanır. | True / False | Yalnız container `True` |
| `SECURE_HSTS_PRELOAD` | HSTS başlığına `preload` ekler. Windows Prod şablonu `False` kullanır. | True / False | Yalnız container `True` |
| `TRUST_PROXY_HEADERS` | Proxy üzerinden gelen protokol ve host bilgilerine güvenir. Windows’ta kapalı kalır. | True / False | Yalnız container `True` |
| `TRUSTED_PROXY_COUNT` | İstemci IP’sini belirlerken güvenilen proxy sayısı. Windows’ta sıfır kalır. | Proxy sayısı | Container `1`, diğerleri `0` |
| `DOORS_WORKER_LOCK_FILE` | Aynı Windows oturumunda ikinci DOORS worker’ını önleyen kilit dosyası. | Dosya yolu | `%LOCALAPPDATA%/AWCenter/state/doors-worker.lock` |
| `WORD_TRANSLATION_TR_EN_MODEL` | Türkçeden İngilizceye çeviri modeli. | Klasör yolu | `MODEL_RUNTIME_DIR/opus-mt-tr-en` |
| `WORD_TRANSLATION_EN_TR_MODEL` | İngilizceden Türkçeye çeviri modeli. | Klasör yolu | `MODEL_RUNTIME_DIR/opus-mt-en-tr` |
| `WORD_ANALYZER_BI_MODEL` | Benzer metinleri bulmak için çok dilli karşılaştırma modeli. | Klasör yolu | `MODEL_RUNTIME_DIR/paraphrase-multilingual` |
| `WORD_ANALYZER_CROSS_MODEL` | Aday metin çiftlerini yeniden puanlayan model. | Klasör yolu | `MODEL_RUNTIME_DIR/ms-marco-cross-encoder` |
| `COVER_PAGE_TEMPLATE_PATH` | Kapak sayfası oluşturulurken kullanılacak dosya. | DOCX yolu | `CUSTOM_TEMPLATE_DIR/cover_page_template.docx` |
| `AWCENTER_ENV_FILE` | Özel profili süreçten veya `backend/.env` içinden seçer. Manager’a aktarılan dosyaya eklemeyin. | Dosya yolu | `backend/.env` |
| `AWCENTER_TLS_CERT_FILE` | Bağımsız başlatıcı, üretim denetimine sertifika yolunu iletir. `--tls-cert-file` ile seçilir. | Dosya yolu | Boş |
| `AWCENTER_TLS_KEY_FILE` | Bağımsız başlatıcı, üretim denetimine özel anahtar yolunu iletir. `--tls-key-file` ile seçilir. | Dosya yolu | Boş |
| `AWCENTER_VITE_DEV_SERVER` | Manager, yerel arayüz Vite’tan sunulurken Django hazır olma denetimi için açar. | True / False | `False` |
| `AWCENTER_NOTIFICATION_READY_FILE` | Bildirim worker’ının hazır olduğunu bildirdiği dosyayı süreç ortamı belirler. | Dosya yolu | Tanımsız |
| `AWCENTER_VITE_RELOAD` | Vite sürecine 0 verilirse canlı yenileme ve dosya izleme kapanır. | 0 veya 1 | Tanımsız, yenileme açık |
| `VITE_API_URL` | İstemcinin API kökünü seçer. Yerel başlatıcı bunu backend adresiyle doldurur. | URL veya yol | `/` (API yolu `/api/`) |
| `VITE_VERSION` | Alt bilgideki uygulama sürümü. | Metin | `frontend/package.json` → `version` |

## Kod sabitleri

Eski adlar geçişte arama yapabilmeniz için listelenir. Bunları dosyaya yazmak sınırları değiştirmez. Mevcut kurulumunuz daha sıkı kotalar kullanıyorsa geçişten önce aşağıdaki değerlerle karşılaştırın.

| Değişken | İşlev | Birim / biçim | Sabit değer |
| --- | --- | --- | --- |
| `SQLITE_BUSY_TIMEOUT_SECONDS` | SQLite kilidinin açılması için beklenecek süre. Sıfırdan büyük olmalıdır. | Saniye | `30` |
| `ALLOW_ALL_DEBUG_HOSTS` | Tüm hostlara izin veren seçenek kaldırıldı. | True / False | `False` |
| `CORS_ALLOWED_ORIGIN_REGEXES` | Ek kaynak desenlerine izin verilmez. | Virgüllü desenler | `[]` |
| `SESSION_COOKIE_SAMESITE` | Oturum çerezinin siteler arası gönderimini düzenler. Üretimde Lax veya Strict kullanılır. | Çerez politikası | `Lax` |
| `CSRF_COOKIE_SAMESITE` | CSRF çerezinin siteler arası gönderimini düzenler. | Çerez politikası | `Lax` |
| `JIRA_VERIFY_SSL` | JIRA sunucu sertifikasını doğrular. | True / False | `True` |
| `JIRA_SESSION_TTL_SECONDS` | JIRA oturumunun önbellekte geçerlilik süresini belirler. Geçerli aralık 1–86400 saniyedir. | Saniye | `3600` |
| `DOCPROOF_VERIFY_SSL` | DocProof sunucu sertifikasını doğrular. | True / False | `True` |
| `DOCPROOF_MAX_RESPONSE_BYTES` | Kabul edilen en büyük DocProof yanıtı. Varsayılan 10 MiB. | Bayt | `10485760` |
| `NUMARATOR_VERIFY_SSL` | Numarator sunucu sertifikasını doğrular. | True / False | `True` |
| `NUMARATOR_CONNECT_TIMEOUT_SECONDS` | Numarator bağlantısı kurulurken beklenecek süre. | Saniye | `3` |
| `NUMARATOR_READ_TIMEOUT_SECONDS` | Numarator yanıtını okurken beklenecek süre. | Saniye | `10` |
| `NUMARATOR_MAX_RESPONSE_BYTES` | Kabul edilen en büyük Numarator yanıtı. Varsayılan 1 MiB. | Bayt | `1048576` |
| `TEAMCENTER_VERIFY_SSL` | Teamcenter sunucu sertifikasını doğrular. | True / False | `True` |
| `TEAMCENTER_CONNECT_TIMEOUT_SECONDS` | Teamcenter bağlantısı kurulurken beklenecek süre. | Saniye | `10` |
| `TEAMCENTER_READ_TIMEOUT_SECONDS` | Teamcenter yanıtı okunurken beklenecek süre. | Saniye | `60` |
| `TEAMCENTER_MAX_READ_RETRIES` | Okuma işlemlerinin kaç kez yeniden denenebileceğini sınırlar. | Tekrar sayısı | `2` |
| `TEAMCENTER_MAX_RESPONSE_BYTES` | Kabul edilen en büyük Teamcenter yanıtı. Varsayılan 10 MiB. | Bayt | `10485760` |
| `DOORS_MAX_RESULT_BYTES` | Alınabilecek en büyük DOORS betik çıktısı. Varsayılan 10 MiB. | Bayt | `10485760` |
| `AI_API_CONNECT_TIMEOUT_SECONDS` | AI sunucusuna bağlantı süresi. | Saniye | `5` |
| `AI_API_MAX_RESPONSE_BYTES` | AI yanıtının üst sınırı (1 MiB). | Bayt | `1048576` |
| `WORD_ANALYZER_MAX_UNITS` | Word analizine alınabilecek en fazla metin birimi. | Metin birimi | `10000` |
| `COVER_PAGE_MAX_ROWS` | Kapak sayfası işleminin kabul edeceği satır sayısını sınırlar. | Satır | `1000` |
| `PPTX_CONVERSION_TIMEOUT_SECONDS` | Sunum dönüştürme komutu için zaman aşımı. | Saniye | `180` |
| `EMAIL_BACKEND` | Django’nun kullanacağı e-posta gönderim sınıfı. | Python sınıfı | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_TIMEOUT` | SMTP bağlantısı için zaman aşımı. | Saniye | `10` |
| `COMPDOC_NOTIFICATION_POLL_SECONDS` | Bildirim worker’ının gönderim kuyruğunu kontrol etme aralığı. | Saniye | `300` |
| `COMPDOC_NOTIFICATION_BATCH_SIZE` | Her bildirim grubunda işlenecek en fazla kayıt. | Kayıt | `25` |
| `COMPDOC_NOTIFICATION_LOCK_SECONDS` | Gönderimi üstlenen worker’ın bildirim kaydını tuttuğu süre. En az 30 saniye uygulanır. | Saniye | `900` |
| `COMPDOC_NOTIFICATION_RETRY_SECONDS` | Başarısız bildirim gönderiminin yeniden denenmesine kadar geçen süre. | Saniye | `3600` |
| `AWCENTER_ABSOLUTE_MAX_UPLOAD_BYTES` | Yüklemelerdeki genel üst sınır. Dosya türü için daha düşük sınır geçerli olabilir. Varsayılan 600 MiB. | Bayt | `629145600` |
| `AWCENTER_MAX_DOCUMENT_UPLOAD_BYTES` | Tek belge için kabul edilen en büyük dosya. Varsayılan 50 MiB. | Bayt | `52428800` |
| `AWCENTER_MAX_IMAGE_UPLOAD_BYTES` | Tek görsel için kabul edilen en büyük dosya. Varsayılan 10 MiB. | Bayt | `10485760` |
| `AWCENTER_MAX_MEDIA_UPLOAD_BYTES` | Medya dönüştürme işlemine yüklenebilecek en büyük dosya. Varsayılan 500 MiB. | Bayt | `524288000` |
| `AWCENTER_MAX_ATTACHMENT_UPLOAD_BYTES` | Ek yüklemelerini ve Outlook iletisinden çıkarılan eklerin toplamını sınırlar. Varsayılan 100 MiB. | Bayt | `104857600` |
| `AWCENTER_MAX_ARCHIVE_EXPANDED_BYTES` | Arşiv açıldığında izin verilen toplam boyut. Varsayılan 250 MiB. | Bayt | `262144000` |
| `AWCENTER_MAX_ARCHIVE_ENTRIES` | Arşiv içindeki dosya ve dizin kayıtlarının üst sınırı. | Girdi sayısı | `5000` |
| `OUTLOOK_MAX_ATTACHMENTS` | Bir Outlook iletisinden çıkarılabilecek en fazla ek. | Ek sayısı | `100` |
| `OUTLOOK_PARSE_RATE` | Outlook ileti ayrıştırma isteklerini sınırlar. `60/hour` saatte 60 istektir. | İstek / süre | `60/hour` |
| `AWCENTER_MAX_COMPDOC_IMPORT_ROWS` | Compliance Documents içe aktarımında izin verilen satır sayısı. | Satır | `10000` |
| `AWCENTER_MAX_COMPDOC_EXPORT_ROWS` | Compliance Documents dışa aktarımında izin verilen satır sayısı. | Satır | `10000` |
| `AWCENTER_MAX_PANEL_IMPORT_ROWS` | Panel içe aktarımında izin verilen satır sayısı. | Satır | `10000` |
| `PANEL_IMPORT_PREVIEW_TTL_SECONDS` | Panel içe aktarma önizlemesinin onay için geçerli kaldığı süre. | Saniye | `900` |
| `COMPDOC_IMPORT_PREVIEW_TTL_SECONDS` | Belge içe aktarma önizlemesinin onay için geçerli kaldığı süre. | Saniye | `900` |
| `DCC_PREVIEW_TTL_SECONDS` | DCC önizlemesinin geçerlilik süresi. Uygulama değeri 60 ile 86400 arasında tutar. | Saniye | `900` |
| `INTEGRATION_PROBE_CONNECT_TIMEOUT_SECONDS` | Entegrasyon durum kontrolünde bağlantı kurma süresi. | Saniye | `2` |
| `INTEGRATION_PROBE_READ_TIMEOUT_SECONDS` | Durum kontrolünde yanıt bekleme süresi. | Saniye | `3` |
| `INTEGRATION_PROBE_CACHE_SECONDS` | Bağlantı testi sonucunun önbellekte tutulduğu süre. | Saniye | `30` |
| `INTEGRATION_PROBE_REFRESH_COOLDOWN_SECONDS` | İki manuel bağlantı yenilemesi arasındaki en kısa süre. | Saniye | `5` |
| `INTEGRATION_PROBE_MAX_WORKERS` | Aynı anda çalışan bağlantı testlerinin üst sınırı. | İş parçacığı | `6` |
| `INTEGRATION_PROBE_FAILURE_THRESHOLD` | Kontrollerin geçici olarak durdurulmasına neden olan hata sayısı. | Hata sayısı | `3` |
| `INTEGRATION_PROBE_FAILURE_WINDOW_SECONDS` | Hataların birlikte sayıldığı zaman aralığı. | Saniye | `300` |
| `INTEGRATION_PROBE_CIRCUIT_COOLDOWN_SECONDS` | Hata eşiği aşıldığında yeni bağlantı testi öncesinde beklenecek süre. | Saniye | `120` |
| `JOB_LEASE_SECONDS` | Worker’ın üstlendiği iş üzerindeki yetkisinin yenileme olmadan sürdüğü süre. | Saniye | `60` |
| `JOB_HEARTBEAT_SECONDS` | İş yürütülürken worker’ın canlılık sinyalleri arasındaki süre. | Saniye | `2` |
| `JOB_WORKER_STALE_SECONDS` | Son canlılık sinyalinden sonra worker’ın güncelliğini yitirmiş sayılacağı süre. | Saniye | `10` |
| `JOB_EXECUTION_TIMEOUT_SECONDS` | İşe özgü sınır yoksa uygulanan çalışma süresi sınırı. | Saniye | `900` |
| `JOB_JSON_MAX_INPUT_BYTES` | İşin JSON girdisi için boyut sınırı. Varsayılan 1 MiB. | Bayt | `1048576` |
| `JOB_MAX_OUTPUT_BYTES` | Bir işin üretebileceği en büyük çıktı dosyası. Varsayılan 1024 MiB. | Bayt | `1073741824` |
| `VITE_API_TIMEOUT_MS` | Tarayıcıdaki HTTP istemcisinin zaman aşımı. Varsayılan süre 10 saniyedir. | Milisaniye | `10000` |
| `VITE_APP_TITLE` | Ana sayfadaki ürün adı. | Metin | `AW Center` |

## Kaynak kodda doğrulama

- [Django ayarları](../backend/awcenter/settings.py) ve [AI hizmeti sınırları](../backend/integrations/ai/config.py)
- [Manager bağlantı alanları](../scripts/manager/profile_runtime.py), [profil varsayılanları](../scripts/launcher/installation_profiles.py) ve [başlatıcı](../scripts/launcher/runtime.py)
- [Vite yapılandırması](../frontend/vite.config.ts), [HTTP istemcisi](../frontend/src/shared/api/http.ts) ve [API adresi](../frontend/src/shared/api/apiUrl.ts)
- [Compose servisleri](../docker-compose.yml) ve [dağıtım kontrolleri](../scripts/deployment_preflight.py)
