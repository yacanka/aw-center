# AW Center Teamcenter bağlantısı

**Integration Hub → Teamcenter** üzerinden `/app/teamcenter/agent` ekranını açın. **Verify connection** sunucuya oturum bilgisi isteği gönderir ve `serverVersion` değerini gösterir. Entegrasyon kataloğunun yapılandırma ve ağ kontrolleri ayrı çalışır.

## Sürüm ve kanıt

Çalışan örnekteki ağ çağrısı `/tc/RestServices/Internal-AWS2-2025-06-Finder/performSearchViewModel6` ve sağlayıcı `Awp0FullTextSearchProvider`. Bu sözleşmenin tarihi [Teamcenter 2506](https://blogs.sw.siemens.com/teamcenter/whats-new-in-teamcenter/) dönemiyle uyumlu. Daha yeni kurulumlar da önceki sözleşmeleri sunabilir. Dosyadan tam ürün, yama ve Active Workspace istemci sürümü çıkarılamaz. Sunucunun bildirdiği derlemeyi olduğu gibi kaydedin. [Oturum yanıtı örneği](https://www.postman.com/teamcenter-developers/teamcenter-api/documentation/6485jye/1-soa?entity=request-25814389-8a811e39-38e4-4c5e-a334-0b64a0766292) bu alanı gösterir.

Örnek oturum çerezleriyle doğrudan arama yapıyor. İçindeki `getViewModelProperties2` çağrısı kapalı ve gövdesi boş. Alan okumaları için `getProperties` kullanılır. Ek SOA işlemleri için [Teamcenter Connector referansı](https://docs.mendix.com/appstore/industry/teamcenter-connector/teamcenter-reference/) ve [kayıtlı sorgu örneği](https://tc.xcelerator.us/docs/developer/tc-verify-and-cleanup) esas alındı. Kurulumdaki Services Reference ve test ortamı son doğrulama kaynağıdır. Özellikle iç Finder servisini sürüm yükseltmelerinde tekrar sınayın.

## Bağlantı ayarları

Ayarları web sunucusuna ve genel iş yürütücüsüne aynı güvenli ortamdan verin. Depoya, tarayıcıya, URL'ye veya hata kaydına kimlik bilgisi koymayın.

| Ayar | Kullanım |
| --- | --- |
| `TEAMCENTER_BASE_URL` | HTTPS uygulama kökü, örneğin `https://tc.example.test/tc`. |
| `TEAMCENTER_SERVICE_ROOT` | Örnekteki varsayılan `RestServices`. Kurulumun öngördüğü kök farklıysa yöneticiyle doğrulayın. |
| `TEAMCENTER_CERTIFICATE_FILE` | Gerekiyorsa kurum CA zincirini içeren PEM dosyasının mutlak yolu. TLS doğrulamasını açık tutun. |
| `TEAMCENTER_AUTH_MODE=cookie` | `TEAMCENTER_JSESSIONID`, `TEAMCENTER_XSRF_TOKEN` ve kurum gerektiriyorsa `TEAMCENTER_CSRF_TOKEN` aynı oturumdan gelir. Sonuncusu ayrı `_csrf` çerezidir. XSRF çerezi URL çözümlemesinden sonra başlığa aktarılır. Süre bitince oturum değerlerini birlikte yenileyin. |
| `TEAMCENTER_AUTH_MODE=password` | Varsayılan mod. `TEAMCENTER_USERNAME` ve `TEAMCENTER_PASSWORD` ayrı ayrı UTF-8 Base64 biçiminde verilir. Base64 gizlilik sağlamaz. Gerekiyorsa `TEAMCENTER_GROUP` ve `TEAMCENTER_ROLE` seçin. Bu modda oturum çerezlerini boş bırakın. |

AW Center oturumu açmış kullanıcıların okuma istekleri aynı Teamcenter hesabının yetkileriyle yapılır. Entegrasyon hesabına yalnız bu kitlenin görebileceği veriler için erişim verin. Kullanıcıların farklı Teamcenter erişim sınırları varsa ortak hesabı devreye almadan önce yetki ayrımını tasarlayın. Yalnız okuma gereken ortamda hesap yazma yetkisi taşımamalı.

## Kurum içinde doğrulama

1. AW Center'ın seçili ortamını yükleyin. Depo kökünden `.venv\Scripts\python.exe backend\manage.py check_teamcenter` çalıştırın veya **Verify connection** kullanın. Eksik sürüm, geçersiz oturum ve beklenmeyen yanıt hatadır.
2. `.venv\Scripts\python.exe backend\manage.py check_teamcenter --search` çalıştırıp standart girdiye bilinen bir arama terimi girin. Çıktıda yalnız sürüm ve ilk sayfadaki en fazla beş kaydın sayısı yer alır. Sıfır sonuç, beklediğiniz kayda erişim kanıtı sağlamaz.
3. **Search** bölümünde aynı terimle arayın. UID, ad, revizyon ve yayımlanma durumunu Active Workspace ile karşılaştırın. Sonuçtaki UID ile A nesnesini, **Use as B** ile karşılaştırılacak ikinci nesneyi seçin. **Compare** ham alan değerlerini sıralarıyla karşılaştırır. Okunamayan değerler `Unavailable`, bilinen boş listeler `[]` görünür.
4. Bilinen bir revizyon için **Where used**, **Show linked objects** ve **Item revision** sonuçlarını doğrulayın. Şirketin nesne tipleri ve ilişki adları farklı olabilir. **Saved Queries** içinde UID ile kayıtlı sorgu çalıştırılır. Her satıra bir `alan=değer` girin.
5. Yazmaları önce test ortamında tek bir deneme nesnesiyle sınayın. Yönetici **Read current values** ile mevcut değerleri inceleyip **Queue property update** ile işi kuyruğa ekler. Sonucu Job Center'dan izleyin ve alanları yeniden okuyun. Önizleme harici nesneyi kilitlemez.

## API ve servisler

Kök `/api/integrations/teamcenter/`. Django oturumu gereklidir. POST işlemlerinde Django CSRF doğrulaması uygulanır. İstemci servis yolu veya hedef sunucu seçemez. `status/` ve `saved-queries/` GET ile, diğer tablo satırları POST ile çağrılır.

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
| `objects/where-used/` | `Core-2007-01-DataManagement/whereUsed` | `objects` en fazla 25, `levels` 1–5, isteğe bağlı `precise` ve `rule_uid` |
| `property-update-jobs/` | İş yürütücüsünde `Core-2010-09-DataManagement/setProperties` | Yönetici, `Idempotency-Key`, tekil UID başına bir kayıt ve en fazla 50 nesne |

Parola modunda `Core-2011-06-Session/login` ve `Core-2006-03-Session/logout` kullanılır. Çerez modunda paylaşılan oturum Teamcenter tarafında kapatılmaz.

`objects` girdisi `[{"uid":"R1","type":"ItemRevision"}]` biçimindedir. Arama ve ilişki sayfalarında `results`, `start`, `total` ve `next_start` döner. Toplam bilinmiyorsa `total` null olur. Sayfa boyutu 1–100, başlangıç 0–100000 aralığındadır. İlişki seçenekleri `revision_list`, `items_tag`, `IMAN_specification`, `IMAN_reference`, `IMAN_Rendering`, `contents`, `ref_list` ve `release_status_list` ile sınırlıdır. Dosya ilişkileri yalnız üst veri döndürür.

### Python otomasyonu

Django bağlamında tek oturumda sınırlı bir arama ve toplu özellik okuması yapılabilir.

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

report = execute_with_client(revision_report)
```

`iter_search` en fazla 1000 benzersiz sonuç verir. Sağlayıcı aynı sayfayı tekrarlarsa hata üretir. Oturum kapanmadan yinelemeyi tamamlayın. Örnekteki revizyon filtresi İngilizce hücre etiketi veya `item_revision_id` değerine dayanır.

### Yazma güvenliği

Örnek istek gövdesi `{"updates":[{"object":{"uid":"R1","type":"ItemRevision"},"properties":{"object_desc":["Reviewed"]}}]}`. Aynı isteği yeniden gönderirken aynı idempotency anahtarını kullanın. İş yürütücüsü yetkiyi tekrar denetler. Bağlantı kesintisi, kısmi hata veya eksik `updated` listesi durumunda otomatik yeniden yazma yapılmaz. `reconciliation_required` durumunda iş sahibi yönetici `GET property-update-jobs/<job_id>/proposal/` ile teklifi ve güncel alanları karşılaştırmalıdır. Harici çağrı için atomik geri alma garantisi yoktur.
