# IBM DOORS Classic bağlayıcısı

AW Center'da **Developer → DOORS** sayfasındaki **Module path** alanına modülü girin. **List baselines** ile sürümleri okuyun. **From baseline** ve **To baseline** için farklı sürümler seçin. Başlık ve metin varsayılan olarak seçilidir. İki sürümde de tanımlı başka alanları **Attributes to compare** alanına ekleyebilirsiniz. **Compare baselines** sonucunda özet, nesne numaraları ve alanların önceki ve sonraki değerleri gösterilir. Raporu özel iş çıktısı olarak da indirebilirsiniz.

`integrations.doors.DoorsClient`, Windows masaüstündeki DOORS istemcisine OLE üzerinden sabit DXL işlemleri gönderir. Web istekleri `doors.run_dxl` işini kuyruğa alır. Girdi ve sonuçlar iş sahibine ait özel dosyalarda kalır. Sonuç indirmeden önce SHA-256 doğrulanır. Tarayıcıdan DXL metni, çalıştırılacak yöntem veya bağlantı bilgisi kabul edilmez.

## Web üzerinden okuma

Aşağıdaki yollar `/api/integrations/doors/` altındadır. Her istek oturum, CSRF koruması ve `Idempotency-Key` başlığıyla `POST` kullanır. Aynı isteği yinelemek için aynı anahtar, başka bir sayfa veya farklı sürümler için yeni anahtar gönderilir. İş başarıyla tamamlanınca özel JSON sonucu işin `download_url` alanından alınır.

| Yol | Girdi | Sonuç |
| --- | --- | --- |
| `baseline-list-jobs/` | `module_path` | `doors_baselines` içinde `count` ve `results` |
| `baseline-compare-jobs/` | `module_path`, `from_baseline`, `to_baseline`, isteğe bağlı `attributes` | `doors_baseline_comparison` içinde özet ve farklar |
| `object-list-jobs/` | `module_path`, isteğe bağlı `attributes`, `loop`, `limit`, `offset` | Nesneler ve sonraki sayfanın konumu |
| `object-search-jobs/` | Liste alanlarına ek olarak `query` ve isteğe bağlı `case_sensitive` | Eşleşen nesneler ve sonraki sayfanın konumu |

### İki baseline arasındaki fark

1. Aynı modülün sürümlerini listeleyin. Yanıt, sürümün tam `version` değerini, ana ve alt numaraları, varsa son eki, oluşturan kullanıcıyı, oluşturulma anını ve açıklamayı içerir. `created_at` ISO UTC biçimindedir. DOORS `intOf(Date)` değerini üretemiyorsa alan `null` olur.
2. İki farklı `version` değerini listeden geldiği gibi gönderin. Örneğin `1.0` ile `2.1(RC)` karşılaştırılabilir. Sürüm yerine güncel modüle dönüş yapılmaz. IBM, [baseline sürümlerini salt okunur olarak tanımlar](https://www.ibm.com/docs/en/engineering-lifecycle-management-suite/doors/9.7.2?topic=requirements-baselines). Bağlayıcı [sürüm bilgilerini döngü içinde alır](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=331) ve [varsa açık sürümü kullanır, yoksa görüntülemeden yükler](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=335).
3. Varsayılan alanlar `Object Heading` ve `Object Text` değerleridir. Her iki sürümde okunabilir 1–50 farklı alan seçilebilir. Karşılaştırma alanların düz metin değerlerine dayanır. Yalnız biçimlendirme, OLE öğesi veya bağlantı değişikliklerini kapsamaz. Hiyerarşik numarayı da karşılaştırmak için `Object Number` seçin.
4. DXL iki sürümü aynı çağrıda [`entire` döngüsüyle](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=397) tarar. Bu döngü filtrelerden bağımsızdır ve silinmiş nesneleri de içerir. Karşılaştırma silinmiş nesneleri dışarıda bırakarak her sürümün etkin nesnelerini mutlak numarayla eşleştirir. Görünüm sırasındaki ve kimlik önekindeki değişiklikler eşleştirmeyi etkilemez.

`summary` bölümündeki `before` ve `after` etkin nesne sayılarını gösterir. `added` yalnızca hedefteki, `deleted` yalnızca kaynaktaki nesneleri içerir. `changed` dizisinde her nesnenin `absolute_number` ve `fields` değerleri yer alır. Her değişen alan için `before` ve `after` değerleri döner. `unchanged` yalnızca özette sayılır.

Tek bir modül için en fazla 1.000 baseline listelenir. Karşılaştırma sürüm başına 10.000 etkin nesneyle sınırlıdır. Aktarımın yapılandırılmış bayt sınırı ve işçinin 10 MiB JSON sınırı ayrıca uygulanır. Sınır aşımı, eksik alan, okuma hatası, yinelenen mutlak numara, beklenmeyen sürüm, satır sayısı uyuşmazlığı veya eksik tamamlanma işareti işi başarısız kılar. Yalnız iki sürüm de doğrulanınca `complete: true` döner.

### Sayfalama ve metin arama

`limit` 1–1.000 arasındadır ve varsayılanı 250'dir. `offset` sıfırdan başlayan sıra konumudur. Mutlak numaralar ardışık olmak zorunda değildir. Varsayılan `entire` döngüsü nesne listesinde önceki davranış gereği silinmiş nesneleri de kapsar. `module`, `all` ve `document` döngülerinin kapsamı [DOORS görünümü ve tablo yapısına bağlıdır](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=398).

`search_objects` seçilen alanların en az birinde düz metin eşleşmesi arar. Varsayılan arama büyük ve küçük harfleri eşdeğer kabul eder. Silinmiş nesneler atlanır ve yalnız eşleşmeler sayılır.

DXL bir sonraki uygun kayda bakar. Sayfanın dolması tek başına devam olduğunu göstermez. `count` o sayfadaki `results` uzunluğudur. `has_more` ve `truncated` doğruysa aynı sorguyu `offset=next_offset` ile tekrarlayın. Son sayfada `next_offset` değeri `null` olur. Canlı modülün sırası veya içeriği sayfalar arasında değişirse konumlar kayabilir. Bu durumda taramayı baştan başlatın. Baseline karşılaştırması canlı modül sayfalarını birleştirmez.

Python tarafında `list_objects` liste olarak kullanılabilir ve `has_more` ile `next_offset` özelliklerini sunar. `list_objects_paginated` aynı sayfayı JSON uyumlu sözlük olarak döndürür.

## Yalnızca dahili kullanım

İşçi aşağıdaki okumaları sabit işlem adlarıyla kabul eder. Bu işlemler için ayrı HTTP yolu yoktur. Her birinde en fazla 1.000 kayıt okunur. Daha fazlasında kısmi liste yayımlanmaz.

- `list_projects()` ve `list_modules(project_path)` DOORS oturumunun görebildiği [projeleri](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=307) ve [alt klasör ve projelerdeki modülleri](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=302) mutlak veritabanı yoluyla döndürür. AW Center proje kataloğunu değiştirmez.
- `get_incoming_links(module_path, absolute_number)` ve `get_outgoing_links(module_path, absolute_number)` güncel sürümlerin bağlantı modülünü ve iki uçtaki nesnelerin yollarıyla mutlak numaralarını verir. [Gelen bağlantıların kaynakları](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=422) önceden yüklenir. Bağlayıcı en fazla 64 ek modül açar ve yalnızca kendi açtığı modülleri kapatır.
- `get_object_history(module_path, absolute_number)` [güncel modülün nesne geçmişini](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=358) okur. Önceki baseline sürümlerine arşivlenen geçmişi kapsamaz.

`delete_link` ve `move_object` yalnızca dahili Python istemcisinde bulunur. HTTP veya okuma işçisinden çağrılamaz. İkisi de `confirm=True`, tam veritabanı yolları ve kaynağın yeni bir özel düzenleme oturumunda açılmasını gerektirir.

- `delete_link` kaynak ve hedef modül yolları, iki mutlak numara ve bağlantı modülü yoluyla tam bir güncel bağlantı seçer. Silme yetkisi yoksa ya da eşleşme sayısı birden farklıysa kaydetmez. [Silme işlemi ertelendiği için](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=432) döngü sonrasında, kaydetmeden önce `flushDeletions` çağrılır.
- `move_object` nesneyi alt ağacıyla birlikte aynı modülde [`after`, `below` veya `below_last` konumuna taşır](https://www.ibm.com/docs/en/SSYQBZ_9.7.2/com.ibm.doors.requirements.doc/topics/dxl_reference_manual.pdf#page=406). Tablo öğeleri, kendisine veya alt nesnesine taşıma ve desteklenmeyen konumlar reddedilir.

Yazma işleminin sonucu belirsizse yeniden denemeden önce DOORS üzerindeki durumu denetleyin. Otomatik testler DXL üretimini, hata durumlarını ve taklit edilmiş OLE sonuçlarının işçi üzerinden teslimini doğrular. DXL'in masaüstünde çalışması ve yetki davranışı için gerçek DOORS Classic ortamında ayrı doğrulama gerekir.
