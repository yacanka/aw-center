# Merkezi AI servisi

Uzak AI erişimi backend'in `integrations.ai` modülünde çözülür. URL, model,
ve limitler sunucu ayarlarıdır; browser'a veya Integration Hub
cevabına aktarılmaz.
Kullanıcı Bearer token'ını Integration Hub'da **AI Chat Service → Connect** ile
girerek Assistant, DDF ve Jira PDF değerlendirmelerine bağlanır.

## Kurulum doğrulaması

DDF sınıflandırma gecikmesini ölçmek için özel DDF politikası ve assessment
servisi yapılandırılmış ortamda `python manage.py benchmark_ddf_assessment --runs 3`
çalıştırın ve istendiğinde kendi token'ınızı gizli girişe yazın. Her turda 5 ve 100 sentetik görüş gönderilir. Çıktı geçerli yanıt
sayısını, medyanı, en yüksek süreyi ve hata kodlarını gösterir. DDF kaydı oluşturulmaz.

## Yapılandırma ve öncelik

| Merkezi ayar | Kullanım / verilmemiş değer için varsayılan |
| --- | --- |
| `AI_API_URL` | Tam HTTPS chat-completions endpoint'i; zorunlu |
| `AI_API_MODEL_ID` | Sağlayıcı model kimliği; zorunlu |
| `INTEGRATION_CREDENTIAL_ENCRYPTION_KEY` | Her sağlayıcının ayrı şifreleme anahtarının türetildiği ortam sırrı |
| `AI_API_ALLOWED_HOSTS` | Virgülle ayrılmış tam hostname allowlist'i; zorunlu |
| `AI_API_READ_TIMEOUT_SECONDS` | 60 saniye; pozitif, en fazla 300 |

Bağlantı süresi 5 saniye, yanıt sınırı 1 MiB olarak kodda sabittir.
Asistan ve ECD/ECR assessment yalnız bu tek yapılandırmayı kullanır. Herhangi bir
`AI_API_*` ayarı verilirse URL, model ve allowlist tam olmalıdır. Açık boş veya
kısmi yapılandırma geçersizdir; başka sağlayıcıdan alan tamamlanmaz. Tüm anahtarlar
unset ise durum `unconfigured` olur; AI çağrısı ağ erişiminden önce güvenli hata
verir. Connect, iş verisi içermeyen sabit bir doğrulama isteği gönderir.
Süre ve boyut varsayılanları yalnız alan hiç verilmediğinde uygulanır.
HTTPS hostname'i allowlist ile tam eşleşmelidir. URL credential, query, fragment
ve redirect kullanamaz; TLS doğrulaması korunur.

Compose merkezi anahtarları boş-string varsayılanı olmadan backend'e geçirir;
verilmemiş anahtarlar unset kalır. AI sağlayıcı ayarları job worker,
notification worker ve cleanup worker environment'larına aktarılmaz. Windows
production'da launcher'ın private environment dosyasını kullanın; gerçek env
dosyasını commit etmeyin. Production kontrolleri ortak yapılandırmayı `awcenter.E038` ile denetler; hata
metinleri provider ayrıntısı içermez.

## Mevcut kurulumdan geçiş

Geçiş gerçek servisin çalıştığı makinedeki özel env dosyasında yapılır. Bu
repository'deki örnekler gerçek kurum endpoint/model/token değerlerini içermez.
Çalışan kurum içi servisin değerlerini terminale, sohbete veya Git'e yazdırmayın.

- Onaylı URL, model, allowlist ve sınır ayarlarını koruyun.
- `AI_API_TOKEN` ve varsa eski `ASSESSMENT_API_TOKEN` değerlerini env ve
  process/service yapılandırmasından çıkarın. Kullanıcılar yeni bağlantıyı
  Integration Hub'da kendi token'larıyla kurar.
- Veritabanı yedeğinin yanında `INTEGRATION_CREDENTIAL_ENCRYPTION_KEY`
  değerini de güvenli şekilde saklayın. Aynı veritabanını kullanan web ve yerel
  worker aynı anahtara ihtiyaç duyar.
- Yapılandırmayı doğrulayıp backend'i kontrollü yeniden başlatın. Integration Hub
  durumu canlı erişim kanıtı değildir; asistanı ve assessment'ı ayrı ayrı, yalnız
  sentetik içerikle sınayın. Testi yapamıyorsanız canlı doğrulama yapılmış saymayın.

## Veri ve işletim sınırları

Chat client, çağıran özelliğin ürettiği mesajları ve seçilen model kimliğini uzak
sağlayıcıya gönderir. Asistan konuşmalarında kullanıcı mesajları, gönderilen önceki
konuşma ve uygulama rehber bağlamı sağlayıcının işlediği veriye dahildir. Sohbete
girilen iş verisi de bu kapsamdadır. Kullanım, kurumun sağlayıcı ve veri işleme
politikalarıyla uyumlu olmalıdır. Credential yalnız Authorization header'ında
kullanılır; prompt, history, yanıt, credential veya private path loglanmaz.
Çekirdek sohbet geçmişi saklamaz; her çağrı kendi mesajlarını ve limitlerini taşır.

Çağıran özelliğin request byte sınırı uygulanır; response byte ve timeout
sınırları sağlayıcı limitlerini yalnız daraltabilir. Yanıt bounded stream olarak
okunur. Retry veya redirect yapılmaz. Ayar ve upstream hataları güvenli sabit
`AI_*` kodlarıyla bildirilir; upstream payload veya secret gösterilmez.

Integration Hub'daki `AI Chat Service` (`ai-chat`) girdisi sunucu
yapılandırmasını ve kullanıcının bağlantısını ayrı gösterir. Mevcut API sözleşmesindeki
`ready`/`attention` ve `configured` boolean alanları korunur. Route veya canlı
health değeri üretmez. Hub refresh, AI endpoint'ine POST/probe göndermez ve bu girdi için
probe cache/circuit state oluşturmaz. `configured`, sağlayıcının erişilebilirliği,
token kabulü veya model yanıt kalitesi garantisi değildir.

Otomatik testler gerçek sağlayıcı uyumluluğunu ve dil modelinin rehberlik
kalitesini kanıtlamaz. Canlı doğrulama ayrıca, gerçek iş verisi içermeyen
Türkçe/İngilizce tanıtım ve yönlendirme sorularıyla yapılmalıdır. Bu yapılandırma
değişikliğinde canlı sağlayıcı smoke çalıştırılmamıştır.


ECD/ECR değerlendirmesinde PDF yalnız AW Center içinde ayrıştırılır; ham PDF
sağlayıcıya gönderilmez. AI'ye gönderim açık ve ayrı bir 17 alan izin listesiyle
sınırlıdır: `ecr_number`, `title`, `project`, `change_class`, `change_type`,
`effectivity`, `track_type`, `record_of_change`, `requestor`, `originator`, `ata`,
`subata`, `initiator`, `justification`, `proposed_solution`,
`nonimplementation_consequence`, `impacted_groups`. Kişi alanları ve teknik
metinler onaylı kapsamda korunur; otomatik maskeleme yapılmaz. Canonical parser
ve JIRA snapshot'ı değişmez; yeni parser alanları bu listeye açıkça eklenmeden
sağlayıcıya gitmez. Ekran gönderim kapsamını açıklar; kullanım tek adımlıdır ve
sonuç dokuz panel için uzman incelemesine sunulan taslaktır. Assessment kendi
akışında PDF/prompt/yanıtı kalıcı kayda veya cache'e yazmaz; multipart işlenirken
Django boyuta göre geçici upload dosyası kullanabilir.

Bearer auth açıkça uygulanır; `.netrc` dosyası bu kimliği değiştiremez. Kurumun
mevcut proxy ve CA desteği korunur: Requests'in `HTTPS_PROXY`/`NO_PROXY` ve
`REQUESTS_CA_BUNDLE`/`CURL_CA_BUNDLE` davranışı sürer. Bu process environment
ayarları da kurumun onaylı ağ yapılandırmasının parçası olmalıdır.
HTTPS bağlantısı, Windows'un güvenilen CA/ROOT depolarını, OpenSSL sistem
varsayılanlarını ve Requests'in genel CA deposunu birlikte kullanır. Ortamdan
seçilen CA paketi bu depolara eklenir; varsayılan güveni değiştirmez. Aynı güven
HTTPS proxy bağlantısında da uygulanır; sertifika geçerliliği ve SAN/hostname
doğrulaması korunur. Her istek kendi session ve TLS bağlamlarını kullanır.

Uygulamada kalıcı içerik kaydı yapılmaması, sağlayıcının veriyi saklamadığını veya
eğitimde kullanmadığını kanıtlamaz. Sağlayıcının erişim, saklama, silme ve eğitim
politikası kurum tarafından yönetilir ve ayrıca doğrulanır.

## Yeni bir AI tüketicisi ekleme

Public girişler `complete_text(messages, *, policy, configuration, accept_plain_text=None)` ve
`complete_json(messages, *, policy, configuration)` fonksiyonlarıdır.
`integrations.ai` Django request, kullanıcı, project, assessment, assistant veya
job state'ine bağımlı değildir. Mesajlar ve frozen `AIRequestPolicy` her çağrıda
çağıran feature tarafından üretilir. Sunucu, kullanıcının bağlantısı için
çözümlenen `AIConfiguration` değerini çağrıya geçirir.
Browser'ın sağlayıcı, model, token, timeout veya policy seçmesine izin vermeyin.

Secret içermeyen servis örneği:

```python
from integrations.ai import AIRequestPolicy, ChatMessage, complete_json, complete_text

policy = AIRequestPolicy(
    purpose="tool-guidance",
    max_request_bytes=64 * 1024,
    max_response_bytes=16 * 1024,
    connect_timeout=5,
    read_timeout=25,
)
messages = (
    ChatMessage(role="system", content="Explain only the supplied application guide."),
    ChatMessage(role="user", content="Where can I split a PDF?"),
)
# configuration, kullanıcının sunucu tarafında çözümlenen AI bağlantısıdır.
answer = complete_text(messages, policy=policy, configuration=configuration)
# Ayrı bir örnek çağrı: çıktı şemasını ilgili feature doğrular.
structured = complete_json(
    (
        ChatMessage(role="system", content='Return a JSON object with an "answer" string.'),
        messages[1],
    ),
    policy=policy,
    configuration=configuration,
)
```

`complete_json` aynı text transport'unu kullanır; JSON object olmayan, duplicate
key içeren veya bozuk çıktıyı `AI_RESPONSE_INVALID` ile reddeder. Native JSON mode
ve tool calling gerektirmez, düzeltme için ikinci provider çağrısı yapmaz. Domain
şeması, izinler ve sonuçla yapılacak işlem feature sorumluluğudur. Model çıktısını
callable/import path, çalıştırılacak kod veya yetki kararı olarak yorumlamayın.
`AIServiceError` yalnız güvenli detail, code ve önerilen HTTP status taşır.

Varsayılan olarak servis `application/json` içinde `choices[0].message.content`
döndürür. `complete_text` yalnızca çağıran kod bir `accept_plain_text` doğrulayıcısı
verirse HTTP 200 ile gelen UTF-8 `text/plain` gövdesini de kabul eder. Bağlantı
kontrolünde bu gövde boşluklar ayıklandığında tam olarak `OK` olmalıdır.
Değerlendirmeler ve `complete_json` standart JSON yanıtını gerektirir.

Ana sayfa ve yan panel aynı asistan API'sini kullanır. Düz metin yanıtlarında
uygulama ve kaynak kartları boş kalır. Model yanıt nesnesini bir açıklamanın
ardından, kod bloğunda veya JSON dizesi olarak gönderirse asistan tek nesneyi
ayrıştırıp şemayı doğrular. Kartlar yalnız kullanıcının yetkili rehberlerinden
oluşturulur. Bozuk veya birden fazla yanıt nesnesi sohbet metni olarak gösterilmez.
Her iki biçimde de yanıt metni 8.000 karakterle, HTTP gövdesi 64 KiB ile sınırlıdır.

Yeni tüketicinin testinde transport sınırını mock edin; mesaj/policy izolasyonu,
başarılı sonuç, hatalı girdi, bozuk çıktı ve güvenli hata eşlemesini doğrulayın.
Bağımsız tüketiciler ortak mutable history, HTTP session veya kullanıcı cache'i
oluşturmaz; mevcut assessment adaptörünün prompt ve `ASSESSMENT_*` hata sözleşmesi
kendi modülünde kalır.

## AW Center Asistanı kullanımı ve veri akışı

Ana sayfada örnek soruyu seçmek metin kutusunu doldurur. Yazarken tarayıcı
yetkili menüdeki uygulamaları ve erişilebilir kısayolları yerel olarak eşleştirir.
Uygulama önerisine tıklamak mesajı göndermeden ilgili sayfayı açar. Metni
silince örnekler geri gelir. Yapay zekâ bağlantısı olmadan da bu arama çalışır.

Enter veya gönder düğmesi mesajı asistana iletir. Shift+Enter yeni satır açar.
Ana sayfa ve yan panel, asistan yanıtlarındaki Markdown başlıklarını, vurguları,
listeleri, tabloları ve kod bloklarını biçimlendirir. Kullanıcı mesajları düz
metin olarak görünür. Konuşma geçmişi özgün metni korur. Asistanın önerdiği uygulama
kartları tıklanınca açılır. Ortak kabuktaki `Assistant` düğmesi aynı konuşmayı
yan panelde açar. Ana sayfadaki `Son etkinlikler` düğmesi sağda son ziyaret edilen
sayfaları ve başarıyla tamamlanan işleri listeler. Bir sayfayı veya işin ayrıntılarını
açmak için adını seçin. Onay bekleyen, sıradaki ve devam eden işlerin sayılarını
`My Jobs` ekranında görebilir ve sayılara tıklayarak listeyi filtreleyebilirsiniz.
Asistan kullanım rehberlerinden yararlanır. Canlı belge
ve iş kayıtlarını okumaz, dosya yüklemez ve JIRA veya DOORS işlemi başlatmaz.

`GET /api/integrations/assistant/catalog/` yetkili uygulamaları ve
`configured`/`unconfigured`/`invalid`/`disconnected` durumunu verir.
`POST /api/integrations/assistant/chat/` `message`, `history` ve `current_path`
alır; ikisi de authenticated session kullanır, POST ayrıca CSRF ister. Sunucu
erişilebilir rehberleri ve doğrulanmış açık sayfayı seçer, prompt'u oluşturur,
merkezi client'ı çağırır ve `answer`, `applications`, `sources` sonucunu doğrular.
Provider yalnız mesajları, bounded konuşmayı ve rehber bağlamını görür; cookie,
profil, query, fragment ve browser credential'ı prompt'a eklenmez.

Model URL veya HTML/Markdown bağlantısı navigation yetkisi değildir. Backend
kimlikleri o request'in yetkili rehberlerinden çözer; frontend yalnız exact
registered internal route hedeflerini kabul eder. Modelin yazdığı HTML ve
bağlantılar metin olarak kalır. Markdown görselleri yüklenmez.
Servis kurulmamışsa panel generated answer yerine durum ve yetkili uygulama
bağlantıları sunar. Hatalarda güvenli detail gösterilir; `Try again` kullanıcının
aynı request'i yeniden göndermesidir ve user mesajını çoğaltmaz.

Konuşma yalnız session-scoped Pinia belleğindedir; database veya local/session
storage'a yazılmaz. Paneli kapatıp açmak ve uygulama değiştirmek sohbeti korur;
`New chat`, logout, kimlik değişimi ve session expiry temizler. Reset bekleyen
isteği abort eder ve generation fence eski sonucun yeni konuşmaya yazılmasını
engeller. Browser abort'u provider hesaplamasının durduğunu garanti etmez.

| Sınır | Değer |
| --- | --- |
| Güncel mesaj | 4.000 Unicode karakter |
| History | En fazla 12 user/assistant mesajı, toplam 24.000 karakter |
| Browser request | 64 KiB UTF-8 JSON |
| Açık path | 200 karakter; query/fragment çıkarılır |
| Yanıt metni | 8.000 karakter |
| Uygulama / kaynak | Her biri en fazla 4 |
| Rehber bağlamı | 64 KiB; yetkili mevcut sayfa ve ilgili rehberler seçilir |
| Asistan provider request | 1 MiB; JSON escaping ve rehber/history için ayrı bütçe |
| Provider response | En fazla 64 KiB |
| Rate limit | Kullanıcı başına dakikada 10 chat request |
| Asistan timeout | Connect en fazla 5 s, read en fazla 25 s; browser 35 s |

Provider timeout ve response sınırları seçilen configuration'ın sınırlarını
daraltır. Read timeout toplam wall-clock deadline değildir. Uzun analiz ve
durable job'lar bu senkron endpoint'in kapsamına girmez. İstemci en yeni complete
history mesajlarını hem karakter hem byte bütçesine göre tutar; server ayrıca
girdiyi doğrular. History içindeki eski assistant metni güvenilmeyen bağlamdır;
system/tool rolü browser'dan kabul edilmez.

## Rehber ekleme ve doğrulama

`backend/integrations/assistant/guide_data.json` içinde stable kimlik, başlık, amaç,
tipik ihtiyaçlar, input/output, adımlar, sınırlar ve canonical route ekleyin.
`catalog.py` bu veriyi immutable rehberlere doğrulayarak yükler.
Rehberi ilgili page/API/use-case davranışından doğrulayın. Project rehberlerinde
enabled project, capability ve mevcut domain rol filtrelerini koruyun; teknik
registry tek başına yetki vermez. Katalog frontend router/menu/access otoritesinin
yerine geçmez. Static provider metadata veya private record'ları rehbere koymayın.

Backend catalog/service/API testlerini ve frontend route contract testini yeni
rehberle güncelleyin. Tipik uygulama sorusu, belirsiz/desteklenmeyen istek,
yetkisiz hedef ve uydurma kimlik senaryolarını değerlendirin. İlgili komutlar:

```sh
# Repository kökünden
.venv/bin/python backend/manage.py test tests.integrations
npm --prefix frontend run test:unit -- tests/unit/assistant
npm --prefix frontend run test:e2e -- assistant.spec.ts session.spec.ts session-theme.spec.ts
npm --prefix frontend run format:check
npm --prefix frontend run typecheck
npm --prefix frontend run test:ci
npm --prefix frontend run build
# backend/ içinden, build sonrasında
../.venv/bin/python manage.py collectstatic --clear --noinput
../.venv/bin/python manage.py verify_frontend_artifact
```

E2E suite HTTP API sınırında fixture kullanır; provider çağırmaz. Gerçek lazy shell,
close/reopen/navigation/logout, retry/reset yarışları, literal malicious text,
geçersiz hedef, keyboard/Escape/focus ve light/dark responsive paneli doğrular.
375/1440px ve 820×390 reduced-motion ekran görüntüleri Playwright test output'una
kaydedilir. Mock geçişi canlı sağlayıcı erişimini veya yanıt kalitesini kanıtlamaz.
Canlı smoke için yalnız uydurma/generic sorular kullanın: “İki belgeyi karşılaştırmak
istiyorum”, “Where can I split a PDF?”, “Belgeyle işlem yapacağım”; ayrıca
desteklenmeyen özellik ve sahte yönlendirme isteğini kontrol edin. Production
CPython 3.11 eşliği ve provider smoke sonuçlarını ayrı raporlayın.

DDF assessment uses the same approved central service. Its original explanation
is now loaded from `DDF_ASSESSMENT_POLICY_FILE`; see
[private workflow configuration](private-workflow-configuration.md). The numbered
comment list, four classification labels and persistence contract are preserved.
