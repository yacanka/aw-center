# Sertifikasyon ve proje özellikleri

Superuser, bir projede hangi işlerin yapılabileceğini tek yerden yönetebilmeli. Kullanıcılar yalnızca projede etkin olan ve yetkileri kapsamında kullanabilecekleri işlemleri görmeli.

## Kapsam

- **Her işlem tek projeyle sınırlı olacak.** Tekil ve toplu işlemlerde yalnızca ilgili projenin özellikleri ve kullanıcının o projedeki yetkileri geçerli olacak. Bir toplu işlemde birden fazla kayıt bulunabilir, ancak tüm kayıtlar aynı projeye ait olmalı. Başka bir projedeki yetki veya açık özellik bu projeye erişim sağlamayacak.
- Proje ayarlarında “Uyum dokümanları” seçeneğinin adı “Sertifikasyon” (Certification) olacak. Bu seçim uyum dokümanlarını ve proje organizasyonunu birlikte açacak. Organizasyon için ayrı bir modül seçilmeyecek.
- **Tek modül, ayrı yetkiler.** Doküman ve organizasyon izinleri kullanıcı bazında ayrı yönetilecek. Organizasyon yöneticiliği tek başına doküman düzenleme veya silme hakkı vermeyecek.
- **Sorumluların otomatik okuma hakkı korunacak.** Sertifikasyon etkin bir projede sorumlu olarak atanan kişi, bağlı kullanıcı hesabıyla o projenin dokümanlarını okuyabilecek. Diğer doküman izinleri ayrıca verilecek.
- Modül ve entegrasyon seçimleri tek bölümde toplanacak. DOORS, JIRA, DocProof, Teamcenter ve Office için hangi işlemlerin kullanılabileceği burada belirlenecek.
- **Yeni proje varsayılanları.** [Yeni proje formunda](../frontend/src/features/projects/models/management.ts) Sertifikasyon ve Office seçili gelecek. DOORS, JIRA, DocProof ve Teamcenter başlangıçta kapalı olacak. Mevcut bir proje düzenlenirken kaydedilmiş seçimleri gösterilecek.
- **Hiçbir özellik zorunlu değil.** Superuser tüm seçimleri kaldırarak projeyi kaydedebilecek. Proje yönetiminde kaydı tekrar açtığında seçimler boş kalacak. Özellikleri daha sonra açabilecek. Projenin etkinlik durumu bu seçimlerden bağımsız olacak.
- Kapalı özelliklerin işlemleri proje ekranlarında gizlenecek ve doğrudan API üzerinden de çalıştırılamayacak.
- **Tek Office seçeneği.** Projeye bağlı Excel, Word ve PowerPoint işlemleri birlikte açılıp kapanacak. Office kapalıyken Excel içe ve dışa aktarma, Word belgesi üretme ve PowerPoint sunumu oluşturma seçenekleri gizlenecek.
- **Ortak kişi dizini.** Contact admin üzerinden ortak dizine Excel yükleme, tüm projelerde Office kapalı olsa da mevcut dizin ve organizasyon yetkileriyle kullanılabilecek. Projeye özel panel aktarımı ise ilgili projede Office açık olmasını gerektirecek.
- **DocProof ve Teamcenter bağımsız çalışacak.** Elle yapılan doküman revizyonu (issue) kontrollerinde ve otomatik takipte yalnızca projede açık ve kullanıcıya izin verilen kaynaklar kullanılacak. Mevcut Dashboard erişim kısıtları korunacak.

### Revizyon kontrolü

Her iki kaynağa da yetkisi olan kullanıcı için proje ayarlarının etkisi aşağıdaki gibi olacak.

| DocProof | Teamcenter | Elle kontrol ve otomatik takip |
|---|---|---|
| Açık | Açık | İki kaynak da kullanılabilir. |
| Açık | Kapalı | Yalnızca DocProof kullanılır. |
| Kapalı | Açık | Yalnızca Teamcenter kullanılır. |
| Kapalı | Kapalı | Kontrol seçenekleri gizlenir ve otomatik sorgu yapılmaz. |

## Kapsam dışı

- Projeler arası toplu işlem, birden çok proje seçerek işlem başlatma ve uygun projeleri ayırıp kısmen çalıştırma desteklenmeyecek.
- Eski proje ayarları ve rol kayıtları taşınmayacak. Eski modül adları, API ve katalog dosyası biçimleri için geriye dönük uyumluluk sağlanmayacak. Yeni yapı temiz kurulumda doğrulanacak.
- Mevcut veritabanını sıfırlamak veya verileri silmek bu çalışmanın kapsamı dışında.

## Onaylanan proje ayarları

Ortak bölümün adı **Proje özellikleri** (Project features) olsun. Her seçeneğin yanında açtığı işlemler kısaca yazılsın. Böylece yönetici, örneğin Office seçiminin Excel aktarımını etkilediğini ayarı değiştirmeden görebilir.

Özellikler serbestçe seçilebilsin. Bir işlem birden çok özellik gerektiriyorsa işlem ancak hepsi açıkken sunulsun. Örneğin sadece Office seçili bir proje kaydedilebilir. O projede Sertifikasyon açılana kadar panel aktarımı görünmez.

| Örnek işlem | Gerekli proje özellikleri |
|---|---|
| Dashboard, uyum dokümanları, paneller ve proje sorumluları | Sertifikasyon |
| Doküman veya panel Excel aktarımı, kalite raporu, Word kapak, PowerPoint sunumu | Sertifikasyon + Office |
| [DOORS üzerinden doküman aktarımı](../backend/integrations/doors/api_views.py) | Sertifikasyon + DOORS |
| Doküman revizyonunu kontrol etme | Sertifikasyon + seçilen kaynak (DocProof veya Teamcenter) |
| JIRA Watcher ve elle alt görev oluşturma | JIRA |
| JIRA için Excel’den alt görev veya Word belgesi oluşturma | JIRA + Office |

Kullanıcının ilgili işlem için yetkili olması da gerekir. Bir özelliği açmak kullanıcıya rol vermez ve kişisel bağlantı kurmaz. Örneğin JIRA açık, Office kapalıysa yetkili kullanıcı elle alt görev oluşturabilir. Excel yükleme görünmez ve doğrudan dosya gönderimi reddedilir.

## Değişiklik öncesi davranış ve etkileri

- [Proje formu](../frontend/src/features/projects/components/ProjectEditor.vue), [katalog doğrulaması](../backend/projects/catalog.py) ve [istemci tarafındaki proje listesi](../frontend/src/features/projects/api/projectRegistry.ts) bugün boş seçimi reddediyor. Kaydetme, düzenleme ve katalog içe ve dışa aktarma işlemleri boş listeyi korumalı.
- [JIRA alt görevleri](../backend/integrations/jira/subtask_contracts.py) bugün tek bir ana kaydı birden çok projeyle eşleştirebiliyor. Öneri, [JIRA doküman üretimindeki](../backend/integrations/jira/document_snapshot.py) tek proje kontrolünü kullanmak. Proje kesin olarak belirlenemezse iş başlatılmadan kullanıcıya eşleşmeyi düzeltmesi söylenecek. [Elle giriş ve Excel yükleme](../backend/integrations/jira/subtask_views.py) aynı proje sınırını koruyacak.
- [Revizyon kontrolü](../backend/projects/constants.py) bugün DocProof ve Teamcenter üzerinden yapılabiliyor. [Kişisel takip](../frontend/src/features/compliance/composables/useFollowMonitor.ts) de iki kaynağı kullanıyor. Aynı belge numarası birden fazla projede geçtiğinde [takip sonuçları](../backend/compliance/revisions.py) her projenin etkin özelliklerine göre ayrı değerlendirilmelidir.
- Office kapsamına doküman ve panel Excel aktarımları, kalite raporları, Excel ile JIRA alt görevleri, [Word kapak indirme](../frontend/src/features/compliance/pages/CompDocTable.vue), [JIRA üzerinden Word belgesi üretme](../backend/integrations/jira/document_job.py) ve [Sertifikasyon sunumu oluşturma](../frontend/src/features/compliance/components/GeneratePresentation.vue) giriyor.
- [Ortak kişi dizinine Excel yükleme](../backend/orgs/views.py) proje seçmeden çalışıyor. Dizin yönetimi izni ve en az bir etkin projede organizasyon yönetimi yetkisi gerekiyor. Yükleme, kişileri ortak dizine ekliyor. Projeye atama ayrı bir işlem.

## Teknik uygulama planı

Teknik uygulama planı onaylandı. İstemci, sunucu, arka plan çalışanları ve Viewer aynı özellik sözleşmesiyle tek sürümde teslim edilmeli.

### 1. Proje özelliklerini veritabanında tek kaynaktan yönet

İlk olarak temiz bir test veritabanında boş seçim, varsayılan seçim ve geçersiz özellik örneklerini testlerle tanımla. [ProjectCapability](../backend/orgs/models.py) kayıtlarını ve [proje kataloğunu](../backend/projects/catalog.py) kullan. API’deki `capabilities` alanı yalnızca şu altı değeri kabul etsin.

| Arayüz | Değer | Yeni projede |
|---|---|---|
| Sertifikasyon / Certification | `certification` | Açık |
| Office | `office` | Açık |
| DOORS | `doors` | Kapalı |
| JIRA | `jira` | Kapalı |
| DocProof | `docproof` | Kapalı |
| Teamcenter | `teamcenter` | Kapalı |

- Veritabanı kısıtını yeni bir Django migration ile güncelle. Uygulanmış migration’ları koru. Eski kayıtları dönüştürme veya silme. Eski seçimleri bulunan kurulumları ön kontrolde açıkça bildir. Temiz kurulum boş proje kataloğuyla başlamalı.
- [Yapılandırmada](../backend/projects/configuration.py) revizyon sağlayıcıları için ikinci bir yazılabilir seçim tutma. İzin verilen kaynakları DocProof ve Teamcenter özelliklerinden türet. Özellik kapatıldığında mevcut proje verilerini ve özel ayarları koru, ilgili işlemi devre dışı bırak.
- [Katalog aktarımında](../backend/projects/transfers.py) yeni JSON şema sürümünü kullan. Eski sürümü, bilinmeyen ve tekrarlanan seçimleri reddet. Yeni kayıt formunun varsayılanlarını açıkça gönderilmiş `[]` üzerine uygulama. Tekil kayıt ile içe aktarma aynı doğrulamadan geçsin. Superuser sınırı, sabit proje kodu, sürüm çakışması kontrolü, fark önizlemesi ve geçmiş korunsun.

**Kabul testi.** Altı seçeneğin 64 kombinasyonu doğrulanır. Boş seçim kaydetme, yeniden açma ve dışa aktarıp tekrar okuma sonrasında boş kalır. Geçersiz katalog hiçbir kaydı değiştirmez.

### 2. Özelliklerle kullanıcı yetkilerini ayrı değerlendir

Birinci aşamadaki özellik sözlüğünü [erişim kurallarına](../backend/orgs/access_policy.py) ve [proje API’sine](../backend/projects/api.py) bağla. Rol alanları olarak `compliance`, `organization` ve `jira` korunur. İlk ikisinin proje özelliği `certification`, üçüncüsünün `jira` olur. Diğer özellikler için yeni rol üretilmez.

- Rol adının doğrudan modül adına eşit olduğunu varsayan sorguları değiştir. Otomatik okuma, kişisel ve grup izinleri, organizasyon yöneticiliği ve Dashboard kısıtını aynı kuralla değerlendir. Özellik kapalıyken kayıtlı rol tek başına erişim sağlamasın.
- [Proje kayıtlarını](../backend/projects/registry.py), API filtrelerini ve Vue katalog ayrıştırmasını birlikte güncelle. Yönetim ekranı özellik seçilmemiş projeleri de göstersin. Kullanıcı kataloğu yalnızca erişilebilir projeleri döndürsün. Özel bağlantı ayarları yönetim sınırında kalsın.
- İstek başında projeyi belirle. Toplu işlemlerde tüm kayıtların aynı projeye ait olduğunu yazmadan veya iş oluşturmadan önce doğrula. Genel yönetim araçları ve ortak kişi dizini kendi yetki kurallarını korusun.

**Kabul testi.** Aynı kullanıcının iki farklı projedeki rolleri karışmaz. Yalnız organizasyon yöneticisi belge düzenleyemez. Sorumluya otomatik okuma verilir. Son sorumluluğu kaldırma ve grup izinleri mevcut kurallarla çalışır. Dashboard kullanıcısı yönetim ekranlarına ulaşamaz.

### 3. Proje ayarlarını ve kullanıcı ekranlarını birleştir

İkinci aşamadaki API ile [proje düzenleyicide](../frontend/src/features/projects/components/ProjectEditor.vue) tek bir **Proje Özellikleri** bölümü oluştur. Mevcut Naive UI `NCheckboxGroup` ve `NCheckbox` ile altı seçeneği açıklamalarıyla göster. Ayrı modül seçicisini, Entegrasyonlar sekmesini ve tekrarlanan revizyon kaynağı seçimini kaldır. DOORS yolu ve JIRA bileşenleri gibi ayrıntıları ilgili seçimin altında göster. Proje listesi, filtreler, geçmiş ve aktarım önizlemesi aynı adları kullansın.

- [Vue proje kataloğunda](../frontend/src/features/projects/stores/projectCatalog.ts) özellik ve rol denetimlerini ayır. Menü, hızlı arama, proje seçiciler, sayfa, araç çubuğu ve doğrudan URL girişleri aynı koşullara uysun. Ayar kaydedildiğinde kataloğu yenile. Proje değiştiğinde eski yanıtları ve işlem seçeneklerini temizle.
- Contact admin için ayrı Organizasyon modülü açma yönlendirmesini kaldır. Uygun proje yoksa yetkili yöneticiye Sertifikasyon’u açma yolunu göster. Gerçek erişim reddini ve katalog yükleme hatasını ayrı tut.

**Kabul testi.** Superuser boş bir proje kaydeder, Sertifikasyon’u açar ve Contact admin’e ulaşır. Office kapalıyken panel yüklemesi gizlenir, ortak dizine Excel yüklemesi korunur. Açık ve koyu temada masaüstü, dar ekran ve klavye akışları doğrulanır.

### 4. İşlemleri sunucuda ve arka plan işlerinde sınırla

İkinci aşamadan sonra, üçüncü aşamayla birlikte tamamla. Her işlemde önce proje ve yetki, ardından gerekli özellikler doğrulansın. Kontrol dosya işlenmeden, harici çağrıdan ve kalıcı değişiklikten önce yapılsın. JIRA kaydını çözmek için gereken ilk okuma mevcut erişim kurallarıyla sınırlı kalsın.

- **Office ve JIRA.** Excel önizleme ve onay, rapor indirme, Word üretimi, PowerPoint veri isteği ve JIRA dosya işlemlerini denetle. Projeye bağlı Excel önizlemesinde önce hedefi belirle. JIRA ana kaydı birden fazla projeyle eşleşiyorsa ilk projeyi kendiliğinden seçme. Excel ve elle giriş ayrımını [iş oluşturma ve sürdürme](../backend/integrations/jira/subtask_jobs.py) boyunca sunucunun doğruladığı bilgilerle koru.
- **DOORS.** Proje modülü listeleme, eşleme, aktarım ve [çalışan süreçteki](../backend/integrations/doors/job_executor.py) denetimlere DOORS seçimini ekle. Mevcut modül izin listesi ve zaman sınırları korunsun.
- **DocProof ve Teamcenter.** [Elle kontrol](../backend/compliance/dashboard_access.py) ve otomatik takipte aynı kaynak kuralları geçerli olsun. Takip hedeflerini, eşzamanlı sorguları ve sonuç güncellemelerini proje, kaynak ve belge temelinde ayır. Özellik sorgu sırasında kapandıysa sonuç yazma.
- **Bekleyen işler.** İş oluşturma, yeniden deneme, yürütme ve özel çıktı indirme aşamalarında güncel erişimi yeniden doğrula. Kapatılan özelliğe ait bekleyen iş dış sistemde değişiklik yapmasın. İş çekirdeğine özellik uygulaması bağımlılığı ekleme. Sahiplik, iptal, tekilleştirme ve dosya bütünlüğü kontrolleri korunsun.

**Kabul testi.** Kapalı işleme doğrudan API isteği reddedilir. Önizleme ile onay arasında veya iş kuyruktayken özellik kapanırsa işlem tamamlanmaz. İki projede aynı numaralı belge için birinde yapılan kontrol diğerinin sonucunu değiştirmez. Dört revizyon kaynağı kombinasyonu hem elle hem otomatik test edilir.

### 5. Web ve Windows Viewer davranışlarını eşleştir

Birinci ve ikinci aşamalardaki sözleşmeyi [SQLite okuyucusuna](../backend/compliance/offline_reader.py), [Viewer sunucusuna](../scripts/certification_viewer/server.py) ve [Viewer arayüzüne](../frontend/src/viewer/ViewerWorkspace.vue) uygula. Okuyucu bugün doğrudan `compliance` değerini arıyor. Yalnız etkin Sertifikasyon projeleri listelensin. Seçilen projenin Office durumu hem sunum düğmesini hem sunum verisi isteğini yönetsin. Ayrı SQLite kaynağı ve salt okunur sınır korunsun.

**Dashboard JSON çıktısı.** [Mevcut dışa aktarma](../docs/compliance-dashboard.md#downloading-a-public-dashboard-snapshot) erişilebilir projelerin anonim özetlerini aynı dosyada topluyor. Tek proje kuralını bu çıktıya uygulamak için [indirme isteğinde](../backend/compliance/dashboard_export.py) bir proje seçtir. Anonimleştirmeyi ve JSON içindeki proje dizisini koru. Bu durumda dosyayı kullanan dış site yeni dosyada yalnızca seçilen projenin özetini alır. Yönetim amaçlı katalog aktarımı ve Viewer’ın proje seçim listesi kendi kapsamlarında kalsın.

Viewer, açtığı SQLite kopyasındaki özellikleri kullanır. Sunucuda sonradan kapatılan bir özellik, çevrimdışı kopya yenilendiğinde Viewer’a yansır.

**Kabul testi.** Aynı örnek projelerle web ve Viewer’da proje listesi, filtreler, grafikler, detaylar, belge geçişleri ve sunum erişimini karşılaştır. Office kapalıyken doğrudan Viewer sunum isteği de engellensin. Viewer’da yazma veya canlı entegrasyon erişimi açılmasın.

### 6. Temiz kurulumu ve sürümü doğrula

Önce her aşamanın odaklı testlerini çalıştır. Birleşik doğrulamada [test stratejisini](../docs/testing-strategy.md) izle. [Sürüm kontrolündeki](../backend/awcenter/release_smoke.py) eski üç modül koşulunu senaryonun kullandığı özelliklerle güncelle. Test kurulumuna otomatik proje ekleme.

| Alan | Doğrulama |
|---|---|
| Django ve veritabanı | CPython 3.11 ile izole SQLite ve PostgreSQL üzerinde temiz kurulum, `check`, `makemigrations --check --dry-run`, `migrate --check`, `check_project_registry`. Proje, kullanıcı, organizasyon, sertifikasyon, entegrasyon ve iş testleri. |
| Web | `npm --prefix frontend run` ile `format:check`, `typecheck`, `test:ci`, `build` ve `test:e2e`. İzin, menü, doğrudan bağlantı, proje değiştirme ve hata senaryoları. |
| Windows Viewer | `build:viewer`, `test:viewer`, Python paketleme testleri ve [Windows EXE şablonunun yeniden derlenmesi](../scripts/build_certification_viewer.py). |
| Teslim | İzole statik dizinde `collectstatic --clear --noinput` ve `verify_frontend_artifact`. İşletim ve katalog belgelerini güncelle. Çalıştırılamayan her kontrolü ve kalan riski raporla. |

## Doğrulama ölçütleri

- Aynı projedeki birden fazla kayıt birlikte işlenebilmeli. Başka bir projeye ait kayıt içeren istek herhangi bir kayıt değişmeden veya iş kuyruğa alınmadan reddedilmeli.
- Aynı kullanıcının iki projedeki farklı yetkileri, Office ayarları ve revizyon kaynakları birbirinden bağımsız çalışmalı. Aynı numaralı dokümanların takip sonuçları projeler arasında paylaşılmamalı.
- Boş özellik listesi kaydedilip yeniden açılabilmeli. Kapalı işlemler arayüzde görünmemeli ve API üzerinden çalıştırılamamalı. Ortak kişi dizininin Excel yüklemesi yetkili kullanıcılar için çalışmaya devam etmeli.
