# Naive UI bileşen seçimi — AW Center ajan rehberi

Bu rehberi arayüzü tasarlamadan veya değiştirmeden önce kullan. Hızlı seçim tablosundan başla, ihtiyacınla ilgili katalog satırını aç ve seçtiğin API’yi kilitli sürümde doğrula. Katalog `frontend/package-lock.json` içindeki Naive UI `2.43.2` sürümünün dışa açtığı 100 modülü kapsar. [Naive UI dokümantasyonu](https://www.naiveui.com/) · [Yayımlanan sürümler](https://www.npmjs.com/package/naive-ui?activeTab=versions)

## Bir arayüz işi geldiğinde

1. Kullanıcının yapacağı işi, verinin şeklini ve gerçek etkileşim gereksinimlerini belirle. Örneğin seçim tekli mi çoklu mu, seçenekler düz mü hiyerarşik mi, veri yerel mi sunucu taraflı mı, işlem onay veya uzun süreli geri bildirim gerektiriyor mu?
2. Hedef feature’da, `frontend/src/shared/` ve `frontend/src/app/` altında aynı davranışı ara. Yeniden kullanılabilir mevcut bir çözüm varsa proje sözleşmesini ve kullanım örneklerini incele. Certification işi ise web arayüzünü ve `frontend/src/viewer/` altındaki Windows Viewer’ı birlikte değerlendir.
3. Mevcut çözüm yoksa aşağıdaki tablodan adayları bul. İlgili katalog satırı için kurulu pakette `frontend/node_modules/naive-ui/es/<modül>/index.d.ts` dosyasını aç. Prop, slot, update olayı, varsayılan değer ve sağlayıcı gereksinimini oradan takip et. Davranış tipten anlaşılmıyorsa aynı modülün `src/` altındaki `.mjs` dosyasını ve resmî demoyu kontrol et. Kilit sürümü değiştiğinde ilgili satırları yeni paketle karşılaştır. [Naive UI kaynak kodu](https://github.com/tusen-ai/naive-ui/tree/main/src)
4. Gereksinimi karşılayan hazır bileşeni seç. Küçük uyarlamalar için bileşenin prop, slot ve render işlevlerini kullan. Özel bir parça gerekiyorsa hangi hazır adaya baktığını ve hangi somut gereksinimin açıkta kaldığını değişiklik özetine yaz.

## Hızlı seçim

| İhtiyaç | İlk bakılacak seçenek | Seçimi belirleyen fark |
| --- | --- | --- |
| Satır ve sütun gösterme | [`NTable` / `NDataTable`](#veri-ve-kayıtlar) | Sabit veya elle işlenen tablo için `NTable`. Sıralama, filtre, satır seçimi veya sayfalama için `NDataTable`. API veri sayfalıyorsa `remote` ve kontrollü tablo durumu kullan. |
| Düz seçenek listesi veya önerili metin girişi | [`NSelect` / `NAutoComplete`](#form-girdi-ve-seçim) | Değer seçeneklerden biri olmalıysa `NSelect`. Serbest metne de izin veriliyorsa `NAutoComplete`. Az ve görünür tekli/çoklu seçenekler için `NRadioGroup` / `NCheckboxGroup`. |
| Hiyerarşiden seçim | [`NTreeSelect` / `NCascader` / `NTree`](#form-girdi-ve-seçim) | Açılır alanda ağacı gösteren giriş için `NTreeSelect`. Kullanıcı adım adım bir üst-alt yol seçiyorsa `NCascader`. Ağaç sürekli görünürse `NTree`. |
| Dinamik satırlar, etiketler veya iki liste arasında seçim | [`NDynamicInput` / `NDynamicTags` / `NTransfer`](#form-girdi-ve-seçim) | Nesne veya alan grubu dizisi için `NDynamicInput`. Kısa etiket dizisi için `NDynamicTags`. Var olan seçenekleri seçilenler listesine taşımak için `NTransfer`. |
| Tarih, zaman veya takvim görünümü | [`NDatePicker` / `NTimePicker` / `NCalendar`](#form-girdi-ve-seçim) | Tarih ve tarih aralığı girişi, saat girişi ve sayfada görünen aylık takvim ayrı ihtiyaçlardır. |
| Tek eylemi onaylama, odaklı iş veya bağlam içinde detay | [`NPopconfirm` / `NDialog` / `NModal` / `NDrawer`](#geri-bildirim-ve-açılan-yüzeyler) | Kısa yerinde onay için `NPopconfirm`, bağımsız onay için `useDialog`, form veya odaklı çalışma için `NModal`, liste bağlamından açılan detay için `NDrawer`. |
| Komut menüsü, değer seçimi, kısa ipucu veya açılır içerik | [`NDropdown` / `NPopselect` / `NTooltip` / `NPopover`](#geri-bildirim-ve-açılan-yüzeyler) | Komut için `NDropdown`, tetikleyiciyle değer seçmek için `NPopselect`, kısa metin için `NTooltip`, etkileşimli açılır içerik için `NPopover`. |
| Bekleme, arka plan ilerlemesi veya boş sonuç | [`NSpin` / `NSkeleton` / `NProgress` / `NEmpty`](#geri-bildirim-ve-açılan-yüzeyler) | Mevcut bölge bekliyorsa `NSpin`, ilk içerik bekleniyorsa `NSkeleton`, ilerleme ölçülebiliyorsa `NProgress`, sorgu tamamlanıp veri yoksa `NEmpty`. Sayfa düzeyinde sonuç için `NResult`. |
| Bilginin nerede ve ne kadar kalacağı | [`useMessage` / `useNotification` / `NAlert`](#geri-bildirim-ve-açılan-yüzeyler) | Kısa geri bildirim için mesaj, başlık ve ayrıntı gerektiren uygulama bildirimi için notification, ilgili içerikle birlikte görünmesi gereken açıklama için alert. |
| Dosya seçme ve yükleme | [`NUpload` / `NUploadDragger`](#form-girdi-ve-seçim) | Sürükle-bırak ve dosya listesini bileşene bırak. İstek uygulamanın akışına aitse `default-upload` ve `custom-request` seçeneklerini incele. |
| Yerleşim veya içerik navigasyonu | [Yerleşim](#yerleşim) · [Navigasyon ve komutlar](#navigasyon-ve-komutlar) | Satır ve boşluklar için `NFlex` veya `NSpace`, sütunlar için `NGrid`, sayfa iskeleti için `NLayout`. Aynı sayfada paneller için `NTabs`, rota veya ana bölümler için `NMenu`. |

## Katalog

İlk sütundaki modül adı kurulu paketteki `es/<modül>/index.d.ts` yolunu verir. Bu dosya tabloda adı geçen bileşen ve yardımcıların kaynak konumunu gösterir. Katalog satırları seçim içindir. Uygulama ayrıntısına geçmeden önce kullandığın prop ve olayları kaynakta teyit et.

### Yerleşim

| Modül | Kullanım ve özellikler | Sınır |
| --- | --- | --- |
| `affix` | `NAffix` filtre çubuğu gibi bir öğeyi belirli kaydırma eşiğinde sabit tutar. `listen-to`, üst veya alt eşiği ve boşluğu ayarla. | Kaydırma kapsayıcısını açıkça belirle. Basit sabitlemede mevcut `position: sticky` düzeni yeterli olabilir. |
| `back-top` | `NBackTop` uzun içerikte üst konuma dönmeyi sağlar. Hedef ve görünme eşiğini ayarlayabilirsin. | Yanlış kapsayıcıda çalışmaz. Tetikleyiciyi mobilde içerik ve diğer sabit eylemlerle birlikte kontrol et. |
| `card` | `NCard`, başlık, içerik, ekstra eylem, kapak ve alt alanları olan gruplanmış yüzeydir. | Klavye ile açılacak bir öğede kart içine gerçek bağlantı veya düğme koy. |
| `collapse-transition` | `NCollapseTransition`, açık/kapalı durumu değişen bir alanın görünme geçişini sağlar. | Açma düğmesi ve erişilebilir açık/kapalı durumu çağırana aittir. Hazır başlıklı paneller için `NCollapse` kullan. |
| `divider` | `NDivider` yatay/dikey ayırıcı ve isteğe bağlı bölüm başlığı sağlar. | İçerik hiyerarşisi için semantik başlıkları koru. |
| `element` | `NElement` (`NEl`) özel içeriğe Naive UI tema değişkenlerini taşıyan genel kapsayıcıdır. | Özel yerleşim gerekiyorsa kullan. Etkileşim ve etiket semantiği seçilen HTML öğesine aittir. |
| `flex` | `NFlex`, hizalama, yön, boşluk ve satır sarma için flex kapsayıcıdır. | Tanımlı kolon ve span gereken düzeni `NGrid` ile kur. |
| `float-button` | `NFloatButton` yüzer bir eylem veya açılır kısa eylem içeriği sunar. Konum ve tetikleme seçilebilir. | Mobilde ana eylemi ve içeriği örtmediğini doğrula. İkonlu eyleme erişilebilir ad ver. |
| `float-button-group` | `NFloatButtonGroup` ilişkili yüzer eylemleri ortak konum ve biçimle toplar. | Sık kullanılan ekran eylemleri sayfa içi araç çubuğunda daha görünür olabilir. |
| `grid` | `NGrid`, `NGi` (`NGridItem`) kolon, boşluk, span ve responsive kırılım sağlar. | Kırılımın kapsayıcıya mı ekrana mı göre olduğunu kontrol et. Dar alanda okuma sırasını koru. |
| `layout` | `NLayout`, `NLayoutHeader`, `NLayoutSider`, `NLayoutContent` ve `NLayoutFooter` uygulama iskeletini kurar. | Mevcut uygulama kabuğunu yeniden kullan. Küçük bir bölüm için flex veya grid yeterli olabilir. |
| `legacy-grid` | `NRow` ve `NCol` eski kolon düzenini sürdürür. | Yeni kolon düzeninde `NGrid` ve `NGi` kullan. |
| `scrollbar` | `NScrollbar` temalı kaydırma alanı, yatay kaydırma ve programatik kaydırma sunar. | Boyut sınırını ve gerçek kaydırma sahibini tanımla. İç içe scroll alanlarını mobilde kontrol et. |
| `space` | `NSpace` az sayıda öğeyi dikey/yatay boşluk, hizalama ve sarma ile dizer. | Öğeleri ayrı kapsayıcılara alan davranışını hesaba kat. Doğrudan flex çocukları gerekiyorsa `NFlex` kullan. |
| `split` | `NSplit` iki yeniden boyutlanabilir bölme, yön, min/max ve kontrollü boyut sağlar. | Dar ekrana yığılmış veya eşdeğer bir düzen düşün. Sürükleme dışındaki erişimi ve panel içeriklerinin taşmasını kontrol et. |

### Navigasyon ve komutlar

| Modül | Kullanım ve özellikler | Sınır |
| --- | --- | --- |
| `anchor` | `NAnchor` ve `NAnchorLink` aynı sayfadaki başlıklara gider ve etkin bölümü gösterebilir. | Hedef `id` ve kaydırma kapsayıcısı gerekir. Rota geçişi için Vue Router bağlantısı kullan. |
| `breadcrumb` | `NBreadcrumb` ve `NBreadcrumbItem` mevcut konumu ve üst sayfa yolunu gösterir. | Rotayı ve gerçek bağlantı hedeflerini uygulama sağlar. |
| `button` | `NButton` eylem, tip, boyut, ikon, loading ve disabled durumları sunar. | Navigasyonda doğru bağlantı semantiğini ve ikonlu eylemde erişilebilir adı koru. Loading tek başına sunucuda yinelenen işlemi engellemez. |
| `button-group` | `NButtonGroup` ilişkili düğmeleri görsel olarak birleştirir. | Kalıcı tekli seçim ve klavye semantiği için `NRadioGroup` ve `NRadioButton` kullan. |
| `carousel` | `NCarousel` ve `NCarouselItem` ileri/geri gezinme, gösterge, döngü ve otomatik ilerleme seçenekleri sunar. | İş akışının önemli bilgisini dönüşümlü panellere saklama. Hareket ve klavye erişimini kontrol et. |
| `collapse` | `NCollapse` ve `NCollapseItem` başlıklı açılır bilgi bölümleri ve accordion düzeni sunar. | Birbirinin yerini alan görünümler için sekmeye, yalnızca geçiş için `NCollapseTransition`’a bak. |
| `dropdown` | `NDropdown` kısa komut listesi, gruplar, alt seçenekler ve seçim olayı sunar. | Tıklama sonrasında eylemi uygulama yürütür. Bir form değerini seçmek için `NSelect` veya `NPopselect` kullan. |
| `menu` | `NMenu` yatay/dikey ana navigasyon, alt gruplar, seçili ve açılmış anahtarlar sağlar. | Rota ve yetki filtrelerini uygulama çözer. Menü görünürlüğü erişim kontrolü yerine geçmez. |
| `page-header` | `NPageHeader`, başlık, geri eylemi, açıklama ve ek eylemler için bir başlık düzenidir. | Uygulamadaki mevcut sayfa başlığı ve semantik başlık düzeyiyle tutarlı kullan. |
| `pagination` | `NPagination` bağımsız sayfa, sayfa boyutu ve toplam adet kontrolüdür. | Toplam kayıt bilgisi ve veri isteği çağırana aittir. `NDataTable` kendi sayfalamasını gösteriyorsa ikinci bir kontrol ekleme. |
| `steps` | `NSteps` ve `NStep` aşama dizisini, etkin adımı ve durumu gösterir. | İleri/geri kuralları, doğrulama ve kaydetme uygulama mantığıdır. |
| `tabs` | `NTabs`, `NTabPane` ve `NTab` aynı bağlamdaki görünümleri veya panelleri seçtirir. | Rota ve taslak durumunun korunması uygulamaya aittir. Kullanıcı içerik değiştirmiyorsa seçim kontrolünü değerlendir. |

### Form, girdi ve seçim

| Modül | Kullanım ve özellikler | Sınır |
| --- | --- | --- |
| `auto-complete` | `NAutoComplete` yazılan serbest metne öneri sunar. Seçenekler kullanıcı girdisine göre değiştirilebilir. | Yalnızca geçerli seçenek kimliği kabul ediliyorsa `NSelect` kullan. Arama isteği ve eski yanıtların yönetimi çağırana aittir. |
| `calendar` | `NCalendar` seçilebilir tarih, devre dışı günler ve özel gün içeriği olan aylık görünüm sunar. | Etkinlik sorgusu ve iş kuralları çağırana aittir. Formdaki tek tarih girişi için `NDatePicker` daha kompakt bir seçimdir. |
| `cascader` | `NCascader` hiyerarşik seçenekleri seviyeler halinde açar. Çoklu seçim, arama ve desteklenen kademeli seçim seçenekleri vardır. | Üst ve alt düğüm davranışını `cascade` ve `check-strategy` ile doğrula. Açılır alanda ağacı bir bütün olarak göstermek için `NTreeSelect` kullan. |
| `checkbox` | `NCheckbox` ikili veya kısmi seçili durum sağlar. `NCheckboxGroup` bir kümenin çoklu seçimini yönetir. | Tek seçenekli grupta radyo, anında aç/kapatılan ayarda switch daha açık bir etkileşim sunar. |
| `color-picker` | `NColorPicker` renk formatları, alfa seçimi ve örnek renklerle kullanıcı değeri seçtirir. | Kullanıcı rengini uygulamanın tema kaynağı yapma. Durumu yalnız renkle anlatma ve gerekirse kontrastı ayrıca doğrula. |
| `date-picker` | `NDatePicker` tarih, tarih-saat ve aralık tiplerini, `format`, `formatted-value` ve `value-format` ayrımını sağlar. | Görüntüleme biçimiyle ISO veri sözleşmesini ayır. Takvim gününü saat dilimi dönüşümüyle kaydırma. |
| `dynamic-input` | `NDynamicInput` eklenip çıkarılabilen form satırları sağlar. `min`, `max`, `on-create` ve slotlarla satır içeriğini kur. | Nesne şeması, alan doğrulaması ve kalıcı kimlik uygulamaya aittir. Sade etiketler için `NDynamicTags` kullan. |
| `dynamic-tags` | `NDynamicTags` kısa değerlerden oluşan düzenlenebilir etiket dizisi sağlar. `max` ve `on-create` ile eklemeyi sınırla. | Tekillik, izin ve iş kurallarını çağıran model doğrular. Sabit seçenekler için çoklu `NSelect`’e bak. |
| `form` | `NForm`, `NFormItem` ve grid/form yerleşimi alt bileşenleri model, alan yolu, kurallar ve doğrulama sonuçlarını yönetir. | İstemci doğrulaması UX katmanıdır. Sunucu doğrulamasını ve hata sözleşmesini koru. |
| `input` | `NInput`, `NInputGroup` ve `NInputGroupLabel` metin, parola, textarea, ek alanlar ve temizleme sağlar. | Sayısal değer için `NInputNumber` kullan. Placeholder’ı görünür alan etiketinin yerine koyma. |
| `input-number` | `NInputNumber` sayı değeri, min/max, adım ve hassasiyet desteği sunar. | Baştaki sıfırı anlamlı kimlikleri metin olarak tut. İş kuralı ve sunucu doğrulamasını koru. |
| `input-otp` | `NInputOtp` sabit uzunluklu doğrulama kodu için ayrı kutular ve birleşik değer sunar. | Kod doğrulaması, geçerlilik ve yeniden gönderim akışı feature’a aittir. Yapıştırma ve klavye deneyimini kontrol et. |
| `legacy-transfer` | `NLegacyTransfer` eski çift listeli seçim arayüzüyle uyumluluk sağlar. | Yeni akışta `NTransfer` kullan. |
| `mention` | `NMention` metin içindeki tetikleyicilerle öneri listesi açar. | Kullanıcı arama, metindeki kimlik çözümleme ve izin kontrollerini uygulama yapar. |
| `popselect` | `NPopselect` bir tetikleyicinin açtığı kısa tekli/çoklu değer seçimidir. | Seçim formun ana alanıysa görünür değeri olan `NSelect` kullan. Komut menüsü için `NDropdown` kullan. |
| `radio` | `NRadio`, `NRadioButton` ve `NRadioGroup` görünür seçenek kümesinden tek bir değer seçtirir. | Seçenek çoksa veya arama gerekiyorsa `NSelect` kullan. |
| `rate` | `NRate` yıldız derecesi, adet, yarım değer ve salt okunur gösterim sağlar. | Genel durum veya sayı girişinde değeri daha doğrudan anlatan bileşeni seç. |
| `select` | `NSelect` tekli/çoklu seçim, filtreleme, özel etiket ve uzak arama olayları sağlar. | `remote` aramayı sunucuya kendisi göndermez. Seçili etiketin tekrar yükleme sırasında korunmasını ve boş sonucu ele al. |
| `slider` | `NSlider` aralık, adım, işaret ve tek/çift tutamaçla değer seçtirir. | Kesin sayısal değer gerekirse `NInputNumber` veya eşdeğer giriş de sun. |
| `switch` | `NSwitch` aç/kapat ayarı, kontrollü boolean veya eşlenmiş değer ve loading durumunu gösterir. | Bekleyen veya başarısız mutasyonun UI durumunu feature yönetir. Formda onay kutusu gerekiyorsa `NCheckbox` kullan. |
| `time-picker` | `NTimePicker` saat seçimi, biçim ve `formatted-value` desteği sağlar. | Bir tarih-saat değeri gerekiyorsa `NDatePicker` datetime tipine bak. Gösterimi 24 saat biçiminde tut. |
| `transfer` | `NTransfer` seçenekleri kaynak/hedef listelerine ayırır. Filtreleme, seçilen anahtarlar ve liste render noktaları sunar. | Seçenek verisi, izin ve kalıcı değişiklik çağırana aittir. Küçük listelerde çoklu `NSelect` daha az yer kaplar. |
| `tree-select` | `NTreeSelect` ağaç biçiminde açılır seçenek listesi, filtre, çoklu seçim ve on-demand düğüm yükleme olayı sağlar. | Düğüm kimliklerini ve dalların seçilebilirlik kuralını belirle. Hiyerarşi sürekli açık olmalıysa `NTree` kullan. |
| `upload` | `NUpload`, `NUploadDragger`, `NUploadTrigger` ve `NUploadFileList` dosya seçimi, sürükle-bırak, liste ve durum sağlar. İsteğe bağlı otomatik yükleme ve `custom-request` vardır. | `accept` dosya seçim filtresidir. Sunucu boyut, ad, uzantı ve içerik doğrulamasını koru. Yetkili istek ve CSRF için feature akışını kullan. |

### Veri ve kayıtlar

| Modül | Kullanım ve özellikler | Sınır |
| --- | --- | --- |
| `data-table` | `NDataTable` tipli kolonlar, `row-key`, sıralama, filtre, seçim, genişleyen satır, yerel/uzak sayfalama ve sanal kaydırma sunar. | `remote` modunda veriyi, toplamı ve istek sırasını feature yönetir. Sanal kaydırma görünür DOM’u azaltır. API yanıt boyutunu değiştirmez. |
| `descriptions` | `NDescriptions` ve `NDescriptionsItem` etiket/değer biçimindeki kayıt detaylarını kolonlu düzenle gösterir. | Form olarak kullanılacak alanlar için form bileşenleri gerekir. Dar ekranda kolon sayısını azaltmayı değerlendir. |
| `heatmap` | `NHeatmap` günlere dağılmış yoğunluğu takvim benzeri hücrelerle, renk ölçeği ve ipucuyla gösterir. | Ölçek, veri gruplama ve zaman aralığını feature belirler. Değeri yalnız renkle aktarma. |
| `infinite-scroll` | `NInfiniteScroll` kaydırma sona yaklaşınca `on-load` tetikler. | Çakışan istek, yeniden deneme, listenin sonu ve klavye/odak davranışını feature yönetir. |
| `list` | `NList` ve `NListItem` eş düzeyli öğeleri bölücüler ve satır eylemleriyle düzenler. | Kolon karşılaştırması veya yerleşik sıralama gerekiyorsa tablo kullan. |
| `log` | `NLog` düz metin veya satırlar, vurgulama ve daha fazla satır isteme olayıyla tanılama çıktısı gösterir. | Log kaynağı ve hassas verinin filtrelenmesi uygulamaya aittir. Normal kullanıcı hata mesajında ham tanılama çıktısı gösterme. |
| `statistic` | `NStatistic` tek metriği etiket, değer, önek ve sonekle gösterir. | Metrik hesaplaması, birim ve anlamı feature’a aittir. Zaman serisi için uygun grafik gerekir. |
| `table` | `NTable` ve `NThead`, `NTbody`, `NTr`, `NTh`, `NTd` ile statik veya elle düzenlenen semantik tablo kurulur. | Yerleşik filtreleme, sıralama veya sayfalama gerekiyorsa `NDataTable`’a geç. |
| `tag` | `NTag` durum veya seçili filtreyi renk, metin ve isteğe bağlı kapatma eylemiyle sunar. | Durumu renk dışında metinle de anlat. Kapatılabilir etiketin veri veya filtre etkisini feature yönetir. |
| `thing` | `NThing` başlık, açıklama, avatar, içerik ve eylem içeren bir kayıt özetini düzenler. | Satırı etkileşimli yapan bağlantı veya düğmenin semantiğini çağıran sağlar. |
| `time` | `NTime` mutlak veya göreli zaman gösterir. Biçim ve saat dilimi verilebilir. | AW Center’da ortak tarih biçimleyicilerini tercih et. Salt takvim günü ile UTC anını aynı şekilde dönüştürme. |
| `timeline` | `NTimeline` ve `NTimelineItem` sıralı olayları dikey veya yatay olarak sunar. | Zaman sırası ve tarih biçimi feature’a aittir. Kullanıcının ilerleteceği aşamalar için `NSteps`’e bak. |
| `tree` | `NTree` sürekli görünür hiyerarşi, genişletme, seçim, işaretleme, filtreleme ve isteğe bağlı düğüm yükleme sunar. | Kararlı düğüm anahtarları gerekir. Sürükle-bırak sırası ve kaydetme izinleri uygulamaya aittir. |
| `virtual-list` | `NVirtualList` görünür öğeleri render eder. Öğe boyutu ve anahtar alanı ayarlanabilir. | Kaydırma alanı ve öğe kimliği doğru olmalı. Ağ sayfalamasını ayrıca uygula ve odaklanan satırın sanallaştırma davranışını test et. |

### Geri bildirim ve açılan yüzeyler

| Modül | Kullanım ve özellikler | Sınır |
| --- | --- | --- |
| `alert` | `NAlert` ilgili içerikte tonu, başlığı, mesajı ve isteğe bağlı kapatma eylemini gösterir. | Kısa ve geçici uygulama geri bildirimi için `useMessage` değerlendir. |
| `badge` | `NBadge` simge veya hedef üzerinde nokta ya da kısıtlanmış sayaç gösterir. | Sayı veya durum önemliyse okunabilir ve erişilebilir bir karşılık ekle. |
| `countdown` | `NCountdown` süre, aktif durum, özel render ve bitiş olayı olan geri sayımdır. | Yetki, token geçerliliği ya da sunucuda kabul edilen zaman aşımı bileşenin sayacına bağlanmaz. |
| `dialog` | `NDialog`, `NDialogProvider` ve `useDialog` standart onay veya uyarı düzeni ve eylem geri çağrıları sağlar. | Uzun düzenleme işini `NModal` veya `NDrawer`’a taşı. İşlemin sonucunu ve hatasını feature yönetir. |
| `drawer` | `NDrawer` ve `NDrawerContent` kenardan açılan detay veya form, yön, kapatma ve odak ayarları sunar. | Mobil genişliği, kaydırmayı ve alan kapandığında odağın tetikleyiciye dönmesini kontrol et. |
| `empty` | `NEmpty` veri yok, eşleşme yok veya ilk kullanım durumunda açıklama ve eylem slotu sağlar. | Yükleme, başarısız istek ve boş sonuç için ayrı durumlar göster. |
| `loading-bar` | `NLoadingBarProvider` ve `useLoadingBar` üst kenarda belirsiz süreli süreç geri bildirimi verir. | Yüzdesi bilinen veya tek bölgedeki iş için `NProgress` ya da `NSpin` kullan. |
| `message` | `NMessageProvider` ve `useMessage` kısa başarı, hata ve bilgi mesajlarını gösterir. | Kullanıcının okuması veya işlem yapması gereken tek bilgi kaynağı olarak geçici mesaja güvenme. |
| `modal` | `NModal`, `NModalProvider` ve `useModal` kontrollü açılma, card/dialog presetleri ve odak davranışı sunar. | Etkileşimi kesen yüzeye yalnızca odaklı işleri koy. Escape, dışarı tıklama ve taslak kaybı davranışını kontrol et. |
| `notification` | `NNotificationProvider` ve `useNotification` başlık, açıklama ve isteğe bağlı eylem içeren uygulama bildirimlerini gösterir. | Kalıcı okunma durumu, sunucu aboneliği veya bildirim geçmişi uygulamanın sorumluluğudur. |
| `popconfirm` | `NPopconfirm` tek bir eylem için tetikleyiciye bağlı kısa olumlu/olumsuz onay sunar. | Sonuçların açıklanması veya form girişi önemliyse daha geniş bir dialog veya modal kullan. |
| `popover` | `NPopover` yerleşim, tetikleme ve kontrollü görünürlükle zengin açılır içerik sunar. | Komut, değer seçimi ve kısa ipucu için önce bu işlere özel bileşenlere bak. Etkileşimli içeriği yalnız hover ile açma. |
| `progress` | `NProgress` çizgi, daire veya gösterge biçiminde ölçülebilir ilerleme gösterir. | Yüzdeyi uygulama sağlar. Sonuç ve hata durumu yalnızca renkle verilmemeli. |
| `result` | `NResult` sayfa veya bölüm düzeyinde başarı, erişim, bulunamadı ya da hata sonucu ve devam eylemi sunar. | Kullanıcının neden bu durumda olduğunu ve yapabileceği eylemi feature metniyle belirt. |
| `skeleton` | `NSkeleton` henüz yüklenmeyen içeriğin şeklini ve yerini gösterir. | Gerçek içerik boyutuna yakın tasarla. Yükleme sonlandığında kalıcı boş ve hata durumlarına geç. |
| `spin` | `NSpin` mevcut içeriğin üzerinde veya tek başına belirsiz süreli spinner gösterir. | İşlemin yüzdesi veya sonucu ayrı gösterilir. Bir form gönderiliyorsa yinelenen tetikleme davranışını da kontrol et. |
| `tooltip` | `NTooltip` metin ya da kısa açıklamayı tetikleyiciye bağlı olarak gösterir. | Tetikleyicinin erişilebilir adı ve gerekli açıklamanın görünür karşılığı olmalı. İçinde form veya komut olan yüzey için `NPopover` kullan. |

### İçerik ve görsel sunum

| Modül | Kullanım ve özellikler | Sınır |
| --- | --- | --- |
| `avatar` | `NAvatar` resim, metin veya ikonla kişi/kurum temsili ve fallback sağlar. | Kullanıcı kimliğini yalnız görselle aktarma. |
| `avatar-group` | `NAvatarGroup` birden fazla avatarı üst üste dizer ve slotla taşan grubun temsilini kurdurur. | Tam kişi listesi gerekiyorsa ulaşılabilir bir metin veya ayrıntı görünümü sun. |
| `code` | `NCode` kodu biçimlendirir ve yapılandırılmış `hljs` ile sözdizimi renklendirebilir. | Kod çalıştırma veya HTML içeriğini güvenli biçimde işleme görevi yoktur. |
| `ellipsis` | `NEllipsis` ve `NPerformantEllipsis`, tek/çok satır kısaltma ve tooltip/açılma seçenekleri sunar. | Kritik metnin tamamına klavye ve mobil erişimin mümkün olduğunu doğrula. |
| `equation` | `NEquation`, verilen KaTeX işleyicisi ve seçenekleriyle formül gösterir. | KaTeX yapılandırması gerekir. Mevcut entegrasyonu ve güvenilmeyen girdi politikasını incele. |
| `gradient-text` | `NGradientText` metne gradyan uygular, tip ve özel gradyan ayarları sunar. | Kontrastı koru. AW Center iş ekranlarında süs amaçlı yeni vurgu ekleme. |
| `highlight` | `NHighlight` düz metinde eşleşen desenleri vurgular. | Arama, sıralama veya HTML yorumlama feature’a aittir. |
| `icon` | `NIcon` SVG ikon bileşenine boyut ve renk uygular. | Tek başına komut etiketi sayılmaz. İkonlu düğmenin erişilebilir adı düğmede olmalı. |
| `icon-wrapper` | `NIconWrapper` ikon için boyut, arka plan ve köşe biçimi olan görsel kapsayıcıdır. | Etkileşim gerekiyorsa bir düğme ya da bağlantı semantiği kullan. |
| `image` | `NImage`, `NImageGroup` ve `NImagePreview` resim, yükleme durumu ve yakınlaştırılabilir önizleme sunar. | Alternatif metni ve yetkili dosya erişimini koru. Görsel URL’si içine kimlik bilgisi koyma. |
| `marquee` | `NMarquee` sığmayan içerikte hareketli bir kaydırma sunar. | İş bilgisini okunabilir statik biçimde de sun. Hareket gereksinimini ve kullanıcı tercihlerini değerlendir. |
| `number-animation` | `NNumberAnimation` iki sayısal değer arasında süreli görsel geçiş sağlar. | Asıl metrik ve birim anlaşılır kalmalı. Gereksiz hareket yerine sabit gösterim yeterli olabilir. |
| `qr-code` | `NQrCode` değerden SVG veya canvas QR üretir. Boyut, hata düzeltme seviyesi ve ikon ayarlanabilir. | İçeriğin güvenliği ve geçerliliği feature’a aittir. Taranabilirliği kontrol et ve alternatif erişim sun. |
| `typography` | `NText`, `NP`, `NH1`–`NH6`, `NA`, liste ve alıntı alt bileşenleri temaya bağlı metin biçimleri sağlar. | Başlık hiyerarşisi, bağlantı hedefi ve belge semantiği içerikle belirlenir. |
| `watermark` | `NWatermark` metin veya görseli bir yüzeyde tekrarlanan işaret olarak gösterir. | Görsel işaret erişim kontrolü veya belgeyi kopyalamaya karşı koruma sağlayamaz. |

### Sağlayıcılar ve yardımcı API

| Modül | Kullanım ve özellikler | Sınır |
| --- | --- | --- |
| `config-provider` | `NConfigProvider` tema, tema ayarları, dil, tarih dili ve isteğe bağlı render yardımcılarını alt bileşenlere aktarır. | AW Center’ın kök sağlayıcısını miras al. Sayfada ayrı tema sağlayıcısı ekleyerek tercihi ezme. |
| `discrete` | `createDiscreteApi`, bileşen ağacı dışında mesaj, dialog, bildirim gibi API’ler için kendi sağlayıcı kökünü oluşturabilir. | AW Center’daki mevcut `UiFeedbackBridge` ve `shared/services/notify.ts` üzerinden paylaşılmış akışı tercih et. |
| `global-style` | `NGlobalStyle` ortak tema değerlerinden belge gövdesi stilleri üretir. Viewer girişinde kullanılır. | Feature düzeyinde yüzey rengi ayarlamak için ortak tema değişkenlerini kullan. |

## AW Center örnekleri

- **Sunucu taraflı kayıt tablosu.** `NDataTable` kolonları ve olayları sağlar. Compliance tablosu filtre, sıralama ve sayfalama olaylarını mevcut remote-table composable’ına bağlar. Benzer bir akışta yeni tablo motoru yerine aynı ayrımı kullan. [CompDoc tablosu](../frontend/src/features/compliance/pages/CompDocTable.vue) · [Remote tablo composable’ı](../frontend/src/features/compliance/composables/remoteTable.ts)
- **Salt okunur Viewer listesi.** Viewer, hazır belge dizisini filtreledikten sonra `NDataTable` ile yerel sayfalar. Aynı bileşenin `remote` olmadan kullanılması yeterlidir. Satır anahtarı ve detay açma davranışı feature’a aittir. [Viewer belge listesi](../frontend/src/viewer/ViewerDocuments.vue)
- **Dosya seçme ve yükleme.** [Ortak dosya alanı](../frontend/src/shared/components/FileDropzone.vue) ve [medya alanı](../frontend/src/shared/components/MediaUploadDropzone.vue) tıklama ve sürükleyip bırakmayı destekler. Dosya seçilince doğrulama ve yükleme veya ilk inceleme tek seferde başlar. Ayrı yükleme düğmesi ekleme. Veriyi uygulama ve yayımlama gibi sonraki işlemlerin onayını koru. [JIRA Excel alt görev ekranı](../frontend/src/features/integrations/jira/pages/ExcelSubtaskGenerator.vue) yüklemeyi `custom-request` ile başlatır.
- **Bağlamı koruyan iş detayı.** İş çekmecesi `NDrawer` içinde etiket/değer alanları için `NDescriptions` ve olay sırası için `NTimeline` kullanır. İş durumu ve geçmiş verisi feature’dan gelir. [İş detay çekmecesi](../frontend/src/features/jobs/components/JobDetailDrawer.vue)

## Seçimi koda geçirirken

- Kök tema ve dil tercihlerini miras al. Özel yerleşim yüzeyi, metin, kenarlık, vurgu ve font için `useThemeVars()` kullan. Açık ve koyu temada masaüstü ve dar ekranı, açılan yüzeyler dahil kontrol et. [Web sağlayıcısı](../frontend/src/app/App.vue) · [Viewer sağlayıcısı](../frontend/src/viewer/ViewerApp.vue)
- Yeni `<n-...>` etiketi eklediğinde web başlangıcı ile oturum sonrası yüklenen bileşen listelerinden hangisine ait olduğunu kontrol et. Yalnızca gereken export’u kaydet. Viewer’da global etiket gerekiyorsa oradaki açık kayıt listesini de kontrol et. Bileşen kayıt değişikliğinde `npm --prefix frontend run test:ui-registration` çalıştır. [Başlangıç kaydı](../frontend/src/app/plugins/naiveUi.ts) · [Oturum sonrası kayıt](../frontend/src/app/plugins/naiveUiFeatures.ts) · [Viewer girişi](../frontend/src/viewer/main.ts)
- Tetikleyiciye erişilebilir ad ver. `Tab`, uygun seçim tuşları, Escape ve kapanınca odak dönüşünü doğrula. Hata, loading, boş durum ve başarıyı farklı görünümler olarak sınamayı unutma. Renk, hover ve sürükleme üzerinden iletilen önemli anlam veya eylem için erişilebilir karşılık sağla.
- Tarihi `dd.MM.yyyy`, saati 24 saat biçiminde ve tarih-saat gösterimini `Europe/Istanbul` ile sun. Takvim gününü saat dilimine göre kaydırmadan göster. API ve date-picker değerlerinde ISO sözleşmesini koru. [Ortak tarih ve saat yardımcıları](../frontend/src/shared/utils/time.ts)
