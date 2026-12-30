# AW Center Teamcenter bağlantısı

**Integration Hub → Teamcenter → Connect** üzerinden açık Active Workspace oturumunuzun `JSESSIONID` ve `XSRF-TOKEN` değerlerini girin. Aynı oturumda `_csrf` çerezi varsa onu da ekleyin. Her alana yalnızca ilgili değeri girin. **Verify connection** kişisel oturumunuzu doğrular. Servis erişilebilirliği ayrı gösterilir.

**Teamcenter** (`/app/teamcenter`) ekranında doküman numarasını girip **Find issues** düğmesini veya Enter tuşunu kullanın. Tam metin aramasında benzer numaralar da dönebilir. Sonuçları doküman numarası ve adıyla kontrol edin. Her sayfada Teamcenter sırasıyla beş doğrudan sonuç taranır. Yalnız `awp0CellProperties` içinde dolu `Revision` alanı olan kayıtlar gösterilir. İlk sonuç en yeni veya yayımlanmış revizyon olmayabilir. İlgili sayfada revizyon yoksa **Next** ile devam edebilirsiniz.

**Developer → Teamcenter** (`/app/developer/teamcenter`) teknik araçlarını yalnız staff kullanıcılar kendi bağlantılarıyla açabilir. Test ekranı gerçek Teamcenter verileri üzerinde çalışır. Özellik güncellemesi dış sistemde değişiklik yapar.

## Compliance Docs üzerinden revizyon kontrolü

Belge veya kapak revizyonuna çift tıklayın. Klavyeyle hücredeki düğmeye odaklanıp Enter tuşuna da basabilirsiniz. Hücrede kayıtlı değer kalır. **DP** DocProof sonucunu, **TC** Teamcenter sonucunu gösterir. Karşılaştırma belgeyi değiştirmez. Ayrıntıları yeniden açmak için hücreye bir kez tıklayın. **Yenile** iki kaynağı tekrar sorgular.

Teamcenter aramasında yalnızca numarası tam eşleşen belgenin `Released` revizyonları karşılaştırılır. En yüksek Issue etiketi esas alınır. Örneğin 10, 9'dan sonra gelir. `In Work` revizyonları ayrıntılarda ayrı gösterilir. Daha fazla sonuç varsa en çok 20 sayfa taranır. Sonuçlar tamamlanamazsa karşılaştırma yapılmaz.

Revision Lookup ve Compliance Docs, seçilen revizyonun `date_released` değerini İstanbul saatine göre `dd.MM.yyyy HH:mm` biçiminde gösterir. Finder alanı döndürmezse aynı sayfadaki yayımlanmış revizyonların eksik alanları tek bir `getProperties` çağrısıyla istenir. API, saat dilimi bilgisi içeren ISO zamanını `released_at` alanında döndürür. Eksik veya geçersiz tarih ekranda “—” olarak görünür. Kontrol, kayıtlı belge tarihini değiştirmez.

**Revizyonları kontrol et** menüsünden DocProof, Teamcenter veya her iki kaynağı seçebilirsiniz. Geçerli sayfadaki her farklı belge ve kapak numarası bir kez kontrol edilir. Yalnızca Dashboard erişimi olan hesaplar DocProof ile sınırlıdır.

## Sürüm ve kanıt

Çalışan örnekteki ağ çağrısı `/tc/RestServices/Internal-AWS2-2025-06-Finder/performSearchViewModel6` ve sağlayıcı `Awp0FullTextSearchProvider`. Bu sözleşmenin tarihi [Teamcenter 2506](https://blogs.sw.siemens.com/teamcenter/whats-new-in-teamcenter/) dönemiyle uyumlu. Daha yeni kurulumlar da önceki sözleşmeleri sunabilir. Dosyadan tam ürün, yama ve Active Workspace istemci sürümü çıkarılamaz. Sunucunun bildirdiği derlemeyi olduğu gibi kaydedin. [Oturum yanıtı örneği](https://www.postman.com/teamcenter-developers/teamcenter-api/documentation/6485jye/1-soa?entity=request-25814389-8a811e39-38e4-4c5e-a334-0b64a0766292) bu alanı gösterir.

Örnek oturum çerezleriyle doğrudan arama yapıyor. İçindeki `getViewModelProperties2` çağrısı kapalı ve gövdesi boş. Alan okumaları için `getProperties` kullanılır. Ek SOA işlemleri için [Teamcenter Connector referansı](https://docs.mendix.com/appstore/industry/teamcenter-connector/teamcenter-reference/) ve [kayıtlı sorgu örneği](https://tc.xcelerator.us/docs/developer/tc-verify-and-cleanup) esas alındı. Kurulumdaki Services Reference ve test ortamı son doğrulama kaynağıdır. Özellikle iç Finder servisini sürüm yükseltmelerinde tekrar sınayın.

## Bağlantı ayarları

Ayarları web sunucusuna ve genel iş yürütücüsüne aynı güvenli ortamdan verin. Depoya, tarayıcıya, URL'ye veya hata kaydına kimlik bilgisi koymayın.

| Ayar | Kullanım |
| --- | --- |
| `TEAMCENTER_BASE_URL` | HTTPS uygulama kökü, örneğin `https://tc.example.test/tc`. |
| `TEAMCENTER_FMS_FILES_URL` | İsteğe bağlı HTTPS dosya koleksiyonu, örneğin `https://files.example.test/fmsRest/v1/files`. Boşsa dosya indirme kapalı kalır. |
| `TEAMCENTER_SERVICE_ROOT` | Örnekteki varsayılan `RestServices`. Kurulumun öngördüğü kök farklıysa yöneticiyle doğrulayın. |
| `TEAMCENTER_CERTIFICATE_FILE` | Gerekiyorsa kurum CA zincirini içeren PEM dosyasının mutlak yolu. TLS doğrulamasını açık tutun. |
| `INTEGRATION_CREDENTIAL_ENCRYPTION_KEY` | Kişisel bağlantıları şifreleyen mevcut uygulama anahtarı. Web ve iş yürütücüsü aynı anahtarı kullanır. |

Önceki ortak hesap, parola ve oturum ayarlarını ortam dosyalarından çıkarın. Bağlantılar kullanıcı ve sunucu adresine bağlıdır. Çerezler şifreli olarak en fazla bir saat kullanılır. AW Center oturumunu kapatmak, **Disconnect** seçmek veya Teamcenter'ın oturumu reddetmesi bağlantıyı geçersiz kılar. Teamcenter tarayıcı oturumunuz açık kalır. Çerezleri komuta, URL'ye, günlüğe veya destek kaydına eklemeyin.

## Kurum içinde doğrulama

1. Depo kökünde `.venv\Scripts\python.exe backend\manage.py check_teamcenter` komutuyla yapılandırmayı ve sunucu erişimini doğrulayın. Bu komut kişisel hesap kullanmaz. Eski `--search` seçeneği kullanıcıyı Developer ekranına yönlendiren bir hata verir.
2. Integration Hub üzerinden bağlanın. Bilinen bir dokümanı Teamcenter ekranında sorgulayın ve revizyonları Active Workspace ile karşılaştırın. Teknik kontroller için Developer ekranında **Verify connection** ile sunucu sürümünü kontrol edin.
3. **Search** bölümünde aynı terimle arayın. UID, ad, revizyon ve yayımlanma durumunu Active Workspace ile karşılaştırın. Sonuçtaki UID ile A nesnesini, **Use as B** ile karşılaştırılacak ikinci nesneyi seçin. **Compare** ham alan değerlerini sıralarıyla karşılaştırır. Okunamayan değerler `Unavailable`, bilinen boş listeler `[]` görünür.
4. Bilinen bir revizyon için **Where used**, **Show linked objects** ve **Item revision** sonuçlarını doğrulayın. Şirketin nesne tipleri ve ilişki adları farklı olabilir. **Saved Queries** içinde UID ile kayıtlı sorgu çalıştırılır. Her satıra bir `alan=değer` girin.
5. Yazmaları önce test ortamında tek bir deneme nesnesiyle sınayın. Yönetici **Read current values** ile mevcut değerleri inceleyip **Queue property update** ile işi kuyruğa ekler. Sonucu Job Center'dan izleyin ve alanları yeniden okuyun. Önizleme harici nesneyi kilitlemez.

## API ve servisler

Kök `/api/integrations/teamcenter/`. Django oturumu gereklidir. POST ve DELETE işlemlerinde Django CSRF doğrulaması uygulanır. `connection/` GET, POST ve DELETE ile bağlantı durumunu, doğrulamayı ve bağlantının kesilmesini yönetir. `document-issue/` POST gövdesinde `document_number` ve isteğe bağlı `start` alır. Yanıtta `results` ve `next_start` bulunur. Teknik okuma ve yazma işlemleri staff yetkisi gerektirir. İstemci servis yolu veya hedef sunucu seçemez. `status/` ve `saved-queries/` GET ile, diğer tablo satırları POST ile çağrılır.

| AW Center yolu | Teamcenter işlemi | Girdi veya sınır |
| --- | --- | --- |
| `status/` | Yerel yapılandırma | Gizli değer içermez |
| `probe/` | `Core-2007-01-Session/getTCSessionInfo` | `{}` |
| `search/` | `Internal-AWS2-2025-06-Finder/performSearchViewModel6` | `{"text":"Assembly","start":0,"limit":25}` |
| `items/resolve/` | `Core-2007-01-DataManagement/getItemFromId` | `item_id` ile `revision` veya `count` (1–50) |
| `saved-queries/` | `Query-2006-03-SavedQuery/getSavedQueries` | Hesabın görebildiği sorgular |
| `saved-queries/execute/` | `Query-2008-06-SavedQuery/executeSavedQueries` | `query_uid`, eşit uzunlukta `entries` ve `values`, `maximum` en fazla 1000 |
| `objects/load/` | `Core-2007-09-DataManagement/loadObjects` | `uids` en fazla 250 |
| `objects/properties/` | `Core-2006-03-DataManagement/getProperties` | `objects` en fazla 250, `properties` en fazla 100 |
| `objects/compare/` | Tek toplu `getProperties` | İki farklı `objects` kaydı ve `properties` |
| `objects/related/` | `getProperties` ardından toplu `loadObjects` | `{"object":{"uid":"R1"},"relation":"IMAN_specification"}` |
| `objects/workflow-status/` | Tek `getProperties` çağrısı | `{"uid":"R1","type":"ItemRevision"}` |
| `datasets/download/` | `ref_list`, `original_file_name`, `getFileReadTickets`, ardından FMS | `{"dataset":{"uid":"D1","type":"Dataset"},"file_uid":"F1"}` |
| `objects/where-used/` | `Core-2007-01-DataManagement/whereUsed` | `objects` en fazla 25, `levels` 1–5, isteğe bağlı `precise` ve `rule_uid` |
| `property-update-jobs/` | İş yürütücüsünde `Core-2010-09-DataManagement/setProperties` | Yönetici, `Idempotency-Key`, tekil UID başına bir kayıt ve en fazla 50 nesne |

Kuyruğa alınan yazma işlemi iş sahibinin bağlantı sürümünü taşır. Bağlantı değiştiğinde veya süresi dolduğunda iş yeni hesaba aktarılmaz. Önceki sürümden kalan bağlantı sürümsüz işler çalıştırılmaz. Güncel durumu doğrulayıp gerekiyorsa yeni bir istek oluşturun.

`objects` girdisi `[{"uid":"R1","type":"ItemRevision"}]` biçimindedir. Arama ve ilişki sayfalarında `results`, `start`, `total` ve `next_start` döner. Toplam bilinmiyorsa `total` null olur. Sayfa boyutu 1–100, başlangıç 0–100000 aralığındadır. İlişki seçenekleri `revision_list`, `items_tag`, `IMAN_specification`, `IMAN_reference`, `IMAN_Rendering`, `contents`, `ref_list` ve `release_status_list` ile sınırlıdır. Dosya ilişkileri yalnız üst veri döndürür.

### İş akışı ve dosya indirme

Developer ekranındaki Teamcenter aramasında nesneyi seçip **Workflow status** düğmesine basın. `get_workflow_status`, `process_stage_list` aşamalarını ve `release_status_list` yayın durumlarını ayrı döndürür. Eksik alanları boş listeye dönüştürmez. Bu alanların erişilebilirliğini kurulumun nesne tipleri için kontrol edin. [Örnek Teamcenter nesne alanları](https://docs.snaplogic.com/snaps/examples/sp-plm-tc/example-resolve-resolve-object/example-resolve-resolve-object) iki özelliği gösterir.

Veri kümesini seçip **Linked objects → Dataset files → Show linked objects** yolunu izleyin. İndirme etkinse her `ImanFile` satırındaki **Download** düğmesi yalnızca o dosyayı indirir. Birden çok dosya varsa Python çağrısında da `file_uid` zorunludur. `download_dataset` üyeliği yeniden doğrular, dosya adına bakar ve [SOA dosya okuma bileti](https://docs.mendix.com/appstore/industry/teamcenter-connector/teamcenter-reference/) alır. Bilet, oturum çerezleri taşımayan ayrı bir HTTPS isteğiyle [kurumun FMS dosya yolunda](https://teamviewer.scene7.com/is/content/teamviewergmbh/knowledge-hub/teamviewer-frontline/en/0000frontinecommand/spatial-/teamcenterpdfs/bom-integration-installation-manual-frontline-spatial.pdf#page=13) kullanılır. Yönlendirme kabul edilmez. Tarayıcı yalnızca dosya verisini ve güvenli adı alır.

İki işlem de personel yetkisi ve kişisel Teamcenter bağlantısı gerektirir. İndirme için TLS doğrulaması açık olmalıdır. Mevcut 10 MiB yanıt sınırı dosyada da geçerlidir. Canlıya almadan önce test ortamında birden çok dosyası olan bir veri kümesiyle eşleşen UID, dosya boyutu ve dosya içeriğini kontrol edin. Bilet yanıtının serileştirme şekli ve dosya koleksiyonu yolu kuruluma göre doğrulanmalıdır. Bilet, oturum bilgisi veya gerçek dosya içeriğini tanılama kaydına eklemeyin.

### Python otomasyonu

Staff yetkisi doğrulanmış bir Django isteğinde tek oturumda sınırlı bir arama ve toplu özellik okuması yapılabilir.

```python
from integrations.teamcenter.models import ModelReference
from integrations.teamcenter.services import execute_with_client

def revision_report(client):
    revisions = [
        ModelReference(hit["uid"], hit["type"] or "WorkspaceObject")
        for hit in client.iter_search("Assembly", maximum=100, page_size=25)
        if hit["revision"]
    ]
    if not revisions:
        return {}
    return client.get_properties(revisions, ["object_name", "release_status_list"])

report = execute_with_client(revision_report, owner=request.user)
```

`iter_search` en fazla 1000 benzersiz sonuç verir. Sağlayıcı aynı sayfayı tekrarlarsa hata üretir. Oturum kapanmadan yinelemeyi tamamlayın. Örnekteki revizyon filtresi İngilizce hücre etiketi veya `item_revision_id` değerine dayanır.

### Yazma güvenliği

Örnek istek gövdesi `{"updates":[{"object":{"uid":"R1","type":"ItemRevision"},"properties":{"object_desc":["Reviewed"]}}]}`. Aynı isteği yeniden gönderirken aynı idempotency anahtarını kullanın. İş yürütücüsü yetkiyi tekrar denetler. Bağlantı kesintisi, kısmi hata veya eksik `updated` listesi durumunda otomatik yeniden yazma yapılmaz. `reconciliation_required` durumunda iş sahibi yönetici `GET property-update-jobs/<job_id>/proposal/` ile teklifi ve güncel alanları karşılaştırmalıdır. Harici çağrı için atomik geri alma garantisi yoktur.
