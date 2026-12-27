# DXL Generator

DXL Generator, Excel çalışma kitabının ilk sayfasındaki başlıkları DOORS object
attribute'larına eşleştirir ve DOORS'ta çalıştırılacak bağımsız bir DXL script üretir.

## Attribute adlarını modülden yükleme

DOORS Column Names varsayılan olarak manuel alanlardır. İsteğe bağlı **DOORS
Module Path** alanına modül yolunu girip **Load Attributes** butonuna basıldığında
mevcut Windows worker üzerinden yalnız object attribute adları okunur. Bu okuma
obje değerlerini export etmez. Worker kullanılamıyorsa manuel eşleştirme kullanılabilir.

İş tamamlanınca alanlar aranabilir, temizlenebilir, tek seçimli dropdown olur.
Listede aynı adla bulunan mevcut eşleştirmeler korunur; bulunmayanlar temizlenir ve
ilgili Excel kolonları kullanıcıya bildirilir. Unique Attribute seçimleri korunur.
Yüklü durumda modül yolu kilitlidir; aynı buton **Unload Attributes** gösterir.
Unload, seçilen adları manuel alanlarda korur ve modül yolunu yeniden düzenlenebilir
yapar. Yeni Excel yüklemek attribute listesini kaldırmaz.

Yükleme sırasında modül yolu, yükleme butonu ve Generate devre dışıdır; mevcut job
durumu ve cancellation ekranda gösterilir. Başarısız/iptal edilen okumada, boş liste
veya 1000 attribute sınırı aşımında manuel alanlar ve değerleri korunur. Ekran
kapatıldıktan veya yükleme sıfırlandıktan sonra eski sonuçlar uygulanmaz. Job URL
parametresi üzerinden geri dönüldüğünde tamamlanan attribute listesi yeniden okunur;
Excel dosyası ve eşleştirmeler browser storage'a kaydedilmez.

Modül yolu yalnız attribute keşfi içindir. Üretilen DXL, DOORS'ta mevcut açık
modülde çalışır; yüklenen listenin bu modüle ait olması kullanıcı tarafından
doğrulanmalıdır. Liste `Object Heading`, `Object Number` ve `Absolute Number`
alanlarını tekrarsız içerir; bu alanlar da 1000 ad sınırına dahildir. `Object
Number`, AttrDef olmayan bir pseudo attribute'dur ve DXL `number(Object)` ile
okunur. `Object Number` ve `Absolute Number` yalnız update modunda Unique
Attribute olabilir; yazma hedefi veya create eşleştirmesi olarak seçilmeleri
API ve arayüz tarafından reddedilir. `Object Heading` yazılabilir kalır.
Diğer attribute'ların yazma yetkisi DXL çalışırken kontrol edilir.

## Modlar ve unique alanlar

- **Update Existing Objects** varsayılan moddur. En az bir **Unique Attribute**
  seçilmelidir. Seçilen bütün değerler aynı objede eşleştiğinde yalnızca
  anahtar olarak seçilmeyen eşleştirilmiş alanları günceller.
  Aynı kombinasyon birden fazla objede varsa hepsini günceller. Eşleşmeyen satırı
  DXL output'ta uyarıyla atlar.
- **Create New Objects** modunda **Unique Attribute** seçimi isteğe bağlıdır.
  Script yeni objeleri Excel sırasıyla modül sonuna en üst seviyede ekler ve
  eşleştirilmiş bütün değerleri yazar. Filtreler ve mevcut alt objeler ekleme
  konumunu değiştirmez. Script başlangıçta son canlı üst seviye objeyi bulur ve
  her eklemeden sonra yeni objeyi sonraki satır için referans alır.
  - Seçim yoksa eşleştirilmiş hücrelerinden en az biri dolu olan her satır için
    yeni obje oluşturur. Tekrarlanan satırlar ayrı objeler oluşturur. Aynı
    scripti yeniden çalıştırmak da bu objeleri tekrar ekler.
  - Seçim varsa eşleşen canlı obje bulunduğunda satırı uyarıyla atlar.
    Aynı scriptin önceki satırlarında oluşturulan objeler de kontrole dahildir.

Her iki modda da birden fazla Unique Attribute seçilirse tümünün aynı objede
eşleşmesi gerekir (**AND**). Silinmiş objeler
eşleştirmeye dahil edilmez. Excel hücreleri mevcut sözleşmeye göre string'e
çevrilir ve baştaki/sondaki boşlukları temizlenir; değer eşleştirmesi büyük/küçük
harfe duyarlıdır. Unique hücrelerinden biri boşsa satır, gerçek Excel satır
numarasıyla uyarı verilerek atlanır. Tamamen boş mapped satırlar işlenmez.

Her Unique Attribute için **Exact match** (varsayılan) veya **Contains** seçilir.
Contains, Excel değerini DOORS değeri içinde büyük/küçük harfe duyarlı düz metin
olarak arar; regex veya wildcard yorumlamaz. İki yöntem aynı bileşik anahtarda
birlikte kullanılabilir. Create modunda da aynı eşleşme yöntemiyle mükerrerlik
kontrol edilir; Contains birden fazla mevcut objeyle eşleşebilir.

Script, DOORS'ta edit modunda açık olan mevcut modülde çalıştırılır. Başlamadan
önce bütün eşleştirilmiş attribute tanımlarının mevcut ve object attribute olması
kontrol edilir. Object Number bu kontrolün pseudo attribute istisnasıdır.
Eksik attribute oluşturulmaz. `SetObjectAttribute` script içinde tanımlıdır; hedef objeyi,
attribute tanımını ve yazma yetkisini kontrol eder. Değerin attribute tipine uygun
olması gerekir; DOORS'un reddettiği yazma hataları yakalanır.

Date taban türündeki alanlarda gerçek Excel tarih hücreleri, `dd.MM.yyyy` ve
`yyyy-MM-dd` metinleri desteklenir. Excel tarih/saat hücrelerinden yalnız takvim
günü alınır; saat dilimi dönüşümü uygulanmaz. Sayısal Excel serial değerleri
tarih hücresi olarak biçimlendirilmedikçe tahmin edilmez. Metin hedeflerinde
mevcut string dönüşümü korunur; tarih için ayrıca ISO takvim değeri taşınır.
Script hedef attribute'un gerçek türünü okur, tarihleri açık formatla ayrıştırıp
geri biçimlendirerek doğrular ve `Date` değeri atar. Tarih anahtarlarında Exact
match takvim tarihine göre, Contains ISO tarih metnine göre çalışır (örneğin
`2026-10`); tam TR tarih girdisi de ISO'ya çevrilir. Boş hücre mevcut alan
temizleme davranışını korur.

Boş anahtardan dolayı atlanacak satırlar dışında, yazılacak tarihler ve Exact
match tarih anahtarları ilk değişiklikten önce doğrulanır. Geçersiz veya DOORS'un
desteklemediği tarih ve özel Date türünün min/max sınırını aşan değerler
satır/alan bilgisiyle scripti durdurur; metin alanındaki
aynı içerik tarih olarak reddedilmez. Diğer runtime hataları için rollback
garantisi yoktur.

Attribute okuma/yazma veya obje oluşturma hatasında script durur. Önceki
değişiklikler ve hata alan objede kısmi yazmalar modülde kalabilir; script
transaction/rollback sağlamaz ve otomatik kaydetmez. Kullanıcı modülü inceleyerek
değişiklikleri kaydetmeli veya kendi DOORS oturumunda geri almalıdır.
Obje oluşturma hatası, kaynak Excel satır numarasıyla birlikte gösterilir.
Bağımsız script `pragma runLim, 0` ile DOORS'un varsayılan DXL yürütme döngüsü
sınırını kaldırır. Worker işleri kendi süre sınırlarına tabidir.

## API

Attribute keşfi: authenticated, CSRF korumalı
`POST /api/integrations/doors/module-attributes-jobs/`, JSON `{ "module_path":
"/Project/Module" }` ve `Idempotency-Key` header'ı kabul eder. Mevcut `doors.run_dxl`
job'ında `list_attributes` allowlist işlemi çalışır. Owner-only, SHA-256 doğrulanan
sonuç artifact'ı `{ "type": "doors_module_attributes", "schema_version": 1,
"module_path": "...", "attributes": ["Object Text"], "operation_result": {...} }`
biçimindedir. Eksik/truncated liste başarı olarak yayımlanmaz.

Authenticated, CSRF korumalı `POST /api/integrations/doors/script/` multipart alanları:

- `file`: `.xlsx` veya `.xlsm` çalışma kitabı; formül/makro çalıştırılmaz.
- `json`: `[{"excel": "Column", "doors": "Attribute", "search": true, "match_mode": "exact"}]` mapping dizisi.
  `search`, arayüzdeki Unique Attribute seçimini temsil eder ve varsayılanı
  `false` değeridir. Yalnızca `update` modunda en az bir eşleştirmede
  `search: true` gerekir. Excel kolonları ve hedef attribute adları ayrı ayrı
  benzersiz olmalıdır.
  `match_mode`, `exact` (varsayılan) veya `contains` olabilir; diğer değerler
  reddedilir. Arama olmayan alanlarda eşleşme yöntemi kullanılmaz.
- `mode`: `update` veya `create`; verilmezse `update`. Diğer değerler reddedilir.

Response: `{ "script": "...", "row_count": 1, "mapping_count": 1 }`.
`row_count`, scriptte değerlendirilecek boş olmayan mapped satır sayısıdır;
DOORS'ta değiştirilen/oluşturulan obje sayısı değildir. Upload, workbook ve script
boyut limitleri korunur; workbook veya upstream hata ayrıntıları API'ye sızdırılmaz.

DXL navigation, object creation ve attribute erişimi için kaynak:
[IBM DXL Reference Manual](https://download.boulder.ibm.com/ibmdl/pub/software/rationalsdp/documentation/product_doc/DOORS/version_9-2/dxl_reference_manual.pdf).
Yerel contract testleri DXL metnini doğrular; gerçek DXL derleme ve çalışma
doğrulaması Windows + IBM DOORS üzerinde yapılmalıdır.

Üretilen bütün `if/else` gövdeleri süslü parantezli statement bloklarıdır.
DXL'de bloksuz koşullu atamalar, dallar farklı türler döndürdüğünde
`incorrect arguments for (if)` hatasına yol açabilir; özellikle `Date` ve
`string` attribute atamaları ayrı bloklarda tutulur. Regresyon testi update ve
create çıktılarındaki bütün koşulları, string literal ve yorumları ayırarak
bu kurala göre denetler. Bu kontrol tam bir DXL derleyicisi değildir.

Windows kabul kontrolünde disposable formal modülde üç sistem alanının keşfini,
Object Number ile aramayı, karma Exact/Contains anahtarlarını ve create
mükerrerliğini kontrol edin. Create modunda Unique Attribute seçmeden aynı
veriyi içeren iki satırın iki ayrı obje oluşturduğunu doğrulayın.
Yazılabilir Date alanına gerçek Excel tarihi,
TR/ISO metin, artık yıl ve boş hücre yazın; `29.02.2025` gibi geçersiz bir
tarihin herhangi bir değişiklik yapılmadan satır/alan bilgisiyle durduğunu
doğrulayın. Farklı DOORS locale ayarlarında günün aynı kaldığını ve scriptin
otomatik kaydetmediğini kontrol edin.
Hem update hem create çıktısını Date ve metin alanları birlikte eşleştirilmişken
çalıştırın; dolu tarih, boş tarih ve metin yazma dallarının derlendiğini ve
beklenen değeri yazdığını doğrulayın.
