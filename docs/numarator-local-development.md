# AW Center ve Numarator'ü birlikte çalıştırma

İki uygulama ayrı veritabanlarıyla çalışır. Numara üretimi yalnız AW Center'ın
mevcut local job worker'ından Numarator özel API'sine gider.

| Servis | Adres |
| --- | --- |
| AW Center arayüzü | `http://127.0.0.1:5173/app/compdocs/hys` |
| AW Center backend | `http://127.0.0.1:8000` |
| Numarator arayüzü | `http://127.0.0.1:5174` |
| Numarator backend | `http://127.0.0.1:8100` |

## Format ve erişim hazırlığı

1. Numarator arayüzünde kullanılacak formatları oluştur ve aktif hale getir.
   Cover page çıktısı en fazla 32 karakter olmalıdır. Formattaki dinamik
   `context` alanları AW Center üzerinde de gösterilir. Varsayılan değerler
   ipucu olarak görünür; varsayılanı olmayan alanlar kullanıcıdan istenir.
2. Numarator'de her yetkili kullanıcı için ayrı API anahtarı oluştur. `allowed_formats`
   yalnız bu formatların UUID'lerini içersin. Gerekli scope'lar:
   `formats:read`, `numbers:generate`, `numbers:read`, `numbers:status`.
3. Superuser hesabıyla **Yönetim → Projeler** ekranında etkin projeyi düzenle.
   **Proje özellikleri → Numaratör** seçeneğini işaretle ve format kodlarını ekle.
   Aktarım dosyasında `capabilities` listesine `numarator` ekle.
   `numarator_formats` alanı örneğin `["COVER_PAGE","COVER_PAGE_YEAR"]` olabilir.
4. AW Center'ın git dışındaki yerel environment dosyasında entegrasyonu aç.

```dotenv
NUMARATOR_BASE_URL=http://127.0.0.1:8100
INTEGRATION_CREDENTIAL_ENCRYPTION_KEY=<ayrı-Fernet-anahtarı>
```

Her kullanıcı Integration Hub'da **Numarator → Connect** ile kendi API
anahtarını girer. Yerel worker izinli bir formatı okuyarak bağlantıyı doğrular
ve sonraki işlemlerde kullanıcının şifreli bağlantısını çözer. Anahtar .env,
tarayıcı depolaması veya job payload'ına yazılmaz.

Format listesi proje bazında yönetici tarafından izin verilen kodlardan oluşur.
Bir kod verilirse eski tek-format sözleşmesi korunur; birden fazla kod verilirse
kullanıcı formda seçim yapar. Numarator ayrıca API anahtarının gerçek format
izinlerini ve formatın aktifliğini üretim sırasında doğrular.

## Başlatma

Numarator repo kökünde:

```bash
python launcher.py dev --backend-port 8100 --frontend-port 5174 --migrate
```

AW Center repo kökünde, ikinci terminalde:

```bash
python launcher.py dev --backend-port 8000 --frontend-port 5173 --migrate --exclude-doors
```

`--migrate` yalnız ilk kurulumda veya bekleyen migration varsa gerekir.
`AWCENTER_ENV_FILE` ile farklı bir yerel profile geçilebilir. Mevcut veritabanının
migration geçmişi uyumsuzsa geçmişi değiştirme veya veriyi silme; önce backup al
ve ayrı geliştirme veritabanı kullanan bir profil seç.

Numarator launcher seçilen backend portunu Vite proxy'sine, frontend portunu
Django development CSRF/CORS ayarlarına iletir. Development cookie adları
`dn_csrftoken` ve `dn_sessionid` olduğundan aynı hosttaki AW Center oturumuyla
çakışmaz. Production cookie davranışı korunur.

## Arayüzde numara atama

1. AW Center'da ilgili projenin Compliance Documents ekranını aç.
2. Cover Page No alanı boş bir belgeyi düzenle veya yeni belge oluştur.
3. **Create with Numarator** seçeneğini ve **Cover page number format** alanından
   izinli formatı seç.
4. Formatın dinamik alanlarını doldur. Zorunlu alanlar boşken veya format
   bilgisi yüklenemezken numara alınmaz.
5. **Get number from Numarator** düğmesine bas.

**Assign missing numbers** yalnız tablonun o an gösterdiği sayfadaki eksik
numaralı aktif belgelere uygulanır. Format alanlarına girilen değerler seçilen
belgelerin tümünde kullanılır. Format alanlarını okumak için de local worker
çalışmalıdır. Numarator'a giden tahsis ve format çağrılarını local worker yapar.

Kaydetme belge snapshot'ını ve seçilen formatı kalıcı tahsis kaydına yazar.
Mevcut belgede form değişiklikleri, cover page numarası, sürüm ve history aynı
transaction içinde kaydedilir. İşlem sırasında belge/cover page sürümü değişirse
yerel yazım durur. Başarılı yerel kayıttan sonra Numarator'e `used` bildirilir.
Geçici hata için **Retry** aynı tahsisi devam ettirir; yeni numara tüketmez.
Sayfa yenilendiğinde mevcut belge tekrar açılırsa kullanıcıya ait tamamlanmamış
tahsis yüklenir; aynı işlem ekrandaki **Retry** düğmesinden sürdürülebilir.
Manuel giriş ve numarası dolu belgelerin normal düzenleme akışı korunur.

macOS worker'ı Windows ile aynı `spawn` bootstrap'ını kullanır. Bu seçim macOS
sistem kütüphanelerinin thread başlatması nedeniyle `fork` sonrası ortaya çıkabilen
çökmeyi giderir. [Python multiprocessing açıklaması](https://docs.python.org/3.11/library/multiprocessing.html#contexts-and-start-methods)
bu platformda `spawn` kullanımını destekler.

## Doğrulama

Production'daki **Live check** yalnız Numarator adresine erişimi sınar; API
anahtarı göndermez ve `formats:read` / `numbers:generate` yetkilerini doğrulamaz.
Başarılı live check sonrasında format okuma job'ı yine başarısız olabilir.
Job mesajındaki güvenli hata nedenine göre kontrol et:

- **TLS:** Worker'ın `NUMARATOR_CERTIFICATE_FILE` dosyasına erişimini ve
  sertifikanın bağlantıda kullanılan hostname/IP ile eşleşmesini kontrol et.
  Mevcut özel CA dosyası, process genelindeki `REQUESTS_CA_BUNDLE` veya
  `CURL_CA_BUNDLE` değerlerinden önce gelir ve Windows CA/ROOT, OpenSSL sistem
  varsayılanları ile Requests'in genel CA deposuna eklenir. CA seçilmezse bu
  varsayılan depolar kullanılır; ortamdan çözümlenen CA da bunlara eklenir.
  Sertifikanın geçerlilik ve SAN/hostname denetimleri sürer; TLS doğrulamasını kapatma.
- **HTTP 401:** Worker'ın API anahtarının Numarator'de geçerli ve aktif olduğunu
  kontrol et.
- **HTTP 403:** Anahtarın gerekli scope'larını ve format erişimini kontrol et.
- **HTTP 404:** Base URL'nin Numarator uygulamasına ait olduğunu, private v1
  API'nin mevcut olduğunu ve izinli aktif formatın **kodunu** kullandığını
  kontrol et. `numarator_formats` alanına format kodlarını gir.

Environment veya credential değişikliklerinden sonra launcher ve worker'ları
yeniden başlat. API anahtarını ya da upstream hata gövdesini loglara ekleme.

AW Center'da `tests.compliance.test_numbering`, Numarator client contract testleri ve
frontend `editor.test.ts`; Numarator'de launcher ile cookie/CSRF testleri bu
sözleşmeyi kapsar. İki gerçek servisle kabul kontrolünde seçilen formatın çıktısı,
aynı isteğin tekrarında tek tahsis ve uzak kaydın `used` durumu birlikte doğrulanır.
