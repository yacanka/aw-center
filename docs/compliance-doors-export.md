# Compliance Docs Excel ve DOORS aktarımı

**Import** yanındaki **Export** menüsü seçili projenin belge listesini Excel’e veya IBM Rational DOORS Classic’e aktarır. Windows Viewer yazma işlemi sunmaz.

## Belge eşleştirme

**Company** alanına belgeyi yayımlayacak şirketi yazın. Alan isteğe bağlıdır ve en fazla 128 karakter alır. Aynı proje içinde farklı şirketler aynı belge numarasını kullanabilir. Baştaki ve sondaki boşluklar ile büyük ve küçük harf farkları eşleşmeyi değiştirmez.

Standart Excel veya DOORS aktarımında her satır ya da obje tek şirket belirtir. Bu değer o satırdaki tüm belgelere uygulanır. Sütun veya değer yoksa, adı ya da numarası aynı olan yalnızca şirketi boş belgeler eşleşir. Farklı şirketlere ait belgeleri ayrı satırlara yazın.

**Panel** eşleştirmesinde belgenin tüm panelleri birlikte değerlendirilir. Aynı şirketin aynı numaralı belgesi A panelinde ve A+B panellerinde ayrı kaydedilebilir. A+B ile B+A aynı seçimdir. ATA kodları kimliği değiştirmez. Numarasız belgelerde aynı kural belge adına uygulanır.

Bir belgeyi birden fazla panele bağlamak için panel adlarını aynı hücreye alt alta yazın. Kayıt kimliği yoksa farklı panel kümelerine ait satırlar ayrı belgeler oluşturur. Eşlenen boş panel hücresi panelsiz bir belgeyi belirtir. Panel sütunu yoksa tek anlamlı eşleşmenin panelleri korunur. Birden fazla olası panel kümesi varsa önizleme satırı reddeder. Mevcut belgeyi başka bir panele taşırken dışa aktarılan kayıt kimliğini ve sürümünü koruyun.

Numara hücresinde alt alta yalnızca `TBD` varsa belge adları kullanılır. Örneğin numara satırları sırasıyla `D-1`, `TBD` ve `D-3` ise ikinci belge adıyla, diğer ikisi numarasıyla eşleşir. Arada boş satır bırakmayın.

## Excel dosyasını düzenleme

- İlk sayfada her belge bir satırdır. Belge numaraları ve revizyon kodları metin, tarihler Excel tarih hücresidir.
- Dışa aktardığınız dosyada kayıt kimliği ve sürümü korunduğunda **Company** değişikliği aynı belgeyi günceller. Sütunu kaldırırsanız şirket korunur. Hücreyi boşaltırsanız şirket bilgisi temizlenir. Yeni şirkette aynı kimlikte başka bir belge varsa önizleme çakışma gösterir.
- **Panel Atamaları** sayfasında her satır bir belge, panel ve ATA ilişkisini gösterir. Aynı belgenin ilişkilerinde aynı **Belge Referansı** değerini kullanın. Bir tarafı boş bırakmak ATA’sız paneli veya panele atanmamış ATA’yı gösterir.
- **Sorumlu (Responsible)** hücresinde her kişiyi ayrı satıra yazın veya noktalı virgülle ayırın. Virgül isim içinde korunur. Boş satırlar ve birebir tekrarlar çıkarılır. Hücrenin tamamı en fazla 1.024 karakter olabilir. Aynı kaynak satırından birden fazla belge oluşursa tümü aynı sorumlu listesini alır.
- **Gereksinimler** ve **İmza Panelleri** hücrelerinde her öğeyi ayrı satıra yazın. Virgül ve noktalı virgül metnin parçası olarak kalır.
- Yeni biçimde boş bırakılan isteğe bağlı bir hücre alanı temizler. Dosyada olmayan bir sütun mevcut değeri korur. Zorunlu bir hücrenin boş olması hatadır. Dosyadan bir belgeyi çıkarmak AW Center’daki belgeyi silmez. O belgeyi kapsam dışında bırakırken ilgili **Panel Atamaları** satırlarını da dosyadan çıkarın.
- Mevcut kaydı düzenlerken gizli kimlik ve sürüm sütunlarını koruyun. Excel importunda önizlemeyi inceleyip onaylayın. Eski dosyalar mevcut import kurallarıyla okunabilir.

Yeni DOORS modüllerinde **Responsible** alanı çok satırlı **Text** olarak oluşturulur. Mevcut **String** alanına aktarırken isimler noktalı virgülle birleştirilir. [IBM’in String kısıtları](https://download.boulder.ibm.com/ibmdl/pub/software/rationalsdp/documentation/product_doc/DOORS/version_9-2/using_doors.pdf#page=121) nedeniyle önizleme 968 UTF-8 baytını aşan aktarımları engeller. Uzun listeler için **Text** türünde bir alan eşleyin.

## DOORS’u hazırlama

1. Bir süper kullanıcı, mevcut kullanıcı veya grup izinleri ekranında **Can export compliance documents to DOORS** iznini atar. Bu izin, kullanıcının erişebildiği Compliance Docs projelerinde geçerlidir.
2. Süper kullanıcı Django Admin’de **Doors export targets** kaydına projeyi, DOORS veritabanı kimliğini ve yazılmasına izin verilen tam klasör yolunu girer. Doğru DOORS veritabanında DXL editöründen `print getDatabaseIdentifier()` çalıştırarak kimliği öğrenebilirsiniz. Örnek kök `/Proje/Sertifikasyon`. Aynı veritabanında farklı projelere çakışan kökler tanımlandığında ilgili hedef reddedilir.
3. Windows DOORS worker hesabına ilgili klasörleri ve modülleri okuma, gereken yerde oluşturma ve exclusive edit izni verilir. Bir klasörde yeni modül oluşturacaksa hesabın klasördeki mevcut öğeleri inceleyebilmesi gerekir. DOORS, görünmeyen bir ad çakışması varsa oluşturma isteğini reddeder. [IBM DXL Referansı](https://download.boulder.ibm.com/ibmdl/pub/software/rationalsdp/documentation/product_doc/DOORS/version_9-2/dxl_reference_manual.pdf#page=183)

## Varsayılan modül

Aktif Superuser, **Administration → Projects → Düzenle → Entegrasyonlar → DOORS**
alanına tam modül yolunu kaydedebilir. İçe ve dışa aktarma pencereleri bu yolu
otomatik doldurur. Kullanıcı işlem öncesinde yolu değiştirebilir. Ayar boşsa
içe aktarmada son başarılı modülü seçme olanağı korunur. Dashboard User yalnızca
daha önce eşleştirilmiş modülü kullanabilir. Varsayılan yol kaydetmek hedef
klasöre yazma yetkisi vermez.

## Önizleme ve uygulama

**Export → DOORS** menüsünde `/Proje/Sertifikasyon/Tam Modül Adı` gibi mutlak modül yolunu girin. Önizleme, aynı kalan, değişecek, eklenecek, silinecek ve korunacak objeleri gösterir. Eksik attribute’lar adları ve türleriyle birlikte listelenir. Mevcut modül için son başarılı DOORS importunda kaydedilen uygun alan adları kullanılır. Aynı adlı fakat uyumsuz türdeki attribute önce DOORS’ta düzeltilmelidir.

İlk aktarımda aynı şirket ve panel kümesinde belge numarası, numara yoksa belge adı üzerinden eşleşmeler önerilir. **Company** alanı eksikse önizleme oluşturulacak alanı gösterir. Şirketi boş ve bağlantısı olmayan bir obje, şirketi dolu bir belgeye bağlanmaz. Birden fazla aday varsa önizlemede doğru objeyi seçin ve yeni önizleme alın.

Onaylanan bağ sonraki aktarımlarda şirket, panel, belge adı veya numarası değişse de korunur. Elle eklenmiş ve bağlanmamış objeler korunur. Sadece AW Center’da silinmiş bağlı belgelerin objeleri geri alınabilir silmeye aday olur. DOORS bağlantıları veya alt objeleri silmeyi etkiliyorsa önizleme çakışma gösterir.

Önizleme 20 dakika geçerlidir. Hedef veya kaynak değişirse yeni önizleme alın. İş sonucu belirsiz görünürse önce DOORS modülünü inceleyin. Yeni önizleme mevcut uzak durumu gösterir. Kaydedilmiş değişiklikleri ve önerilen eşleşmeleri kontrol ettikten sonra yeni bir onay verin.

Bu sürümde Excel kayıpsız gidiş-dönüşü destekler. DOORS exportu okunur attribute’lar yazar. Mevcut DOORS importu kendi eşleme sözleşmesiyle kullanılmaya devam eder.
