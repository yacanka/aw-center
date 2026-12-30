# AW Center coding agent rehberi

## Kaynak ve modül sınırları

- Django kaynakları `backend/`, Vue kaynakları `frontend/src/` altındadır. `backend/awcenter/` yalnız composition root, settings, root URL, ortak HTTP/güvenlik ve deployment kontrollerini barındırır.
- Compliance Documents için tek canonical aggregate `backend/compliance/` içindedir. Proje başına Django app, model veya route üretme. Her kayıt `orgs.Project` foreign key'i ile scope edilir.
- Kalıcı karar: Proje yönetiminin tek kaynağı veritabanıdır. Kimlik, grup, görünüm, modüller, entegrasyon ayarları, sertifika referansı ve roller `backend/orgs/` içinde tutulur. `backend/projects/` okuma ve yazma servislerini sağlar. Ürün koduna proje listesi, proje koduna bağlı koşul, statik eşleme veya proje ayar dosyası ekleme. Kodda yalnız desteklenen modüller, doğrulamalar ve izinli davranışlar tanımlanır. `slug` sabittir.
- Durable job kernel'i `backend/jobs/`; statik executor metadata kataloğu `backend/automations/catalog.py`; callable çözümleme composition root'u `backend/awcenter/job_executors.py` içindedir. `jobs` feature app'lerini import etmez.
- Vendor/integration adapterları ve HTTP/use-case yüzeyleri `backend/integrations/` altında kalır; JIRA application (Watcher, subtask, issue draft, doküman akışları ve kullanıcı içeriği) `backend/integrations/jira/` altında, mevcut `integrations` Django app'i içinde yönetilir; canonical API `/api/integrations/jira/`, capability/role domain `jira` değeridir. JIRA persistence başlangıç migration’ları doğrudan `integrations` app’ine aittir; eski `dcc` migration-only app’i yeni baseline’da bulunmaz. DOORS, Teamcenter veya DocProof için yeniden kök Django app oluşturma. Generic event bus, plugin framework veya yeni bir background-processing framework ekleme.
- Frontend composition ve route'ları `frontend/src/app/`; ortak HTTP/CSRF, hata, download ve küçük primitive'ler `frontend/src/shared/`; business UI/API/composable'ları `frontend/src/features/<feature>/` içindedir; JIRA yüzeyi `frontend/src/features/integrations/jira/` altındadır. Session bootstrap/guard `features/session/`, proje kataloğu `features/projects/` altındadır. Component/page doğrudan Axios/shared HTTP client import etmez; feature API veya composable kullanır.
- Kök `launcher.py` local setup/check/test/dev/offline-package akışlarına ek olarak Windows-native `prod` lifecycle'ını yönetir. `prod`; repository dışındaki explicit environment/TLS dosyası, statik IPv4, SQLite, tek ASGI server ve launcher-owned worker process'leri kullanır. Davranışı `scripts/launcher/`, testleri `scripts/tests/launcher/test_launcher*.py` içindedir.

- Compliance dashboard’daki “Accumulated pending days” kartı #126 kapsamında `SHOW_PENDING_DAYS = false` ile geçici olarak gizlidir. Gelecekte geri açılabilmesi için grafik kodunu, yardımcılarını, testlerini ve backend `pending_days` hesabı/API sözleşmesini silme; burndown ve Document release status görünür kalır.

- Masaüstü Manager Local/Prod profillerini kendi kaynak klasöründe çalıştırır. Manager’da paket denetimi ve kurulumu Kaynaklar eylemidir. Prod başlatma kontrolleri birbirinden bağımsızdır ve varsayılan olarak kapalıdır. Aşağıdaki zorunlu üretim kapıları bağımsız `launcher.py prod` komutunda geçerlidir. Manager tüm kurulu CPython yorumlayıcılarını venv için seçtirebilir. Projenin resmî destek ve CI hedefi 3.11.x olarak kalır.

## Arayüz ve tema sözleşmesi

- AW Center’ın birincil kullanım ortamı Windows masaüstüdür. Arayüz tasarımında ve kullanıcı akışlarını değerlendirirken önce masaüstü pencere boyutlarını, klavye ve fare kullanımını esas al. Mobil görünümü ikincil uyumluluk kapsamında doğrula.

- Yeni bir arayüz tasarlamadan veya mevcut bir arayüzü değiştirmeden önce [Naive UI ajan rehberindeki](docs/naive-ui-component-guide.md) seçim akışını kullan. Önce projedeki ortak bileşenleri ve kilitli Naive UI sürümünün hazır bileşenlerini incele. İhtiyacı karşılayan hazır çözümü kullan. Özel bir bileşen gerektiren durumda hazır seçeneklerin karşılayamadığı gereksinimi değişiklik özetinde belirt.

- Her dosya yükleme alanı hem sürükleyip bırakmayı hem de tıklayınca sistem dosya seçicisinin açılmasını destekler. Aynı kural düzeltme ve değiştirme alanları için de geçerlidir. Seçilen veya bırakılan geçerli dosyayı aynı doğrulama yolundan geçir ve yüklemeyi ya da ilk incelemeyi hemen, tek kez başlat. Ayrı bir yükleme veya ilk önizleme düğmesi koyma. İşlem sürerken yinelenen istekleri engelle. Hata halinde aynı dosyayı yeniden seçebilmeyi sağla. Dosya yüklemesini izleyen veri uygulama, yayımlama ve kullanıcı ayarlarına bağlı işlemlerin onaylarını koru. Her iki giriş yolunu test et.

- Certification Dashboard değişikliklerinde AW Center Vue arayüzünü ve Windows EXE’nin `frontend/src/viewer/` altındaki Vue arayüzünü aynı değişiklikte değerlendir ve ilgili davranışları senkron tut. Proje seçimi, dashboard bileşenleri, filtreler, grafikler, detay ve belge geçişleri için mümkün olduğunda ortak Compliance bileşenlerini ve modellerini kullan. EXE’nin ayrı SQLite veri kaynağı ve salt okunur yetki sınırını koru. Her iki arayüzü de ilgili testlerle doğrula ve EXE arayüzü değiştiğinde `build:viewer` ile Windows EXE şablonunu yeniden derle.

- Mevcut arayüz Naive UI temelli, ortak uygulama kabuğu içinde sade, okunabilir ve responsive iş ekranlarından oluşur. Yeni veya güncellenen sayfalar bu görsel bağlamı korur; bağımsız renk paleti, font veya ayrı tasarım konsepti oluşturma.
- Aynı akışın ekranlarını birlikte değerlendir. Certification Dashboard ile Compliance Docs gibi birbirine geçiş veren sayfalarda başlık ve eylem hiyerarşisini, araç çubuğu yoğunluğunu, yüzeyleri, kenar boşluklarını ve boş durumları ortak bileşen ve tema değerleriyle tutarlı uygula. Görsel bütünlüğü açık ve koyu temada sayfalar arasında geçiş yaparak doğrula.
- Tema kaynağı `frontend/src/app/App.vue` içindeki ortak `NConfigProvider` ve `app/services/theme.ts` tercih çözümlemesidir. Login dahil public sayfalar ve users altındaki kart, rol rozeti, tablo ve modal içerikleri aynı temayı miras alır. Sayfa içinde `lightTheme`, `:theme="null"` veya yerel marka rengi override'larıyla temayı ezme.
- Web ve Windows Viewer arayüzlerinde yazı ailesinin tek kaynağı `frontend/src/app/services/theme.ts` içindeki `APP_FONT_FAMILY` tanımıdır. HTML ve Naive UI bileşenleri aynı değeri kullanır. Başlıklarda, gövde metninde ve kontrollerde Naive UI tipografi hiyerarşisini kullan. Özel metin yerleşimlerinde boyut ve ağırlığı `useThemeVars()` üzerinden çözümle. Yazı ailesi ve font dosyası değişikliklerini ortak uygulama katmanında yap.
- Kontrollerde Naive UI bileşenlerini kullan. Özel yerleşim CSS'inde yüzey, metin, kenarlık, vurgu ve font değerlerini `useThemeVars()` üzerinden al; sabit beyaz/koyu yüzey veya temadan bağımsız renk ekleme. Mevcut responsive yerleşimi ve erişilebilir etkileşimleri koru.
- Tema değişikliklerini light ve dark modda, masaüstü ve mobilde doğrula; açılan dialog ve detay içeriklerini de kontrol et.

## Korunacak güvenlik ve API sözleşmeleri

- Browser authentication yalnız Django server-side session cookie'sidir. DRF varsayılanı `SessionAuthentication` + `IsAuthenticated`; unsafe istekler CSRF gerektirir. Browser credential'ını response body, local/session storage veya URL içine koyma.
- Password-reset request web process'inde mail göndermez: account-existence-neutral response, durable/fenced outbox, deterministic Message-ID, stable retry token timestamp ve notification-worker-only SMTP credential sınırını koru. Raw reset token'ını persist etme.
- Public endpoint yalnız bilinçli `AllowAny` kararı ve testle eklenir. Canonical browser API `/api/`; SPA `/app/`; health `/health/live/` ve `/health/ready/` altındadır. Eski alias route ekleme.
- API hata sözleşmesi `{ detail, code, ... }` ve mümkün olduğunda `request_id` içerir. `awcenter.api_errors` ve frontend `shared/api/apiError.ts` kullan; exception, credential, filesystem veya upstream ayrıntısı sızdırma.
- Upload'larda `awcenter.file_security` boyut, ad, uzantı, imza ve arşiv politikalarını uygula. Job input/output artifact'ları yalnız `PRIVATE_MEDIA_ROOT`, owner-scoped path, SHA-256 ve yetkili download view ile erişilir. `/media/` public değildir.
- Outlook attachment gibi cache-backed private download'larda URL/query credential üretme. Capability authenticated POST body'de taşınmalı; owner-bound, kısa ömürlü, tek kullanımlık olmalı ve payload SHA-256 indirme öncesi yeniden doğrulanmalıdır.
- Job değişikliğinde create endpoint, idempotency key, `automations.catalog` kind/queue/upload/timeout metadata'sı, claim lease/execution token, cancellation, monotonic progress, terminal CAS fencing ve artifact retention birlikte ele alınır. `transaction.atomic`/`select_for_update` ve stale-worker korumasını zayıflatma.
- Güncel Windows-native production'da `doors` queue, `DOORS_EXECUTABLE` veya `DOORS_DATABASE` tanımlandığında varsayılan olarak tek genel Windows worker tarafından çalıştırılır; `--exclude-doors` açık opt-out'tur. Static allowlist, disposable child process, timeout, cancellation, reconciliation ve SHA-256 artifact sınırlarını koru. Aynı kullanıcı oturumunda ikinci DOORS-capable worker'a izin verme.
- Compliance içe aktarma, belge yaşam döngüsü ve kişisel takip değişikliklerinde project scope, optimistic `version`, confirmation token, audit/history ve transaction sınırlarını koru. Model/service'i atlayan bulk update ile türetilmiş alanları bozma.
- Proje oluşturma, düzenleme, modül seçimi, içe ve dışa aktarma, sertifika, kapak kuralı ve güvenilen ağ kökleri yalnız aktif Superuser yetkisindedir. Dashboard kısıtını koru. Rol yöneticiliği katalog yazma hakkı vermez. Tekil ve toplu kayıt aynı doğrulama ve atomik yazma yolunu kullanır. Sürüm CAS, değişiklik geçmişi ve proje/modül yetkisini her istekte koru. Yeni modül sözleşmesinde Django, Vue, salt okunur EXE ve testleri birlikte güncelle. Genel API’de özel yapılandırma ve işleyici adlarını gösterme.

## Migration, dependency ve üretilmiş dosyalar

- Güncel production sözleşmesi aynı Windows kullanıcı oturumunda `launcher.py prod` + doğrudan TLS ASGI + ayrı SQLite/private-artifact state'idir. SQLite yerel NTFS üzerinde, repository/OneDrive/network share dışında, `DATABASE_CONN_MAX_AGE=0`, bounded busy timeout ve tek job worker ile kullanılır. Docker + fresh PostgreSQL 17 + Redis 7 sonraki olgunluk aşamasıdır. Shared/production database'i resetleme; backup al, forward-only migration ve forward-fix kullan.
- Normal model değişikliğinde mevcut migration'ı yeniden yazma; yeni migration üret. Migration baseline değişikliği ancak açık repository-wide görevde yapılır ve disposable local database yeniden oluşturulur. 28.12.2026 baseline’ı yalnız boş veritabanına kurulum içindir; önceki geliştirme şemaları için upgrade veya fake-migration yolu yoktur.
- Yeni kurulum boş proje kataloğuyla başlar. Migration, başlatma ve paketleme otomatik proje eklemez. İsteğe bağlı sürümlü JSON aktarımında önce farklar gösterilir ve yalnız açıkça seçilen projeler uygulanır. `check_project_registry` salt okunur kalır. Katalog dosyasını veya güvenilen ağ köklerini kurulum paketine ekleme.
- Python dependency kaynağı `requirements.in`, üretilen lock `requirements.txt`'dir. Güncelleme komutu `uv pip compile --python-version 3.11.5 --universal requirements.in -o requirements.txt`; lock'u elle düzenleme. Backend bağımlılıklarını kurmak için CPython 3.11.5 veya daha yeni bir 3.11 yama sürümü gerekir.
- Kullanıcının kalıcı kararı: geliştirme, test, CI ve production için desteklenen tek Python minor sürümü **CPython 3.11.x**'tir. `.python-version` bu hedefi seçer; minor sürüm hedefi yalnız kullanıcının açık talebiyle değiştirilir.
- Frontend dependency kaynağı `frontend/package.json` ve `frontend/package-lock.json`. Masaüstü Manager Local ve Prod için varsayılan olarak `npm i` kullanır, temiz kurulumda `npm ci` seçilebilir. Bağımsız launcher ve CI kurulumları `npm ci` kullanır. Kök `package.json` yalnız frontend script proxy'sidir.
- Secret, certificate, private key, endpoint credential veya gerçek kullanıcı verisi commit etme. `backend/.env` local ve git dışıdır; production değerleri process environment/secret manager'dan gelir.
- `frontend/dist/`, `frontend/test-results/`, `frontend/playwright-report/`, `backend/static/`, `backend/staticfiles/`, `__pycache__/`, `.venv/`, `.runtime/`, private/media dizinleri, SQLite dosyaları ve release evidence üretilmiş/local state'tir; kaynak gibi düzenleme veya commit etme.
- Gelecekteki container profilinin source'u read-only'dir; Django lifecycle'larının numeric non-root kimlik, dropped capabilities ve `no-new-privileges` sınırını koru. Her Compose lifecycle'ına yalnız ihtiyacı olan integration/mail environment'ını ve volume'u ver: notification worker private/template volume'u veya integration credential'ı; cleanup worker mail/integration credential'ı veya template volume'u; backend/local worker mail credential'ı almamalıdır.
- Windows-native production'da database, private artifact, TLS ve DOCX template yolları `%LOCALAPPDATA%\AWCenter` altındaki açık ve birbirinden ayrılmış host yollarıdır; development production database/private-media yolunu paylaşmaz. Gelecekteki container profilinde private artifact volume ve read-only template mount sınırları korunur.
- DOCX şablonları Windows'ta `%LOCALAPPDATA%\AWCenter\assets\sets\<asset-set-id>\document-templates`, container'da `/app/document-templates` altında tutulur. `CUSTOM_TEMPLATE_DIR` değerini kaynak ağacına veya yazılabilir özel dosya alanına yönlendirme.
- Üründe AI erişimi yalnız `integrations.ai` üzerinden uzak servise yapılır. `tools/demo-video/` bağımlılıklarını ve model dosyalarını ürün ortamından ve kurulum paketlerinden ayrı tut.
- Windows-native production yalnız `check --deploy`, pending-migration kontrolü, `collectstatic` ve `verify_frontend_artifact` kapılarından sonra açılır. Gelecekteki container profilinin ilk ingress'i ayrıca `run_release_smoke --stage core` ve `--stage notification` geçtikten sonra açılır; smoke komutunu upgrade/veri temizleme aracı olarak gevşetme.
- Gelecekteki container production image reference'ı mutable tag olamaz. `deployment_preflight.py`, CI release evidence, `verify_release_image.py` ve `repository@sha256:<digest>` zincirini container aşamasında koru.
- Dockerfile/Compose base ve infrastructure image digest'lerini veya CI action commit SHA pinlerini yalnız bağımlılık yükseltmesi olarak, deployment contract testleriyle birlikte değiştir; pinleri mutable tag/major referansa gevşetme.
- Gelecekteki Redis authentication'ını command argümanına taşıma; restricted config + non-root process ve authenticated healthcheck sözleşmesini koru. Nginx container health'ini hosta açılan bypass route'uyla değil, loopback aggregate readiness listener'ıyla ölç.

## Test yerleşimi

- Testleri katman bazında topla. Üretim modülleri test yardımcılarını içe aktarmasın. Test dizinleri kurulum paketlerinin dışında kalır.
- Django testleri `backend/tests/<uygulama>/test_*.py` altında, JIRA gibi alt alanlar `backend/tests/integrations/<alan>/` içindedir. Her Python test paketine `__init__.py` ekle. Mimari ve dağıtım testleri `architecture/` ve `deployment/`, ortak yardımcılar `fixtures/` altındadır. `backend/` içinde `python manage.py test` tümünü keşfeder.
- Frontend testleri `frontend/tests/` altında `unit/<özellik>/`, `contracts/`, `e2e/` ve `viewer-e2e/` olarak ayrılır. Ortak örnek verileri `fixtures/` içinde tut. Node sözleşmeleri `test-*.mjs`, Vitest sözleşmeleri `*.test.mjs` kullanır.
- Araç testleri `scripts/tests/{launcher,manager,packaging,release}/test_*.py` içindedir. Tümü için kökten `python -m unittest discover -s scripts/tests -t .` çalıştır. Ayrıntılar [test stratejisinde](docs/testing-strategy.md).

## Çalışma ve doğrulama

Repository kökünden temel kapılar:

```bash
python launcher.py check
python launcher.py test
python launcher.py prod --help
```

Değişiklik kapsamına göre exact kontroller:

```bash
# Backend (backend/ içinden)
../.venv/bin/python manage.py check
../.venv/bin/python manage.py makemigrations --check --dry-run
../.venv/bin/python manage.py migrate --check
../.venv/bin/python manage.py test tests.compliance
../.venv/bin/python manage.py check_project_registry

# Frontend (repository kökünden)
npm --prefix frontend run format:check
npm --prefix frontend run typecheck
npm --prefix frontend run test:ci
npm --prefix frontend run test:e2e
npm --prefix frontend run build

# Launcher ve release metadata
.venv/bin/python -m unittest scripts.tests.launcher.test_launcher scripts.tests.launcher.test_launcher_jobs scripts.tests.release.test_release_metadata
```

- Model değişikliğinde PostgreSQL üzerinde `migrate --check` ve `makemigrations --check --dry-run` çalıştır.
- Session/route erişimi değişikliğinde backend auth/CSRF testleri ile frontend session, access ve route testlerini birlikte çalıştır.
- Playwright Chromium'u ilk local E2E kullanımından önce `frontend/` içinde `npx playwright install chromium` ile kur. CI browser kurulumunda `npx playwright install --with-deps chromium` kullan; browser binary'sini repository'ye ekleme.
- Frontend artifact/static/container değişikliğinde build sonrası `backend/` içinde `../.venv/bin/python manage.py collectstatic --clear --noinput` ve `../.venv/bin/python manage.py verify_frontend_artifact` çalıştır.
- Windows production değişikliğinde launcher testleri, production system check'leri, frontend build/collectstatic/artifact verification, SQLite concurrency ve Windows worker/DOORS adapter testlerini birlikte doğrula. Container profili değişikliğinde ayrıca `backend/Dockerfile`, `docker-compose.yml`, Nginx, CI, preflight, image verification ve deployment contract testlerini çalıştır.
- Çalıştırılmayan veya çevre yüzünden başarısız kalan kontrolü ve kalan riski açıkça raporla.

## Kullanıcı tercihleri ve içerik

- Kalıcı karar: `%LOCALAPPDATA%\AWCenter` altında yalnız çalıştırma, doğrulama veya kurtarma sırasında yeniden okunacak verileri tut. Kurulum indirmelerini ve paketleme ara çıktılarını işlemle birlikte temizle. Çevrimdışı paket hazırlığı yalnız bir eksik hazırlığı sürdürebilir; tamamlanınca son doğrulanmış çıktının küçük kaydı yeterlidir. Kullanıcının dışa aktardığı paketleri seçtiği konuma yaz. Yedek saklama sınırlarını uygularken etkin veritabanını, özel dosyaları ve çözümlenmemiş kurtarma verilerini koru.
- Kullanıcıya gösterilen tüm tarihleri `dd.MM.yyyy`, saatleri 24 saat biçiminde ve `Europe/Istanbul` (UTC+3) saat diliminde sun. Takvim tarihlerini saat dilimi dönüşümüyle kaydırma. API, storage, vendor payload ve date-picker value formatlarında ISO sözleşmesini koru; yalnız sunum biçimini TR standardına çevir. Frontend ortak biçimleyicileri `shared/utils/time.ts` içindedir.

- AW Center ilk kez ürün olarak kullanılacak; bu ayrım/taşıma kapsamında eski API uyumu ve alias gerekmez. Yeni başlangıç şemasından sonraki değişikliklerde veriler ve migration geçmişi korunur.
- UserPreferences yalnız tercihlerdir. JIRA kayıtlı listeleri integrations.JiraUserContent içinde owner-scoped saklanır; session/user administration response'una içerik ekleme.
- Görünüm reseti theme, has_particles, items_per_page, compact_view ve Watcher görünümünü sıfırlar; kayıtlı içerikleri, dil/timezone, bildirim/abonelik/gizlilik değerlerini ve diğer extra_settings anahtarlarını korur.
- İçerik JSON yazmaları version CAS kullanır; SQLite üzerinde yalnız select_for_update korumasına güvenme. User save signal'ı tercih/içerik kaydetmez.
