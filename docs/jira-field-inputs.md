# JIRA alan değerleri

Subtask ve task taslaklarında alanın live create metadata şeması sunucu tarafındaki
`integrations/jira/field_values.py` üzerinden doğrulanır ve payload'a çevrilir.
Subtask worker tüm satırları ilk create çağrısından önce yeniden kontrol eder.

- Metin, tarih (`YYYY-MM-DD`), saat dilimi içeren ISO tarih-saat, boolean,
  sayı ve tam sayı desteklenir. Sayısal metinler sayıya çevrilir; NaN, sonsuz
  ve tam sayı alanlarındaki kesirler reddedilir.
- User, option, priority, component, version ve group alanları JIRA nesne
  referanslarına çevrilir. Seçenekler mümkünse sabit ID ile gönderilir.
  Eski listelerdeki seçenek adları benzersiz olduklarında kullanılabilir.
- Array alanları liste bekler; her öğe kendi şemasına göre çevrilir.
- Cascading select alanında üst seçim değiştiğinde alt seçim temizlenir.
  Backend alt seçimin doğru üst seçime ait olduğunu doğrular.
- İstekler scalar değerleri ve sınırlı `id`, `name`, `key`, `accountId`, `value`
  referanslarını kabul eder. Cascading alanlarda bir `child` referansı eklenebilir.
  Tam issue nesneleri veya keyfi JSON nesneleri payload'a aktarılmaz.
- Tanınmayan eklenti/object şemaları için nesne biçimi tahmin edilmez.
  Desteklenmeyen zorunlu alanlar oluşturmayı engeller. Böyle alanlara destek
  eklemek için ilgili JIRA eklentisinin create sözleşmesi gereklidir.

JIRA izinleri, workflow validator'ları veya metadata dışındaki eklenti kuralları
uzak sunucuda yine hata üretebilir; yerel tip doğrulaması bu kuralları garanti etmez.
Referans: https://developer.atlassian.com/server/jira/platform/jira-rest-api-examples/

## Uygulama izinleri

`integrations/0001_baseline_20261228` migration’ı sonrasında Superuser, **Administration → Users → Manage → JIRA applications** bölümünde kullanıcıya izin verir ve **Save changes** ile kaydeder. Mevcut proje rolleri otomatik olarak uygulama iznine dönüştürülmez. Bağlantı kuran herkes sekmeleri görür. İzin değiştiğinde açık sayfayı yenileyin. **Via role** işaretli erişimi kaldırmak için ilgili ortak rolü veya üyeliği de düzenleyin.

| Araç | Django izni |
| --- | --- |
| Watcher | `integrations.use_jira_watcher` |
| Subtasks (List ve Excel) | `integrations.use_jira_subtasks` |
| Meeting Minutes | `integrations.use_jira_minutes` |
| DCC Creator | `integrations.use_jira_dcc` |
| Documents | `integrations.use_jira_documents` |

Toplantı görevi yayımlamak için Meeting Minutes iznine ek olarak `integrations.publish_jira_minutes` gerekir. Toplantı aksiyonları Meeting Minutes kapsamındadır. Proje eşlemesi veya şablon kullanan işlemler için ilgili yapılandırma geçerli olmalıdır.

## Word şablonlarında JIRA alanlarını kullanma

**JIRA → Documents** sekmesi `/app/jira?jira_tab=documents` adresindedir. JIRA hesabınızı **Integration Hub** üzerinden bağladıktan sonra sekme açılır. Şablon yayımlayacak kullanıcıya veya gruba Documents iznine ek olarak `integrations.manage_jira_document_templates` iznini verin. Belge üretmek için bağlı hesabın ilgili JIRA kaydını okuyabilmesi gerekir.

Şablon tablosunu `integrations/0001_baseline_20261228` migration'ı oluşturur. Tablo hazır ve katalog boşsa **No published templates** görünür. Kütüphane veritabanı güncellemesi istiyorsa, yöneticinin çalışan profilin veritabanındaki bekleyen migration'ları uygulaması gerekir.

Her iki sekmede de kayıt anahtarı (`ABC-14`), JIRA kayıt bağlantısı (`/browse/ABC-14` veya `/projects/ABC/issues/ABC-14` ile biten tam adres) ya da `selectedIssue=ABC-14` içeren pano bağlantısı kullanabilirsiniz. Yapıştırdığınızda arama otomatik başlar. Elle yazarsanız Enter'a basın veya **Look up issue** düğmesini seçin. Sunucu yalnız yapılandırılmış JIRA adresine ait bağlantıları kabul eder.

**Template library** sekmesinde bir DOCX ve örnek issue seçin. Örneğin, başlıkta ve üst bilgide kullanılan `{{Belge adı}}` alanını JIRA Summary alanına bir kez bağlayabilirsiniz. Eşleştirmediğiniz `{{Hazırlayan notu}}` için belge üretilirken tek bir isteğe bağlı metin kutusu açılır. Alan adları büyük/küçük harfe duyarlıdır. Kaynak DOCX ortak katalogda kullanılacağı için içerdiği sabit metin ve görselleri yayımlamadan önce kontrol edin.

**Generate document** sekmesinde hedef task veya subtask linkini girin. Ekran aynı JIRA projesi ve issue türü için yayımlanmış şablonları gösterir. Üretim anındaki JIRA değerleri kullanılır. Bağlı bir alan boşsa dosyada boş kalır. Artık okunamayan alanlar için publisher eşleştirmeyi güncelleyebilir. Sonucu ekrandan veya Job Center üzerinden indirebilirsiniz.

API uçları `/api/integrations/jira/` altındadır. `document-templates/` kataloğu listeler ve yeni şablon kabul eder. `document-templates/inspect/` yüklenen dosyadaki alanları döndürür. Detay adresine yapılan PATCH güncel `version` gerektirir. `document-generation/resolve/` hedef issue için seçenekleri getirir. `document-generation/jobs/` ise `issue`, `template_id`, `version`, isteğe bağlı `manual_values` ve `Idempotency-Key` başlığı ile özel bir DOCX işi başlatır. Tekrar gönderim için aynı anahtar kullanılır. Şablon değişmişse sunucu 409 döndürür. Kullanıcı **Look up issue** ile güncel seçenekleri yükler.
