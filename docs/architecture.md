# AW Center hedef mimarisi

Bu belge mevcut production contract'ın canonical açıklamasıdır. Tarihsel review ve refactoring snapshot'ları karar kaynağı değildir.

## Mimari hedef

AW Center tek deployable Django/Vue uygulamasıdır. Modüler monolith sınırları
korunur; ayrı process gerektiren işler launcher-owned worker lifecycle'larına
ayrılır. Güncel production aynı Windows cihaz ve kullanıcı oturumunda
`launcher.py prod`, doğrudan TLS ve ayrı SQLite state'iyle çalışır. Windows'a
bağımlı DOORS işleri aynı genel worker tarafından yürütülür. Linux container,
PostgreSQL ve Redis sonraki olgunluk aşamasıdır.

Temel ilkeler:

- Bir business aggregate'in tek model ve davranış sahibi vardır.
- Project scope URL, database relation ve authorization policy'de açıkça taşınır.
- HTTP request process'i uzun süren işi çalıştırmaz; durable job oluşturur.
- Feature executor'ları job kernel'ine import edilmez; composition root static catalog'dan çözer.
- Browser ve machine identity aynı authentication kanalını paylaşmaz.
- Private artifact hiçbir static veya unauthenticated file route'undan sunulmaz.
- Production release source'u değiştirilmez; runtime state repository dışında,
  sürümden bağımsız ve açıkça yapılandırılmış dizinlerdedir.

## Runtime topolojisi

```text
Windows browser
    │ HTTPS, same-origin session + CSRF
    ▼
launcher.py prod
    ├── Uvicorn/Django :443 ── /app, /api, /health
    ├── SQLite ─────────────── business state, audit, jobs, leases
    ├── file cache ─────────── process-shared ephemeral state
    ├── general job worker ─── local + isteğe bağlı DOORS queue
    ├── notification worker
    ├── cleanup worker
    ├── collected static ───── built Vue artifact
    └── private media ──────── owner-scoped input/output artifact
```

Uvicorn yalnız launcher'a açıkça verilen static IPv4 adresine bind edilir. TLS
certificate/private key repository dışında tutulur; certificate seçilen IPv4'ü
SAN olarak taşımalıdır. `/media/` public static route değildir. Gelecekteki
container ingress'i `/internal/` ve `/media/` yollarını ayrıca kapalı tutar.

Process sınırı yalnız command ayrımı değildir; secret ve filesystem capability'si de daraltılır:

| Lifecycle | Ek environment | Erişim |
|---|---|---|
| `backend` | Browser/API integration ayarları | SQLite, private artifact `rw`, DOCX `ro` |
| `worker` | Local executor ve isteğe bağlı DOORS ayarları | SQLite, private artifact `rw`, DOCX `ro` |
| `notification-worker` | Mail transport | SQLite |
| `cleanup-worker` | Retention ayarı | SQLite, private artifact `rw` |

Güncel Windows profilinde process'ler aynı production env dosyasını okur; uygulama
seviyesindeki sorumluluk sınırları yine korunur. Tek DOORS-capable worker dosya
kilidiyle zorlanır. SQLite yerel NTFS üzerinde, repository/OneDrive/network share
dışında ve `CONN_MAX_AGE=0` ile kullanılır. Repository dışındaki file cache geçici
JIRA session state'ini web ve worker arasında paylaşır. Başlangıç kontrolleri ve
JIRA oturum işlemleri aynı cache politikasını uygular: Windows-native production
repository dışında mutlak bir file cache dizini, container production Redis
gerektirir. Production JIRA credential'ı explicit Fernet anahtarıyla şifrelenir;
owner scope, TTL ve logout temizliği her iki profilde de korunur.
Container profilinde secret ve volume
capability'leri process başına daha dar biçimde ayrılmaya devam edecektir.

### Windows Manager ve dosya izinleri

Manager giriş noktası `ProfileWindow` sınıfını açar. Local ve Prod form
alanlarını `scripts/manager/profile_forms.py` oluşturur. Pencere, profil
seçimini ve görev olaylarını yönetir. Ayrı `ManagerWindow` sınıfının yerleşimi
`view_layout.py`, Tk bileşenleri `view_widgets.py`, görsel ayarları
`view_theme.py` içindedir. Yeni Manager modüllerini kaynak paketine dahil
etmek için `payload.MANAGER_SOURCE_FILES` listesini de güncelle.

`scripts/launcher/windows_security.py` yalnız Win32 türlerini ve çağrı
imzalarını tanımlar. `installation_permissions.py` dosya kimliğini ve sahibini
doğrular, izin politikasını uygular ve işlem sonunda kaynakları serbest
bırakır. İzin değişikliği ve son doğrulama aynı açık dosya üzerinden yapılır.

## Backend sınırları

| Modül | Sorumluluk | Bağımlılık kuralı |
|---|---|---|
| `awcenter` | Composition root, settings, root URLs, health, logging, API/file security | Feature business logic'i barındırmaz |
| `compliance` | Compliance belgeleri, içe aktarma, durum geçişleri, geçmiş ve kişisel takip | Project'e FK ile scope edilir; project app'i yoktur |
| `projects` | Katalog sorguları, doğrulama, sürüm denetimi ve dosya aktarımı | Desteklenen iş akışları kodda tanımlıdır |
| `orgs` | Proje, grup, modül, entegrasyon, sertifika ve rol kayıtları | `Project` tüm proje ilişkilerinin ortak kimliğidir |
| `jobs` | Durable job state, leases, fencing, private artifact lifecycle | Feature package import etmez |
| `automations` | Executor metadata catalog ve ECR workflow use-case'leri | Generic workflow/event framework değildir |
| `management_reports` | Owner-private immutable portfolio snapshots, weekly comparisons and authenticated PDF output; canonical compliance reads and project-role checks | Does not own compliance models or bypass project scope |
| `attention` | Kullanıcının action/decision görünümü | Domain aggregate'lerini sahiplenmez |
| `integrations` | Vendor transport/session adapterları ile DOORS, Teamcenter ve DocProof HTTP/use-case yüzeyleri | Credential response/log üretmez; vendor başına kök Django app oluşturmaz |
| `integrations.jira`, tools | Domain HTTP adapterı, validation ve executor | Kernel'e ters bağımlılık oluşturmaz |
| `users` | Browser session, users, invitations, preferences ve password-reset outbox | SMTP web process'ine verilmez |

`backend/tests/architecture/test_awcenter.py`, production import graph'ini, jobs kernel bağımsızlığını, kaldırılmış runtime package'larını, browser auth sınırını ve canonical URL yüzeyini fitness function olarak kilitler.

Yüklenen dosyanın SHA-256 özeti için `awcenter.file_security.calculate_upload_sha256`
kullanılır. Yardımcı, dosyayı baştan itibaren parçalar halinde okur ve okuma
konumunu sıfırlar. Saklanmış özel dosyaları açarken beklenen özetle doğrulama
sorumluluğu `awcenter.private_files.open_verified_private_file` içinde kalır.

### Merkezi AI ve asistan sınırı

`integrations.ai` immutable mesaj/configuration/policy sözleşmeleri, stateless
`complete_text`/`complete_json` ve bounded HTTPS transport'u içerir. Bağımlılık yönü
feature → client → transport'tur; çekirdek Django request, kullanıcı/project,
assessment, assistant veya job modüllerini import etmez. Prompt, domain şeması ve
yetki çağıran feature'da kalır. `integrations.assessment` mevcut DDF/Watcher çağrı
ve hata sözleşmesini bu client'a uyarlar; ayrı konuşmalar arasında history veya
mutable HTTP session paylaşılmaz.

AI transport, diğer entegrasyonlarla ortak `integrations.tls` altyapısını
kullanır; bu modül iş mantığı veya Django bağımlılığı içermez. AI sınır testi
bu ortak modülü de denetler: iş modülleri, kullanıcı modelleri, jobs ve Django
bağımlılıkları TLS üzerinden dolaylı olarak da çekirdeğe taşınamaz.

`integrations.assistant` salt okunur yetkili rehber kataloğu, bounded bağlam,
prompt, sonuç doğrulaması ve authenticated catalog/chat endpoint'lerini sahiplenir.
Model yalnız o request'in yetkili kimliklerini önerebilir; backend bunları
canonical route kartlarına çözer. Yanıt düz metindir, model URL/kod/callable
çalıştırılmaz. Asistan gerçek belge/iş kayıtlarına erişmez ve iş başlatmaz.
Configuration durumunu gösteren `ai-chat` Integration Hub girdisi canlı probe
yapmaz; yerel `ai` toolkit'inden ayrıdır. Aile seçimi, API limitleri ve yeni
tüketici/rehber ekleme akışı [ai-assistant.md](ai-assistant.md) içindedir.

## Project ve compliance aggregate'i

Belge ve içe aktarma uç noktaları proje erişimini `compliance.project_scope.ProjectComplianceMixin`
üzerinden denetler. `compliance.import_views` Excel ve DOORS için ortak yanıt
alanlarını üretir. DOORS çıktısı her istekte bir kez doğrulanır. Onay isteği
dosyayı yeniden doğrular ve proje yazma kilidini almadan önce sütunları eşler.
Kilit altında güncel kayıtlarla plan yeniden hesaplanır ve onaylanan planla
karşılaştırılır.

Belge listeleme sorgusu ve istemciye bildirilen filtre seçenekleri
`compliance.document_filters` içinde aynı alan tanımlarını kullanır.
`compliance.urls` belge işlemlerini `api`, numaralandırmayı `numbering_views`,
dashboard sorgularını `dashboard_views`, belge geçişlerini `lifecycle_views`,
kişisel takibi `follow_views` üzerinden bağlar. Excel ve DOORS için ortak
`import_groups.expand` satır ve satır içi konum bilgisini hata raporuna kadar korur.

`orgs.Project` ve ilişkili tablolar proje kataloğunun tek kaynağıdır. Proje kodu (`slug`) kalıcıdır. Grup, sıra, etiket, etkin modüller ve entegrasyon eşlemeleri veritabanından okunur. Kod yalnızca desteklenen modülleri, izin verilen işlem türlerini ve davranışlarını tanımlar. Yeni bir projeye mevcut işlevleri atamak için sürüm dağıtımı gerekmez.

[Proje yönetiminde](private-workflow-configuration.md) elle kayıt ve seçili JSON aktarımı aynı doğrulama ve yazma yolunu kullanır. Yönetim, Dashboard User grubunda bulunmayan etkin superuser hesaplarıyla sınırlıdır. Eski sürümle yazma reddedilir ve başarılı işlemler kaydedilir. Kullanıcı kataloğu yalnız etkin ve erişilebilen projeleri gösterir. Katalog aktarımı kullanıcıya rol vermez.

Compliance kayıtları tek `compliance.ComplianceDocument` tablosundadır ve `project` foreign key'i taşır. Kapak, durum geçişleri ve içe aktarma geçmişi aynı uygulamada saklanır. `DocumentFollow` kullanıcı ile belgeyi eşleştirir. `RevisionCheck` her takip için teknik belge ve kapak revizyonlarının dış kaynak sonuçlarını ayrı tutar.

**Proje özellikleri** veritabanındaki `ProjectCapability` kayıtlarıyla belirlenir. `certification` dokümanları ve organizasyonu birlikte açar. `compliance` ve `organization` ayrı yetki alanlarıdır. Bağlı proje sorumluları dokümanları otomatik okuyabilir. Bir işlem için ilgili projenin etkin olması, gereken özelliklerin tamamının açık olması ve kullanıcı yetkisinin uygun olması gerekir. Toplu işlem tek projeyle sınırlıdır.

Projeye bağlı Excel, Word ve PowerPoint işlemleri `office` gerektirir. Ortak kişi dizinine Excel yükleme kendi izinleriyle çalışır. DOORS aktarımı için `doors`, JIRA işlemleri için `jira` gerekir. Revizyon sorguları ve otomatik takip `docproof` ve `teamcenter` kaynaklarını her proje ve kullanıcı için ayrı değerlendirir. Katalog aktarımı ve Viewer proje listesi seçim amacıyla birden fazla proje içerebilir.

Compliance Excel ve DOORS içe aktarmaları aynı önizleme ve onay akışını kullanır. Birden fazla kayıt içeren aktarımda bir kayıt kimliği seçili projede doğrulanamazsa önizleme durur. Başka bir projedeki kimlik ile bulunamayan kimlik aynı hatayı verir. Kimlik düzeltildikten sonra dosya yeniden önizlenir. Teknik belge numarası, numarasız belgelerde ise normalize ad, proje, şirket ve tam panel kümesi içinde benzersizdir. `panel_key` sıralı panel kimliklerinden türetilir. Panelsiz kayıtların anahtarı boştur. Panel adı değişikliği, üyelik sırası ve ATA seçimi kimliği değiştirmez. İsteğe bağlı `company` en fazla 128 karakterlik tek satır metindir. Karşılaştırmada `strip().casefold()` uygulanır. Boş şirket yalnızca boş şirketle eşleşir. Aynı belgeyi tarif eden satırlar birleştirilir. Numarasız kayıt aynı şirket ve panel kümesinde tek anlamlı ad eşleşmesiyle numara kazanabilir. Kapak paylaşımı proje kapsamında kalır.

Bir Excel satırı veya DOORS objesi tek şirket belirtir. Belge numarası satırlarının tamamı boş veya `TBD` ise belgeler adlardan çıkarılır. Gerçek numaralar arasında `TBD` bulunduğunda o konumdaki belge adıyla eşleştirilir. Boş ara satır hata sayılır. UUID ile düzenlenen Excel satırında şirket değişikliği aynı belgeye uygulanır. Sütun yoksa mevcut şirket korunur, eşlenmiş boş hücre şirketi temizler. Hedef şirkette kimlik çakışması önizlemede reddedilir.

Belgeyi başka bir ortak kapağa bağlarken önce yalnız kapak numarasını kaydet. Hedef kapağın revizyonunu değiştirmek için bağlantı kurulduktan sonra hedefin güncel sürümünü kullan. Eski kapağın sürümü hedefte geçerli sayılmaz. Düzenleyicide yalnız kapak numarası temizlenirse revizyon korunur. Revizyonu temizlemek için ilgili alanı ayrıca boşalt. Boş revizyon için `null` ve boş metin eşdeğerdir. Onaylı içe aktarma hedef kapağı ve etkilenen belgeleri ayrıca doğrular.

Excel ve DOORS onayında süresi dolmuş imza `COMPDOC_IMPORT_PREVIEW_EXPIRED`, geçersiz imza `COMPDOC_IMPORT_PREVIEW_INVALID`, uyuşmayan kaynak veya eşleme `COMPDOC_IMPORT_PREVIEW_MISMATCH` koduyla reddedilir. Onay eksikse `COMPDOC_IMPORT_CONFIRMATION_REQUIRED` döner. Süre aşımı veya sürüm uyuşmazlığında arayüz önizlemeyi bir kez yeniler ve yeniden onay bekler. Proje değiştiğinde eski projenin taslağı, önizlemesi ve geç gelen yanıtları yeni projede kullanılmaz.

Compliance Manager ve Superuser, seçili projede tek belgeyi onayla kalıcı olarak silebilir. `DELETE /api/projects/<slug>/compliance-documents/<uuid>/` isteği güncel `version` ve URL ile eşleşen `confirm_document_id` gerektirir. Açık numara tahsisi veya sürüm çakışması silmeyi engeller. Belge geçmişi, `DocumentPurgeAudit`, kapak ve tamamlanmış numara tahsisleri korunur. İş akışı olayları, panel ve ATA bağlantıları, kişisel takipler ve karşılaştırma sonuçları belgeyle birlikte silinir.

Kişisel takip, projeyi okuyabilen ve Aksiyon Merkezi erişimi olan kullanıcılar içindir. Belge ayrıntılarında takip açılıp kapatılabilir. Bu tercih belge sürümünü, değişiklik geçmişini veya Excel’deki harici sorumlu metnini (`responsible`) değiştirmez. Dashboard User ve salt okunur Windows görüntüleyicisi takip başlatamaz.

- Oturum açıldığında, takip değiştiğinde ve uygulama açıkken 30 dakikada bir teknik belge ve kapak numaraları kullanıcının kendi bağlantılarıyla kontrol edilir. Belge tablosundan elle de sorgu yapılabilir. Aynı numarayı paylaşan takipler için her kaynağa bir kez başvurulur.
- DocProof’ta yayımlanmış veya Teamcenter’da `Released` durumundaki revizyon, AW Center değerinden farklıysa takipçiye bildirim gösterilir. AW Center alanının boş olması da fark sayılır. `In Work` sonuçları bildirim oluşturmaz. Yerel numara veya revizyon değişince ilgili sonuç temizlenir. Şirket değişikliği yalnız ilgili belgenin teknik revizyon sonucunu temizler. Yeni farkın gösterilmesi için yeniden sorgu gerekir.
- Revize hedef tarihi varsa o tarih, yoksa ilk hedef tarihi esas alınır. Teslim tarihi boşsa ve hedef tarihi geçmişse Aksiyon Merkezi takipçiye sorumlulara e-posta göndermeyi önerir. Uygulama taslak oluşturmaz ve e-posta göndermez.
- Proje erişimi kalkarsa takip kontrolleri ve bildirimler durur. Takibi bırakmak o kullanıcının kayıtlı karşılaştırmalarını siler.

Belge numarası veya numara yoksa belge adı hücresindeki satırlar belge sayısını belirler. Tek adı birden çok belge paylaşabilir. Dolu issue listesi her belge için bir değer gerektirir. Eşlenen panel ve ATA sütunları belgenin güncel üyeliklerini verir. Kapak, ATA ve document issue sütunları eşlenmediğinde önceki değerler korunur. Eşlenen sütunda belgenin bütün değerleri boşsa alan temizlenir. Çelişen tek değerli alanlar ilgili belgeyi durdurur. Diğer geçerli belgeler aktarılabilir.

AW Center Excel çıktısı belge UUID’sini ve `record_version` değerini içerir. Eski sürümlü bir satır mevcut belgeyi, kapak revizyonunu veya panel üyeliklerini değiştirecekse belge grubu reddedilir. Aynı dosyanın değişiklik gerektirmeyen satırları yeniden aktarılabilir. Sürüm alanı bulunmayan kaynaklarda eşzamanlı değişiklik denetimi önizlemeden itibaren uygulanır. Eşlenmiş bir hücre Excel hatası veya sonucu kaydedilmemiş formül içeriyorsa ilgili belge grubu reddedilir.

Organizasyon kataloğu proje ve normalize ad başına bir panel tutar. Bir panel birden fazla ATA içerebilir ve bir belge birden fazla panele bağlanabilir. Excel ve DOORS belge aktarımlarında sayısal ATA kodları `XX-XX` biçimine dönüştürülür. Rakam içermeyen `Hardware` veya `Software` gibi ATA değerleri yazıldığı biçimde, baştaki ve sondaki boşluklar kaldırılarak saklanır. Kesin eşleşen ATA'lar ilgili panele bağlanır. Belirsiz veya katalogla çelişen ATA'lar belge üzerinde boşta saklanır ve önizleme uyarısı oluşturur.

Varsayılan `to_be_issued` ve `airworthiness_review` kodları değiştirilmeden `In Design` ve `Aw Review` olarak gösterilir. Hedef tarihi bulunmayan varsayılan In Design kaydı `In Design (date missing)` etiketi alır; gecikme hesaplaması revize hedefi önceleyerek Türkiye takvim gününü kullanır. Kullanıcıların özel durum etiketleri, kayıtlı katalog verisi ve audit geçmişi değiştirilmez. Compliance tarih görünümleri ve Excel tarih hücreleri `dd.MM.yyyy` kullanır; API ve date-picker kayıt değerleri ISO kalır.

Önizleme salt okunurdur. `panel_changes` önerilen katalog eklemelerini, `warnings` eşleşmemiş ATA’ları, farklı kaynak satırlarında tekrar eden kapakları ve ortak kapak revizyonunun bağlı belgelere etkilerini gösterir. Onay, panel durumunu yeniden doğrular ve katalog ile belgeleri tek transaction içinde kaydeder. Doğrudan katalog düzenleme ve bağımsız panel içe aktarma organization manager rolü gerektirir.

Belge kimliği kısıtları ilk kurulumda oluşturulur. `python manage.py check_compliance_identity` komutu olası çakışmaları belge UUID'leriyle raporlar.

Excel import gerçek worksheet koordinatlarını dataframe tahsisinden önce kontrol
eder; 100 sütun ve yapılandırılmış satır sınırı uygulanır. Başlık adayları yalnız
başlık olarak, veri ise tek workbook üzerinden en fazla `limit + 1` satırla okunur.
Koordinat kontrolü iki desteklenen başlık konumunu hesaba katar; uzak satırlardaki
veri ve sahte worksheet dimension bilgisi sessizce kesilmez, erken reddedilir.
Parsing write lock öncesindedir. Confirm sırasında project/version/fingerprint
kontrolleri ve mevcut document/cover lock kapsamı korunur; yalnız dar identity
metadata stream edilir, eşleşen payload'lar hydrate edilir. Preview duplicate
doğrulaması satır başına sorgu yerine project-scoped snapshot kullanır. Başarılı
ve partial audit tamamlanması business değişiklikleriyle aynı transaction'dadır;
başarısızlık audit'i rollback sonrasında yazılır. Ani process kapanması hâlâ
`processing` audit bırakabilir; yeni bir recovery framework eklenmemiştir.

Project URL scope'u açıktır:

```text
/api/projects/<project_slug>/organization/
/api/projects/<project_slug>/compliance-documents/
```

Authorization her request'te URL project'i, object project'i ve `ProjectRoleAssignment` rolünü birlikte doğrular. Dahili işlem ve şablon bilgileri kullanıcı kataloğuna açılmaz.

## Durable job ve automation composition'ı

`jobs` aşağıdaki çekirdek sözleşmelere sahiptir:

- owner-scoped job ve immutable event geçmişi;
- idempotency key + input SHA-256 eşitliği;
- queued → running claim için row lock;
- her claim'de benzersiz execution token ve süreli lease;
- ayrı heartbeat ile lease renewal;
- cancellation intent ve monotonic progress;
- terminal state ve output publish için token-fenced compare-and-set;
- expired lease recovery ve yeni token;
- private output + yetkili download + retention.

JIRA taslağı yayımlanana kadar temizlik işlemi kaynak işi ve taslağa bağlı son yayın işini korur. Böylece inceleme, uzlaştırma ve toplantı tutanağından alt görev üretme işlemleri kaynak dosyalarına erişebilir. Yayımdan sonra hem işin tamamlanmasının hem de yayının üzerinden `JOB_ARTIFACT_RETENTION_DAYS` kadar süre geçmesi gerekir. Yayımlanmayan taslakların dosyaları otomatik olarak silinmez.

Sunum veya slayt değiştirilirken eski dosyanın göreli yolu ve SHA-256 özeti aynı işlem içinde `pptxgallery.PendingPresentationDeletion` tablosuna kaydedilir. Commit sonrasındaki ilk silme ve temizlik çalışanının tekrar denemeleri aynı yol, referans ve içerik kontrollerini kullanır. Kilitli veya hâlâ kullanılan dosyalar sonraki turda yeniden değerlendirilir. İçeriği veya yolu değişen dosya korunur ve eski silme isteği kapatılır.

Yeniden dönüştürmede aynı kullanıcı, anahtar ve girdilerle tekrarlanan istek mevcut işi döndürür. Daha sonra yapılan bir dönüştürmenin durumunu ve sunum bağlantısını değiştirmez.

Disposable executor feature kodu başlamadan önce bir process ağacı sınırına alınır.
POSIX'te ayrı session/process group; Windows'ta parent-owned, non-inheritable
[kill-on-close Job Object](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
kullanılır. Startup gate Windows assignment tamamlanmadan feature import/execution
çalıştırmaz. Timeout, cancellation, crash ve normal completion sırasında kalan
descendant'lar sonlandırılır; artifact digest/publication öncesinde ağacın çıkışı
sınırlı süreyle doğrulanır. Çıkış doğrulanamazsa output yayımlanmaz; dış write işi
otomatik retry yerine reconciliation gerektirir. Lease/token fencing korunur.

Parent, her isolated execution için
`PRIVATE_MEDIA_ROOT/.scratch/jobs/<owner>/<job>/<execution-token>` altında özel
bir geçici dizin açar. Child'ın Python `tempfile` konumu ve `TMPDIR`/`TEMP`/`TMP`
değerleri feature import'larından önce bu dizine yönlendirilir. Parent, çıktı
yayımlandıktan ve process ağacının kapandığı doğrulandıktan sonra dizini temizler;
timeout, cancellation, crash ve startup failure yolları da aynı sahipliği korur.
Retention yalnız bu kökün altındaki eski, artık geçerli bir execution token'ına
bağlı olmayan dizinleri temizler. Çalışan veya iptal bekleyen claim'in lease'i
sona ermiş olsa da recovery token'ı bırakana kadar dosyaları korunur; symlink ve
tanınmayan dizinler izlenmez. Önceki sürümlerin OS temp dosyaları taranmaz.

Executor metadata'sının tek kaynağı `automations.catalog.EXECUTOR_CATALOG`'dur.
Her kayıt `kind`, dotted callable path, `queue`, upload policy ve timeout içerir.
Normal worker `local` allowlist'ini; development ve Windows production'da DOORS
etkinse varsayılan olarak ayrıca `doors` allowlist'ini composition root üzerinden
çözer. Her iki runtime'daki `--exclude-doors` açık opt-out'tur.
Böylece job kernel feature koduna, feature kodu da worker implementation'ına bağlanmaz.

JIRA taslağı yalnızca kullanıcıya ait, tamamlanmış bir toplantı tutanağı işinden
üretilir. Özel raporun SHA-256 değeri taslak oluşturulmadan önce doğrulanır.

### ECR workflow

ECR feature sözleşmesi owner-scoped `GET/POST /api/workflows/ecr/` collection ve `GET /api/workflows/ecr/<uuid>/` detail yüzeyidir. `Idempotency-Key` isteyen create, bounded PDF'yi private source ve immutable review snapshot'ına dönüştürür. Review sonucu aynı endpoint'te örtülü değiştirilmez; `POST .../approve/` ve `POST .../reject/` güncel optimistic `version` ile ayrı transition'lardır.

`POST .../publish/` ve `POST .../resume/` yeni attempt için kullanıcının ephemeral JIRA session'ını ve `Idempotency-Key` header'ını zorunlu tutar; credential job payload/database'e kopyalanmaz. Approved version, project set ve owner server-owned `automations.publish_ecr_jira` job'una fence edilir. Provider sonucu belirsizse aggregate ve job `reconciliation_required` durumuna geçer; otomatik retry yoktur. Provider marker/state doğrulandıktan sonra yalnız explicit, yeni idempotent resume attempt'i ilerler. Frontend'in canonical route'u `/app/task/ecr`'dir; client-owned orchestration veya legacy/compatibility route bulunmaz.

### JIRA subtask ve Watcher reminder

Subtask Creator'ın manual ve Excel girişleri `/api/integrations/jira/subtasks/` altında birleşir. HTTP katmanı parent issue, project capability, DCC operator rolü ve canlı/sanitize edilmiş JIRA create metadata'sını doğrular; Excel yalnız bounded ilk sheet'ten credential-free JSON plana normalize edilir. `dcc.create_jira_subtasks` local durable job'ı her satır için owner/idempotency tabanlı marker arar, yalnız eksik kaydı oluşturur. Provider sonucu belirsizse job `reconciliation_required` olur ve aynı marker planını koruyan explicit resume gerekir.

Watcher, `POST /api/integrations/jira/records/{id}/reminder-draft/` çağrısıyla tek bir taslak hazırlar. Sunucu oturum, kayıt sahibi veya atanmış kullanıcı, proje kapsamı, operatör rolü ve `version` denetimlerini uygular. Yalnızca yetkili istemciye açık alt görevlerin tekilleştirilmiş geçerli adreslerini, konuyu ve ileti alanlarını `Cache-Control: private, no-store` ile döndürür. Eski `reminders/` gönderim uç noktası kaldırıldı.

Web uygulaması HTML ve düz metni panoya kopyalar, ardından alıcıları ve konuyu `mailto:` ile varsayılan istemciye iletir. Outlook’un açılışı ve gönderim doğrulanamaz. Kopyalama başarısız olursa veya bağlantı 2.000 karakteri aşarsa açma isteği yapılmaz. Kullanıcı hemen yeniden deneyebilir. Taslaklar `JiraReminderDelivery` kaydı oluşturmaz ve saatlik gönderim sınırını tüketmez.

Ortak mail adapter'ında `EMAIL_TIMEOUT` varsayılan 10 saniyelik socket bekleme sınırıdır; değer pozitif, en fazla 30 saniye ve notification lease'inden kısa olmalıdır. Bu sınır DNS çözümlemesi veya tüm SMTP konuşması için toplam süre garantisi değildir. Worker her kuyrukta mevcut batch sayısı sınırını koruyarak kayıtları gönderimden hemen önce tek tek claim eder; sırada bekleyen kayıtların lease'i tüketilmez. Her kayıt aynı turda en fazla bir kez denenir; lease/retry süresi tur içinde dolsa da yeniden seçilmez. Timeout `MAIL_DELIVERY_TIMEOUT` ile mevcut retry akışına girer; Message-ID ve password-reset link'i korunur. Süresi dolmuş veya değişmiş lease ile gönderim başlatılmaz ve terminal sonuç yazılmaz. SMTP kabulünden sonra bağlantı kaybolursa retry yineleme riski taşır; stable Message-ID tam olarak bir kez teslim garantisi vermez.

`run_notification_worker` parola sıfırlama isteklerini ve daha önce kuyruğa alınmış JIRA hatırlatmalarını işler.
`backend/integrations/mail_delivery.py` sıradaki uygun kayıtları kilitler,
süreli gönderim hakkı verir ve sonuç yazarken aynı hakkın hâlâ geçerli olduğunu
denetler. Her modül kendi sorgusunu ve sırasını belirler. Alıcı denetimi, içerik,
iptal gerekçeleri ve yeniden deneme kararı ilgili bildirim modülünde kalır.

## Authentication ve authorization

Browser sözleşmesi:

- Django server-side session cookie `HttpOnly`'dir.
- `GET /api/session/` anonymous/authenticated state'i verir ve CSRF cookie hazırlar.
- Login/logout unsafe method olduğu için CSRF korumalıdır.
- DRF default authentication `SessionAuthentication`, permission `IsAuthenticated`'dır.
- Frontend tüm istekleri merkezi `apiClient` ile `withCredentials` kullanarak gönderir; unsafe method'da `csrftoken` → `X-CSRFToken` ekler.
- Route guard protected route'tan önce session bootstrap eder; public olmayan route fail-closed authenticated kabul edilir.
- Project capability/role görünürlüğü backend project catalog'undan gelir; frontend yalnız UX katmanıdır, backend authorization otoritedir.

Password-reset request'i public response'ta account existence ayrımı yapmadan bir `PasswordResetDelivery` outbox kaydı oluşturur. Web process'i mail secret'ı taşımaz. Notification worker row lease ile claim eder, account-state fingerprint'ini yeniden doğrular ve deterministic Message-ID/stable token timestamp ile gönderir. Raw reset token'ı saklanmaz. Yalnız aktif lease terminal state yayımlayabilir; dış mail transport'unda sonucu belirsiz kalan tekrar aynı Message-ID ve token timestamp'iyle yürür. Reset capability'si query yerine URL fragment'ında taşınır ve login shell belleğe aldıktan hemen sonra `history.replaceState` ile adres çubuğu/history'den temizlenir.

Güncel Windows profilinde DOORS general worker doğrudan SQLite job kuyruğunu ve
private artifact dizinini kullanır; browser request process'i COM çalıştırmaz.

## API ve hata yüzeyi

Personel import frontend'i canonical `detail/code/rejected` yanıtını tüketir;
reddedilen satır/alan hataları gösterildikten sonra directory cache/in-flight
request geçersizleştirilir ve forced refresh beklenir. Ortak HTTP client caller ve
session abort sinyallerinin listener'larını success/error/cancellation ve serialization
hatalarında temizler. JIRA DCC/ECR ekranlarında disposal ve request/selection
revision kontrolleri geç kalan cevapların state veya polling timer'ını yeniden
oluşturmasını engeller.

Beklenmeyen API hatasının JSON log'u `api.unhandled_exception`, request ID ve exception türüne ek olarak yalnız en iç frame'in modül, fonksiyon ve satırını `exception_location` içinde taşır. Worker'ın `error_type`/`failure_stage` ve bildirim kimlikleri allowlist üzerinden korunur; ham exception mesajı, traceback kaynak metni, local değişkenler, payload ve filesystem yolu eklenmez. Browser'a dönen `INTERNAL_ERROR` yanıtı genel kalır.

Release note `bulk-seen` girdisi en fazla 1.000 pozitif signed64 integer ID kabul eder; boyut kontrolü child doğrulamasından önce yapılır. Oluşturma ve ön okuma aynı transaction içindedir; sıralı `get_or_create` sayesinde aynı kullanıcı/not çifti eşzamanlı çağrılarda tek kayıt oluşturur. `created`, yalnız o isteğin gerçekten eklediği kayıt sayısıdır; boş liste, tekrarlar ve aktif olmayan/bulunmayan ID'ler sayıyı artırmaz. İstemci uzun okunmamış listelerini 1.000'lik gruplar halinde gönderir.

Canonical root surface:

- `/api/session/`, `/api/users/`
- `/api/projects/` ve project-scoped organization/compliance
- `/api/attention/`, `/api/integrations/jira/`, `/api/jobs/` ve `/api/workflows/ecr/`
- `/api/integrations/...`, `/api/tools/...`, `/api/releases/`
- `/app/`, `/health/live/`, `/health/ready/`, `/admin/`

API error'ları `awcenter.api_errors` ile `{ detail, code, ... }` biçimindedir; request correlation middleware `X-Request-ID`/`request_id` üretir. Structured JSON log yalnız bounded operational alanları içerir. Cookie, authorization, payload, private path ve upstream secret loglanmaz.

## File, static ve private artifact sınırı

Windows üretiminde `STATIC_ROOT` kaynak, özel medya, medya, önbellek ve şablon dizinleriyle çakışamaz. Alt ve üst dizin ilişkileri de çakışmadır. Yapılandırma, TLS dosyaları ve SQLite veritabanı bu ağacın dışında kalmalıdır. `awcenter.E042` hatasında ayrı bir statik çıktı dizini seçilmeden temizleme başlatılmaz.

Upload request'i önce absolute body limitinden, sonra domain `UploadPolicy` ad/uzantı/boyut/imza/arşiv kontrollerinden geçer. Dosya adı veya client MIME tek başına güven kaynağı değildir.

Runtime verileri dört ayrı sınıfta tutulur:

1. `frontend/dist`: release öncesi üretilen Vue artifact.
2. Collected static: `%LOCALAPPDATA%\AWCenter\static` altında yeniden üretilebilir state.
3. DOCX şablonları `%LOCALAPPDATA%\AWCenter\assets\sets\<asset-set-id>\document-templates` altında salt okunur tutulur.
4. Job input/output: `%LOCALAPPDATA%\AWCenter\private-media` altında owner-scoped ve hash'li state.

Private media static olarak servis edilmez. Private download, authenticated owner
authorization kontrolü ve stored SHA-256 doğrulamasıyla Django üzerinden akar.

Job silme sinyali input/output storage ve adlarını sabitler; dosyaları ilgili
database bağlantısının başarılı commit'inden sonra siler. Rollback/savepoint
rollback sırasında dosyalar korunur. Geçici filesystem hatası diğer artifact'ın
silinmesini durdurmaz; güvenli log kaydı bırakılır. Cleanup worker eski ve artık
referans edilmeyen input dosyalarını da tarayarak başarısız veya process kapanması
nedeniyle kaçırılmış temizliği tekrar dener. Retention dış transaction içinde
çağrıldığında orphan taraması da commit sonrasına ertelenir; deferred tarama
sayıları senkron `CleanupResult` içinde sıfırdır.
Backend, worker ve cleanup aynı açıkça yapılandırılmış dizini görür.

Cache-backed Outlook MSG attachment'ları ayrı fakat aynı ilkeye bağlı bir private transferdir: parse response'u `download_url` açığa çıkarmaz; 48 karakterlik owner-bound capability yalnız authenticated `POST /api/tools/outlook/msg/download/` body içinde kullanılır. Capability kısa ömürlü ve tek kullanımlıktır; backend cache'lenmiş byte'ların SHA-256 değerini indirme response'undan önce yeniden hesaplar.

Payload yalnız cache kaydını başarıyla silen çağrıya döner. Windows file cache'inde
silme ve integration probe `add` işlemleri process'ler arası işletim sistemi
kilidiyle korunur; kilit en fazla iki saniye beklenir, alınamazsa işlem reddedilir.
Kilit dosyaları `CACHE_DIRECTORY/.operation-locks/` altında en fazla 256 sabit
stripe kullanır ve capability içermez. `cache.clear()` bu dosyaları korur;
çalışan process'ler varken kilit dizinini silmeyin. Process kapanınca işletim
sistemi kilidi bırakır; payload süresi ve temizliği Django cache tarafından yönetilir.

## Frontend sınırları

- `frontend/src/app/`: bootstrap, lazy router, protected/public layout ve navigation composition'ı.
- `frontend/src/shared/`: tek HTTP/CSRF client'ı, canonical API URL/error/download sözleşmeleri ve küçük UI primitive'leri.
- `frontend/src/features/<feature>/api/`: feature'ın typed request/response sınırı.
- `frontend/src/features/<feature>/composables/`: route controller'ları ile form/query/list state'i.
- `features/session/stores/session.ts`, `features/projects/stores/projectCatalog.ts` ve credential içermeyen JIRA connection store'u: yalnız uygulama ömürlü state.
- `features/assistant/stores/assistant.ts`: session-scoped, yalnız bellekte bounded sohbet ve yetkili katalog; protected shell paneli ilk açılışta lazy yükler.

`shared` içinden `app` veya `features` modülleri içe aktarılmaz. Kişi araması
`features/organization`, JIRA alan türü seçimi `features/integrations/jira`,
rota tipleri `app/router` altında tutulur. Bu bağımlılık yönünü
`frontend/tests/contracts/test-store-boundaries.mjs` denetler.

### JIRA iş akışlarında composable seçimi

Yeni ekranın ihtiyaç duyduğu parçaları doğrudan içe aktar. Aşağıdaki
`useWorkflow*` fonksiyonları `frontend/src/features/integrations/jira/composables/workflows/`
altındadır. Ortak araçların yolları `frontend/src/` dizinine göredir.
Her çağrı kendi ekranına ait durumu oluşturur.

| İhtiyaç | Kullanılacak parça | Ekranın sağladığı bilgi |
| --- | --- | --- |
| Sayfalı liste | `useWorkflowList` | Sayfa ve boyut alıp `results` ve `count` döndüren API fonksiyonu, hata alanı |
| Kayıt seçimi ve otomatik yenileme | `useWorkflowDetail` | Detay isteği, yenileme koşulu, formu dolduran fonksiyon ve isteğe bağlı rota güncellemesi |
| Seçili kayıt üzerinde işlem | `useWorkflowDetail().runAction` | İşlem, başarı ve hata fonksiyonları. Ek bir isteği bekledikten sonra `current()` ile seçimin hâlâ geçerli olduğunu denetle. |
| Aynı sürümde güvenli tekrar | `useWorkflowActionKeys` | Kaydın `id` ve `version` alanları ile eylem adı. Aynı anahtarı yalnız aynı isteğin tekrarında kullan. |
| Birbirinden bağımsız hatalar | `useWorkflowErrors` | Listeye `errors.list`, detay ve eylem seçeneklerine `errors.detail` ve `errors.action` ver. Yeni kayıt hatasını `errors.creation` içinde tut. |
| Formu yeniden gönderme | `shared/composables/useIdempotentAction` | Form başına bir örnek oluştur. `run(input, send, file?)` çağrısına gönderilen alanlardan üretilen kararlı metni ve istek fonksiyonunu ver. Dosya yüklerken üçüncü parametreye seçilen `File` nesnesini geçir. |
| Aralıklı durum sorgusu | `shared/composables/usePolling` | Sonuç geldikten sonra `schedule(active)` ile bir sonraki okumayı planla. Kapsam kapanınca zamanlayıcı temizlenir. |
| Sayfaya bağlı arka plan işi | `features/jobs/composables/usePageJob` | İş kimliğini saklayan sorgu parametresini ver. Yenileme, iptal, indirme ve Job Center geçişi bu parçada yer alır. DCC önizleme ve onayı gibi ayrı adımları `runAction` ile başlat. |
| Geciken yanıtı geçersiz kılma | `shared/composables/useLatestRequest` | Her bağımsız istek dizisi için ayrı örnek. Filtre değişiminde bekleme süresi başlamadan `invalidate()` çağır. |

Örnek olarak `useEcrWorkflow` bu parçaları birleştirir, yalnız `publishing`
durumunda yeniden sorgular ve yayınlama ile sürdürme işlemlerine ayrı anahtarlar
verir. `useEcrApproval` formu ve ön kontrolün hangi taslağa ait olduğunu yönetir.
Yeni akışın alanları, sunucunun izin verdiği eylemler ve hata kodları ilgili
özelliğin API ve composable dosyalarında kalır. Sunucudaki yetki, sürüm ve
tekrarlı işlem denetimleri her istekte geçerlidir.

Örneğin ECR oluşturmada proje kodları küme olarak karşılaştırılır. PDF aynı
kaldığında proje sırasını değiştirmek yeni bir gönderim oluşturmaz. Dosya
değiştiğinde, girdiler değiştiğinde veya sunucu önceki gönderimi onayladığında
yeni anahtar gerekir. `shared/utils/uuid.ts` içindeki `createUuid()` yerel HTTP
profillerinde de tarayıcının kriptografik rastgele sayı üreticisini kullanır.

`refreshSelectedWorkflow()` yalnızca güncel seçim için detay okuması başarılı
olduğunda `true` döndürür. Sürüm çakışmasında bu sonucu kontrol ederek kullanıcıya
yenileme sonucunu bildir. Liste yenilemesi diğer işlemlerin hatalarını temizlemez.

Watcher kayıtları ve sayfalama `useWatcherRecords`, kayıt sürümü ve eşitleme
`useWatcherStatus`, görünüm tercihleri `useWatcherPreferences` içindedir.
Önce `record_version`, eşitlik halinde `checked_at` karşılaştırılır. Daha yeni
bir liste kaydı geldiğinde eski detayın önbelleği geçersiz olur.

ECR listesinde yalnızca sayfadaki projelerin etkin rolleri `catalog_roles` ile
toplu okunur. `common_project_roles` tüm projelerde geçerli rolleri belirler.
Yazma ve yayınlama kontrolleri yetkileri yeniden okur.

### Liste, arama ve form yönetimi

| İhtiyaç | Ortak araç | Kullanım |
| --- | --- | --- |
| Tek sayfalık tablo | `shared/composables/usePaginatedList` | DDF ve `useWorkflowList` sayfa bilgisini ve sonuçları birlikte yeniler. Yalnız son istek geçerlidir. Silme sonrası geçersiz sayfa için en fazla bir kez yeniden okur. |
| Tüm seçenekleri yükleme | `shared/services/pagination.fetchAllPages` | Her sayfayı aynı API ve filtrelerle oku. `next` yalnız devam işaretidir. Eksik veya döngüsel yanıtta kısmi liste yayımlama. İşlem kapsamı değişebiliyorsa geçerlilik fonksiyonu ver. |
| Yazarken arama | `shared/composables/useDebouncedSearch` | İzlenecek alanları ve aramayı ver. Bekleyen okumayı hemen geçersiz kılmak için `invalidate`, elle gönderimde bekleyen aramayı durdurmak için dönen iptal fonksiyonunu kullan. |
| Sınırlı paralel okuma | `shared/utils/concurrency.mapWithConcurrencyLimit` | Kaynak sırası korunur. Servise uygun eşzamanlı istek sınırını çağıran modül belirler. |
| Bugünün takvim tarihi | `shared/utils/time.todayInIstanbulIso` | API ve tarih seçimi için İstanbul gününü `yyyy-MM-dd` biçiminde al. Ekranda `formatTurkishDate` kullan. |

Alan kuralları ilgili özelliğin `composables/` dizininde kalır.

- Compliance panelleri proje, belge veya sürüm değişiminde `useDocumentPanel`
  ile önceki işlemleri geçersiz kılar. Her bekleme sonrası sonuç yazmadan önce
  `isCurrent()` denetlenir. Takip taslağı aynı belgede sekme değiştirirken korunur.
  `useDocumentOptions` kullanıcı ve grup seçeneklerini yalnız açık çalışma alanı,
  proje ve geçerli yetki kapsamında paylaşır. `useAllocationMonitor` tekli ve
  toplu numara tahsislerini izler. Okuma hatasında kullanıcı yeniden deneyebilir.
- DDF'de `useDdfEditor` yalnız değişen alanları gönderir. Yorum satırları en az
  üç metin hücresinden oluşur ve ek sütunlar korunur. Yorum değişikliğinde
  `comments_revision` form açıldığındaki içeriği doğrular. Eski istemciler bu
  alanı göndermezse formun açıldığı andan itibaren çakışma denetlenemez.
  Sunucu `comment_types` alanını yalnız analizden üretir ve yorumlar değiştiğinde
  temizler. `useDdfAssessment` sonuç penceresini son seçilen analize bağlar.
- JIRA'da `useWatcherComponentDiscovery` bileşen bilgisi bilinmeyen kayıtları
  aynı anda en fazla üç istekle sorgular. Açık ayarlarda aynı kaydın durum
  yanıtı paylaşılır. Yeniden yükleme bu önbelleği temizler. Başarısız okuma
  bileşen listesinin boş olduğu anlamına gelmez.

### Diğer ekranların durumu

Asistanın konuşması route değişimi ve panel kapatma/açmada korunur. Yeni sohbet,
logout, kimlik değişimi ve session expiry abort/generation fence ile bekleyen
sonucun yeni oturuma yazılmasını engeller; local/session storage veya database
konuşma deposu yoktur. Frontend exact registered internal route kontrolü backend
yetkisinin yerine geçmez. Panel ortak NConfigProvider/useThemeVars ve mevcut
session/CSRF client'ını kullanır.

CompDoc, organization, user administration, DDF, presentation, Outlook ve DOORS ekran state'i route-local controller/API'lere aittir. Pinia fitness allowlist'i yeni route store'u eklenmesini engeller.

View/component'ler doğrudan Axios import etmez, global store locator kullanmaz ve credential'ı Web Storage'a yazmaz. Fitness testleri bu sınırları tarar.

## Deployment ve migration ilkeleri

28.12.2026 tarihli `0001_baseline_20261228` her uygulamanın güncel model
şemasını boş bir veritabanına kurar. `users.0002_account_setup_20261228` e-posta
kimliği korumasını ve `Dashboard User` grubunu kurar. Proje kataloğu boş
başlar. Yeni projelere oluşturulurken `Unknown` durumu eklenir. Eski
geliştirme veritabanlarında yükseltme ve `--fake` desteklenmez. Yalnızca
gözden çıkarılabilir veriler için [yerel sıfırlama kılavuzunu](local-database-reset.md)
kullanın. Sonraki şema değişiklikleri için yeni migration oluşturun.

Güncel production Windows'ta versioned release checkout'undan `launcher.py prod`
ile çalışır. Database ayrı production SQLite dosyasıdır; development database'iyle
paylaşılmaz. Kurulumlar kendi proje kayıtlarını yönetir. Frontend ayrı Vite server olarak
çalışmaz; build edilmiş artifact Django/WhiteNoise üzerinden sunulur.

Release geçişinde web ve worker process'leri birlikte durdurulur; SQLite ile private
media aynı bakım penceresinde birlikte yedeklenir. Yeni release için dependency ve
frontend build hazırlanır, `launcher.py prod --migrate` bir kez çalıştırılır. Write
alındıktan sonra eski schema'ya dönmek yerine corrective migration ile forward-fix
uygulanır.

Docker/Compose profili gelecekteki hedef olarak korunur. O profilde production
PostgreSQL 17, authenticated Redis 7, immutable digest-pinned image ve Nginx kullanır.
Aşağıdaki zincir yalnız bu gelecek profil içindir:

Release kimliği aşağıdaki doğrulanabilir zincirdir:

```text
review edilmiş commit
  → schema-2 source/frontend SHA-256 manifest + dependency SBOM
  → BuildKit resolved image digest
  → manifest-hash + image içindeki frontend tree doğrulaması
  → repository@sha256:<digest> production reference
```

Environment preflight mutable tag, placeholder secret, geçersiz PostgreSQL/Redis/runtime path contract'ı ve tutarsız database password'ünü reddeder. Ayrıca güvenilir CI kaynağından operatorun verdiği release manifest ile image verification kaydını release, commit, manifest digest, frontend tree/count ve `AWCENTER_IMAGE` digest'i üzerinden eşleştirir. Preflight evidence imzası veya registry trust otoritesi değildir; evidence provenance ve repository dışında erişim kontrollü saklama operator sorumluluğudur.

Container environment preflight'i mutable tag, placeholder secret, geçersiz
PostgreSQL/Redis/runtime path contract'ı ve tutarsız database password'ünü reddeder;
bu kontroller bugünkü Windows env dosyasının yerine geçmez. Ayrıntılı güncel akış
[deployment.md](deployment.md), disposable local reset ise
[local-database-reset.md](local-database-reset.md) içindedir.

## Bilinçli non-goals

- Microservice extraction
- Generic event bus veya plugin framework
- Project başına Django app/model
- Browser için ikinci authentication mekanizması
- Unauthenticated artifact server
- Güncel Windows SQLite production'ını yatay ölçeklemek
- Agent'ın PostgreSQL veya Redis'e doğrudan bağlanması

## JIRA application ve kullanıcı içeriği

JIRA uç noktaları ortak oturum kontrolleri için `integrations.jira.session_http`
modülünü kullanır. `@reject_jira_credentials` dekoratörü, DRF kimlik doğrulamasının
ardından ve iş akışı başlamadan önce gövde ve sorgu parametrelerini denetler.
JIRA ekranı bağlantı kurulduğunda beş aracı da gösterir. Her aracın API’si `integrations.jira.permissions` içindeki Django uygulama izinlerini denetler. JIRA proje rolleri bu araçlara erişim sağlamaz. Proje gerektiren işlemlerde etkinlik ve `orgs.ProjectCapability` kontrolü, kayıt sahibi ve atanan kullanıcı sınırları korunur. Watcher ve Meeting Minutes için `/api/integrations/jira/projects/` yalnız etkin JIRA projelerinin adını ve slug değerini verir. Ayrı ECR iş akışı kendi proje rollerini kullanır.

JIRA client/session ve business akışları `integrations/jira/` içindedir; model discovery `integrations/models.py`, signal wiring `IntegrationsConfig.ready` üzerinden yapılır. Proje capability ve erişim domain'i `jira` değeridir. 28.12.2026 fresh-only baseline’ında eski `dcc` migration-only app’i yoktur. JIRA tabloları ve M2M ilişkileri doğrudan `integrations/0001_baseline_20261228` ile oluşturulur; mevcut fiziksel tablo adları korunur. DCC doküman formatı ve persist edilmiş job-kind kimlikleri bu uygulama adından bağımsızdır.

JIRA bağlantısı `/api/integrations/jira/session/` kaynağında yönetilir. POST gövdesi yalnız bir credential içerir: `JSESSIONID` veya `personal_access_token`. Data Center PAT, Bearer authentication ile doğrulanır; Jira kullanıcı adı AW Center kullanıcı adıyla büyük/küçük harf duyarsız eşleşmelidir. Session ID yöntemi farklı Jira hesabına bağlanabilir. GET/POST yalnız bağlantı durumu, süre sonu ve doğrulanmış `user: { username, display_name }` bilgisini döner; bağlantı yokken `user` null olur. Aktif bağlantı kullanıcıya özel şifreli cache içinde `JIRA_SESSION_TTL_SECONDS` boyunca yaşar. Başarılı PAT girişinde veritabanına ayrıca kullanıcıya ve JIRA adresine bağlı şifreli bir kayıt yazılır. JIRA bağlantısı ve PAT için kullanılan Fernet anahtarı, `INTEGRATION_CREDENTIAL_ENCRYPTION_KEY` üzerinden JIRA ve ortam için türetilir. JIRA ekranı açıldığında gövdesiz, CSRF korumalı PUT bu tokenı JIRA üzerinden tekrar doğrular. AW Center logout yalnız aktif bağlantıyı temizler. JIRA bağlantısını kesmek veya Session ID ile başarılı giriş yapmak kayıtlı PAT’ı siler. Anahtar değişirse kullanıcı yeni token girebilir. Credential URL/query, browser storage, kayıtlı içerik veya job payload'ına yazılmaz. Cache kaydında yöntem bulunmuyorsa mevcut Session ID bağlantısı olarak okunur.

Görünüm tercihleri UserPreferences, kullanıcı tarafından oluşturulan JIRA listeleri JiraUserContent sorumluluğundadır. Görünüm reseti kullanıcı içeriğini silmez. JIRA listeleri session store yerine feature API'siyle yüklenir; stale writes version CAS ile reddedilir, başarısız yükleme boş içerik olarak persist edilmez.
