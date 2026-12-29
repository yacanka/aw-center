# AW Center Windows Manager

ZIP’in tamamını aynı klasöre çıkarın ve `AWCenterManager.exe` dosyasını açın. `backend`, `frontend`, `launcher.py` ve `_internal` EXE’nin yanında bulunur. Kaynak checkout’unda giriş noktası `AWCenterManager.pyw` dosyasıdır.

Üstte **Local** ve **Prod** durumları birlikte görünür. Her profilin kendi **Çalıştır**, **Durdur** ve **Tarayıcıda aç** düğmeleri vardır. Profil adına tıklayınca alt bölüm o profilin ayarlarını ve hata ayrıntılarını gösterir. **İşlem çıktısı** sekmelerin altında görünür. Ayırıcıyı sürükleyerek çıktı alanının yüksekliğini değiştirebilirsiniz. Profil değiştirdiğinizde çalışan işlemler, seçili sekmeler ve her profilin çıktısı korunur. İlk açılışta Local, sonraki açılışlarda son seçili profil gösterilir. Sunucular kendiliğinden başlamaz.

Local ve Prod birbirinden bağımsız başlatılıp durdurulabilir. Her profil ayrı SQLite dosyası ve özel dosya klasörü kullanır. Aynı adreste port çakışmaları engellenir. Farklı IPv4 adresleri aynı port numarasını kullanabilir. İlk yönetici, migration ve sıfırlama onaylarında pencere başlığındaki profili kontrol edin. Prod frontend derlemesi ve profilin veritabanı bakımı diğer profil çalışırken yapılabilir. Paket kurulumu ortak bağımlılıkları günceller ve bu bağımlılıklar boşta olduğunda başlar. Kurulum sürerken bekleyen başlatma işlemi kurulum bitince otomatik devam eder.

Her iki profilde de \`DOORS_EXECUTABLE\` veya \`DOORS_DATABASE\` ayarlıysa ilk başlattığınız profil DOORS bağlantısını kullanır. İkinci profil DOORS kapalı olarak açılır. Kartında uyarı, işlem çıktısında ayrıntı görünür. DOORS’u diğer profile geçirmek için iki profilin de durmasını bekleyin ve DOORS kullanacak profili önce başlatın. Bu seçim \`.env\` dosyalarını değiştirmez.

## Profil ayarları

İlk kurulumda her iki profil için de **Kaynaklar → Paketleri kur** adımından sonra ilgili profilin **Çalıştır** düğmesi yeterlidir. `.env` seçmeniz gerekmez. Manager yeni SQLite veritabanı için uygulama anahtarlarını üretir ve ilk yönetici hesabını sorar. Sonradan yalnız değiştireceğiniz ayarları içeren bir `.env` seçebilirsiniz.

Local, `127.0.0.1` üzerinde Django için `8000`, Vite için `5173` portunu kullanır. Varsayılan veritabanı `backend/db.sqlite3` dosyasıdır. **Canlı yenileme** Django ve Vite’ın kaynak değişikliklerine tepkisini yönetir.

Prod, makinede algılanan IPv4 adresini ve HTTPS için `443` portunu kullanır. Adres bulunamazsa yalnız bu bilgisayardan erişilebilen `127.0.0.1` kullanılır. Varsayılan veritabanı `%LOCALAPPDATA%\AWCenter\state\production\db.sqlite3` dosyasıdır. Ağdan erişim için sunucunun sabit IPv4 adresini kullanın.

Prod ilk açılışta varsayılan TLS konumunda iki dosya da yoksa seçili adres için kendinden imzalı bir sertifika ve özel anahtar oluşturur. **Çalıştır** mevcut dosyaları değiştirmez. Özel yollar seçtiğinizde iki dosyanın da bulunması gerekir. Tarayıcı kendinden imzalı sertifika için güven uyarısı gösterebilir. Adres değiştiğinde sertifikayı **Dağıtım → Bu IP için sertifika oluştur** ile yenileyebilirsiniz. Bu işlem seçili dosyaların üzerine yazar.

Her profil kendi `.env` dosyasını seçebilir. Seçili dosyadaki bağlantı değerleri formda görünür ve o dosya seçiliyken salt okunur olur. Örneğin `IPV4_ADDRESS` adresi, `PORT` Local ve Prod backend portunu, `DEV_FRONTEND_PORT` Local frontend portunu belirler. Dosya seçimini kaldırdığınızda elle girdiğiniz profil değerleri geri gelir. Manager seçilen dosyayı değiştirmez.

## Veritabanı bakımı

**Veritabanı** sekmesi profil çalışırken oturumun kullandığı SQLite dosyasının ve özel dosya klasörünün tam yollarını gösterir. **Klasörü aç** profil çalışırken de bu SQLite dosyasının bulunduğu dizini açar. Profil durduğunda sekmede bir sonraki başlatmada kullanılacak yollar görünür. Local aktarımından sonra seçili dosya `%LOCALAPPDATA%\AWCenter\state\local-transfers\<aktarım kimliği>\database.sqlite3` olabilir.

**Klasörü değiştir** ile seçtiğiniz yerel klasörde Manager `db.sqlite3` ve `private_media` kullanır. Bu seçim Local ve Prod için ayrı kaydedilir. Prod için proje dizini dışında, OneDrive ile eşitlenmeyen bir yerel NTFS klasörü seçin. Klasör seçmek mevcut verileri taşımaz. **Varsayılana dön** profilin önceki yapılandırmasını kullanır. Seçili `.env` içinde `DATABASE_URL` veya `PRIVATE_MEDIA_ROOT` varsa dosya önceliklidir ve klasör seçimi kilitlenir.

**Veritabanını sıfırla** için profili durdurun ve SQLite araçlarını kapatın. Manager önce seçili SQLite dosyasını `%LOCALAPPDATA%\AWCenter\reset-backups\<dev veya prod>\` altında kullanıcıya özel bir klasöre kopyalar. SHA-256 ve SQLite bütünlüğünü doğruladıktan sonra profil, dosya ve yedek yollarını göstererek onay ister. İptal ederseniz doğrulanan yedek kalır. Onaydan sonra yeni yöneticiyi tanımlayın. Manager yeni şemayı ve hesabı geçici bir dosyada hazırlar. Kaynak ve yedek yeniden doğrulanırsa eski veritabanını tek adımda değiştirir. Ardından **Çalıştır** düğmesine basın.

Bu işlem eski kullanıcılar, projeler ve kayıtlar yerine boş katalog ve yeni yöneticiyle başlatır. Özel dosyalara dokunmaz. Eski kayıtlara bağlı dosyalar yeni veritabanından görünmez. Sıfırlama yedeği yalnız veritabanını içerir ve otomatik migration yedeklerinden ayrı saklanır.

### Sürüm yükseltme

1. Profili durdurun ve SQLite araçlarını kapatın. Veri yolunu, Python sürümünü ve paketleri doğrulayın. Ortam dosyanızı ve anahtarlarınızı ayrıca güvenli bir yerde saklayın. **Veritabanını denetle ve onar** ile bekleyen adım sayısını görebilirsiniz.
2. Local veya Prod için **Sunucu → İsteğe bağlı ayarlar → Bekleyen migration’ları uygula** seçeneğini işaretleyip **Çalıştır** düğmesine basın. Manager tanınan bir şemada bekleyen migration varsa SQLite dosyasını ve özel dosyaları `%LOCALAPPDATA%\AWCenter\backups\<dev veya prod>\` altında yedekler ve doğrular.
3. Manager yedeğin ayrı bir kopyasında migration’ları çalıştırır. Bekleyen adım kalmadığını, SQLite bütünlüğünü ve yabancı anahtar ilişkilerini denetler. Prova başarısız olursa asıl veritabanına migration uygulanmaz ve profil başlamaz.
4. Başarılı provadan sonra profil adını, migration sayısını, veritabanı ve yedek yollarını kontrol edin. **Hayır** işlemi durdurur ve doğrulanan yedeği korur. **Evet** seçildiğinde Manager verileri, yedeği, yapılandırmayı ve migration planını tekrar doğrular. Bunlar değişmediyse migration’ları asıl veritabanına uygular. Profili başlatmadan önce güncel şemayı, migration kayıtlarını, SQLite bütünlüğünü ve tablolar arasındaki ilişkileri kontrol eder.

### Güncelleme başlamadan durursa

**Hata ayrıntıları** bölümünde hangi adımın durduğunu, belirlenebilen nedeni ve neyi kontrol etmeniz gerektiğini okuyun. **Asıl veritabanına migration uygulanmadı** mesajında mevcut kayıtlarınızla devam edebilirsiniz. İşlem klasöründe henüz tamamlanmamış bir yedek bulunabilir. Bu klasörü koruyun. Doğrulanmamış kopyayı asıl dosyanın üzerine yazmayın.

- **SQLite yazma kilidi** alınamadıysa profili ve aynı dosyayı açan diğer araçları kapatın.
- **Özel dosyaların denetimi** sırasında Windows erişimi engellerse Manager’ı çalıştırdığınız hesapla `PRIVATE_MEDIA_ROOT` klasörünü listeleyebildiğinizi ve içindeki dosyaları okuyabildiğinizi kontrol edin. Erişim sağlandığında güncellemeyi yeniden başlatın. Manager, okunamayan dosyaları atlayarak eksik bir yedekle devam etmez.
- **SQLite yedeği**, **özel dosyaların yedeklenmesi** veya **prova** sırasında yeterli disk alanı yoksa profil ve yedek sürücülerinde yer açın. Profil dosyalarını ve kurtarma kayıtlarını silmeyin.
- **Kopyada migration provası** Django hatasıyla durduysa bildirilen son migration adımını ve uygulama sürümünü kontrol edin. Şema veya veri uyuşmazlıkları için düzeltmeyi önce ayrı bir kopyada sınayın.

**Veritabanını denetle ve onar**, bekleyen güncelleme varsa özel dosyaları da denetler. Aynı veritabanı ve aynı plana ait son hazırlık hatasını veya doğrulanmış geri almayı işlem çıktısında gösterir. Önceki Manager sürümlerinin kaydetmediği nedenler sonradan belirlenemez. Geçmişteki hazırlık hatası tek başına asıl veritabanına güncelleme uygulama yetkisi vermez.

Şema veya migration geçmişi seçili sürümle uyumsuzsa **Veritabanını sıfırla** seçeneğini kullanmayın. Önce veritabanı yolunu, kaynak sürümünü ve eksik migration dosyalarını kontrol edin. 28.12.2026 öncesindeki geliştirme şemaları için doğrudan yükseltme yolu yoktur. Bu durumda asıl veriyi koruyun ve aktarımı bir kopya üzerinde planlayın.

### Migration hatasında geri yükleme

Asıl migration veya hemen ardından yapılan veritabanı kontrolü hata verirse Manager profili başlatmaz. Onay verdiğiniz işleme ait yedeği doğrular. Veritabanını kilitler, hata anındaki dosyayı yedek klasörünün `failed-state` altına kopyalar ve SQLite yedeğini aynı veritabanına geri yükler. Bütünlüğü, yabancı anahtarları, migration geçmişini ve özel dosyaları yeniden denetler. Güncelleme kendiliğinden tekrar çalışmaz. Yarım kalan bir işlem onarılırken alınan yedek o onarımın hemen öncesine aittir.

**Geri yüklendi ve doğrulandı** mesajını görürseniz **Hata ayrıntıları** bölümündeki son adımı ve öneriyi inceleyin. Sorunu giderdikten sonra yeni bir prova ve onayla tekrar deneyin. Başarılı güncellemenin ardından migration uygulama seçeneğini kapatabilirsiniz.

**Geri yükleme doğrulanamadı** mesajında veritabanını güvenli kabul etmeyin. Manager yedek bozuksa, hedef dosya değişmişse, SQLite kilitliyse, günlük dosyası varsa veya özel dosyalar yedekle eşleşmiyorsa otomatik geri yüklemeyi durdurur. Özel dosyaların üzerine yazmaz. Yedekleri ve varsa işlem günlüklerini koruyun. Açık bağlantıları kapatıp **Veritabanını denetle ve onar** düğmesini kullanın. Özel dosyalar değiştiyse veritabanı ve dosyaları birlikte inceleyin.

**Durdur** komutu, elektrik kesintisi ve sürecin zorla kapatılması sonrasında **Veritabanını denetle ve onar** ile ilerleyin. İlk kurulum, prova hataları ve başarılı migration sonrasındaki sunucu veya frontend hataları otomatik geri yükleme başlatmaz.

| Hata belirtisi | İlk kontrol |
| --- | --- |
| Tablo veya sütun eksik | Seçili veritabanı yolunu, fiziksel şemayı ve migration kayıtlarını karşılaştırın. |
| Migration bağımlılığı bulunamadı | Aynı sürümün eksiksiz kaynak paketini kullanın. |
| Benzersizlik, zorunlu alan veya ilişki ihlali | Yedek kopyada ilgili veriyi inceleyin. Düzeltmeyi yeni bir migration ile sınayın. |
| SQLite kilitli veya disk dolu | Açık bağlantıları kapatın. Profil ve yedek sürücülerinde prova ile hata kopyası için boş alanı kontrol edin. |

28.12.2026 öncesi geliştirme şeması için otomatik yükseltme yolu yoktur. Veri korunacaksa eski sürümden dışa aktarım ve yeni şemaya doğrulanmış aktarım planlayın. Şema hatasında sıfırlama veya `--fake` ile ilerlemeyin.

### Yedekler ve kurtarma

**Disk kullanımı.** Manager aynı SQLite dosya kimliği için en yeni iki tamamlanmış migration yedeğini tutar. Eski kopyayı kaldırmadan önce kalan yedeklerin veritabanını, özel dosyalarını ve manifestlerini doğrular. Açık migration bulunan veritabanının doğrulanmış yedekleri inceleme süresince korunur. Migration başlamadan duran, aynı manifest ve içeriğe sahip başarısız prova kopyalarından en yenisi kalır.

SQLite günlük kurtarması aynı girdiler için saklanan kopyayı yeniden kullanır. Yeni kurtarma başarıyla tamamlanınca aynı veritabanı yolunun önceki başarılı günlük kopyası kaldırılır. Farklı başarısız kurtarmalar inceleme için saklanır. Windows kaynak kilitleri işlem bitince bırakılır ve boş kilit dosyası temizlenir. Çökmeden kalan boş kilit dosyaları sonraki veritabanı bakımında temizlenir.

Otomatik yedek temizliği bu sürümle oluşturulan kopyalar için geçerlidir. Önceki sürümlerde oluşturulmuş yedeklerin kaldırılması ayrı bir operatör kararıdır.

**Local profilinde** SQLite dosyası ve `PRIVATE_MEDIA_ROOT` için Windows hesabınızın erişimi geçerlidir. Yeni veritabanı klasörün izinlerini devralır. Manager güncelleme, onarım ve geri yükleme sırasında bu dosyaların sahibini veya izin listesini denetlemez ve izinleri değiştirmez. Klasöre başka hesapların da erişimi varsa bu erişim devam eder. Hassas veriler için yalnızca gerekli hesapların erişebildiği bir klasör seçin.

**Her iki profilde** Manager kendi yapılandırmasını, anahtarlarını, yedeklerini ve kurtarma kopyalarını kullanıcıya özel tutar. Dosya bağlantılarını, yedeklerin içeriğini, SQLite bütünlüğünü ve tablo ilişkilerini denetler.

**Prod profilinde** Manager SQLite dosyasının ve özel dosyaların sahipliğini ve izinlerini denetler. Özel dosyalarda profil hesabının tam erişimine ek olarak Windows’un `SYSTEM` hesabının ve yerleşik `Administrators` grubunun izinlerini kabul eder. **Veritabanını denetle ve onar** işlemi SQLite dosyasındaki uygun devralınmış izinleri düzeltebilir. Bekleyen güncelleme varsa özel dosyaların izinlerini yalnızca `db.sqlite3` ile aynı dizindeki `private_media` ağacında düzeltebilir. İzin hatasında **Özellikler → Güvenlik → Gelişmiş** bölümündeki kayıtları BT ile kontrol edin. Veritabanını sıfırlamayın.

**Veritabanını denetle ve onar** düğmesi durdurulmuş Local veya Prod profilinde çalışır. Seçili profilin SQLite dosyasını kullanan diğer araçları kapatın. İşlem çıktısı SQLite bütünlük ve ilişki kontrollerini, bekleyen migration durumunu ve tamamlanmış bir migration kaydının doğrulama sonucunu gösterir. Günlük bulunursa Manager ana veritabanını ve işlem günlüklerini `%LOCALAPPDATA%\AWCenter\recovery\<profil>\<işlem>\original` altında saklar ve SQLite kurtarmasını önce ayrı bir kopyada dener. Daha önce elle taşınmış bir günlüğü veritabanının yanına geri koymayın.

Bekleyen migration’lar seçili kaynakla uyumluysa Manager bir yedek alır, adımları ayrı bir kopyada dener ve güncellemeyi uygulamadan önce onay ister.

Migration geçmişinde tanınmayan kayıtlar veya fiziksel şemada eksik tablo ya da sütun varsa Manager veritabanını ve özel dosyaları `%LOCALAPPDATA%\AWCenter\recovery\<profil>\schema-…` altında birlikte saklar. Tanınmayan kayıtlar için yerel Git geçmişindeki birinci ebeveyn zincirinde migration adları birebir eşleşen bir sürüm arar. Bulursa o sürümün tam kaynak ZIP’ini profilin kurtarma alanında bir kez hazırlar ve sonraki kurtarma kopyalarıyla kullanır. Manager ZIP’i Git içeriğiyle karşılaştırarak geçici klasöre açar. Ayrı bir veritabanı kopyasında Django şemasını, proje ve kullanıcı kayıtlarını ve etkin bir hesap varsa uygulama oturumunu doğrular. Sonucu işlem çıktısına yazar ve geçici prova klasörünü temizler. Kurtarma kopyası inceleme için saklanır. Eski baseline’lar arasında otomatik veri geçişi uygulanmaz.

Profilde seçili `.env` bir kurtarma klasöründeki `database.sqlite3` ve `private_media` çiftini gösteriyorsa **Veritabanını denetle ve onar** bu kopyayı salt okunur açar. Veritabanı ve özel dosyaları manifest ile karşılaştırır ve eşleşen hazır kaynak ZIP’ini doğrular.

**Local → Veritabanı → Kurtarma kopyasını aktar** daha önce doğrulanmış bir `database.sqlite3` ve ona ait hazır kaynak ZIP’iyle çalışır. Manager ayrı bir güncel SQLite veritabanı hazırlar; proje ve kullanıcı kayıtlarını, grupları, doğrudan yetkileri, proje rollerini ve ilişkilerini doğrular. Özel dosyalar doğrulanmış kopyadan aktarılır. Önceki oturumlar ve worker kayıtları çalışma zamanı verisidir. Eşlenemeyen dolu iş tablosu varsa işlem durur. Manager doğrulama özetini gösterir ve ancak onaydan sonra Local veri yollarını değiştirir. Kaynak `.env` ve asıl veritabanı korunur.

Yarım kalan güncellemede **Veritabanını denetle ve onar** önce uygulanmış adımları, kayıtlı planı, yedeği ve fiziksel şemayı doğrular. Kalan migration’lar atomikse mevcut veritabanının ve özel dosyaların yeni yedeğini alır. Kalan adımları ayrı kopyada dener ve başarılı provadan sonra yeniden onay ister. Son doğrulamadan sonra profili **Çalıştır** ile açabilirsiniz. Prova hatasının ayrıntısı işlem çıktısında görünür.

SQLite dosyası silindiyse **Çalıştır**, ilk yönetici hesabını sorarak yeni bir veritabanı hazırlar. Önceki yedekler ve migration kayıtları korunur. Yeni veritabanı kendi işlem geçmişiyle açılır. Ana dosyaya ait SQLite günlükleri hâlâ duruyorsa ilk kurulumdan önce eski veritabanı ve günlükleri birlikte kurtarma açısından değerlendirin.

## Python ve paketler

Proje klasöründe hazır bir `.venv` varsa varsayılan ortam odur. Listeden kurulu bir CPython da seçebilirsiniz. Manager listeyi ilk açılışta sessizce tarar ve sonraki açılışlarda kaydedilen sonucu gösterir. Python kurduğunuzda veya kaldırdığınızda listenin yanındaki **↻** düğmesiyle yeniden tarayın. Hazır ortamdan farklı bir yorumlayıcı seçildiğinde paket kurulumu o profil için ayrı bir sanal ortam hazırlar. Projenin CI’da sınanan Python sürümü 3.11.x’tir.

**Kaynaklar → Paketleri kur** doğrudan kurulumu başlatır. **Eksik paketleri listele** isteğe bağlıdır. Manager bir Git checkout’undan açıldığında bölümün adı **Paketler ve Arşivler** olur. **Çalıştır** günlük kullanımda paket taraması veya kurulumu yapmaz.

Manager, bir Python paketi bulunamadığında, seçili Python sürümüyle uyuşmadığında veya derlenemediğinde diğer paketleri aynı kaynaktan kurmaya devam eder. İşlem çıktısında atlanan paketi ve nedenini gösterir. Sonunda kurulu sürümleri ve bağımlılıkları denetler. Eksikler varsa kurulan paketler korunur ve kurulum eksik olarak raporlanır. Frontend kurulumu da denenir.

Eksikleri giderip **Paketleri kur** düğmesine tekrar basın. Aynı sanal ortamda yalnız eksik veya sürümü farklı Python paketleri yeniden istenir. Tam kurulum için en az 3.11.5 olan bir CPython 3.11.x sürümü seçin. Farklı bir Python seçimi ayrı bir sanal ortam oluşturabilir. Depoya erişim, sertifika, bütünlük veya disk hatalarında Python kurulumu durur.

Local ve Prod varsayılan olarak `npm i --no-save` kullanır. npm mevcut paketleri kullanabilir ve proje dosyalarını değiştirmez. **Temiz kurulum (npm ci)** seçeneği `package-lock.json` gerektirir. Manager bu seçimi profil için hatırlar. Temiz kurulum ve özel registry yolları içeren kurumsal kurulumlar geçici klasörde hazırlanır. Başarılı kurulumda eski ağaç `.runtime/npm-backups` altında korunur.

| Mod | Gerekli bilgiler |
| --- | --- |
| Online | Genel PyPI ve npm depoları kullanılır. |
| Kurumsal | PyPI indeksinin ve npm registry’nin tam URL’leri, varsa tüm alt yollarıyla girilir. |
| Offline | Wheels klasörünü ve npm cache klasörünü ayrı ayrı seçin. Tam pakette bunlar `dependencies/wheels` ve `dependencies/npm-cache` altındadır. |

## ZIP arşivleri

**Offline paket hazırla** Git olmadan da çalışır. İki seçenek aynı biçimde bir bağımlılık ZIP’i üretir.

- **Doğrudan kaynaktan hazırla** seçili kaynağı kullanır. Projeye paket kurmadan ve frontend derlemeden ZIP hazırlar.
- **Kurulu paketleri kullan** proje sürümleriyle eşleşen özgün kurulum dosyalarını alır. Manager çevrimiçi kurulumda Python wheel dosyalarını seçili sanal ortamın `manager-wheels` klasöründe tutar. npm kendi önbelleğini kullanır. Önceki sürümlerde yapılan kurulumlarda veya önbellek temizlendiğinde eksik dosyalar için Online ya da Kurumsal modu seçin. Offline modunda ağdan paket indirilmez.

Hedef Windows x64 bilgisayarda aynı proje sürümü, CPython 3.11.x ve uyumlu Node.js/npm gerekir. ZIP’i proje köküne çıkarın. **Offline** moduna geçince boş alanlar `offline/wheels` ve `offline/npm-cache` ile doldurulur. Önceden seçilmiş klasörler varsa yolları kontrol edip **Paketleri kur** düğmesine basın. ZIP kaynakları, sanal ortamı, veritabanını ve kullanıcı ayarlarını içermez.

**Proje ZIP’i oluştur** Git’in takip ettiği kaynak dosyalarının diskteki hâlini alır. Takip edilmeyen yeni bir dosyayı dahil etmek için önce Git takibine alın. **Bağımlılıkları ekle** seçiliyse Manager, sekmedeki paket kaynaklarından kilitli Python wheel dosyalarını ve npm önbelleğini hazırlar ve doğrular. Hedef Windows x64 bilgisayarda CPython 3.11.x ve proje ile uyumlu Node.js/npm kurulu olmalıdır. ZIP’i çıkarıp proje kökünde `python launcher.py setup --mode offline --offline-dir offline` komutunu çalıştırın. Seçeneği kaldırırsanız ZIP kaynak ve lock dosyalarını içerir. Bu durumda bağımlılıkları hedef bilgisayarda ayrıca sağlayın.

**Git değişikliklerini paketle** ile en yeni commit’ten başlayarak paketlenecek commit sayısını seçin. ZIP seçili aralığın sonundaki dosya sürümlerini, silinen yolları ve commit özetini içerir. Hedefte ZIP’i ayrı bir klasöre çıkarın ve `UYGULAMA.txt` dosyasında belirtilen başlangıç sürümüne uygulayın. Yeni bir ZIP dosyası adı seçerek kaydedin.

## Çalıştırma

Çalıştır ilk kez kullanılacak bir SQLite dosyası için yönetici kullanıcı adı ve parolasını ister, şemayı hazırlar ve sunucuyu başlatır. Mevcut bir veritabanını güncellemek için [Sürüm yükseltme](#sürüm-yükseltme) adımlarını izleyin. **Bekleyen migration’ları uygula** seçeneği varsayılan olarak kapalıdır ve her profil için ayrı kaydedilir. Her güncelleme için başarılı prova ve ayrı onay gerekir. Bekleyen migration yoksa onay sorulmaz.

Prod ilk açılışta derlenmiş arayüz eksikse arayüzü derler ve statik dosyaları yayımlar. Kaynak değişikliklerinden sonra **Frontend’i derle** ile yeniden derleyebilirsiniz. **Dağıtım → Başlangıç kontrolleri** altında Django dağıtım kontrolü, bekleyen migration kontrolü, statik dosyaları toplama ve frontend çıktısını doğrulama ayrı ayrı seçilebilir. Dördü de ilk kullanımda kapalıdır. Seçtiğiniz adım başarısız olursa başlatma durur ve hata ekranda gösterilir.

**Frontend’i derle** paket kurmaz. **Frontend derleniyor** aşamasında hata alırsanız **Hata ayrıntıları** bölümünde çıkış kodunu ve önerilen kontrolü inceleyin. Manager ham npm çıktısını göstermez. **Kaynaklar → Eksik paketleri listele** ile kurulu sürümleri kontrol edin. Eksik veya farklı sürüm varsa iki profili durdurun, kurumsal ağda **Kurumsal** seçeneğini ve kurumun paket depolarını doğrulayın. **Paketleri kur** tamamlandıktan sonra **Dağıtım → Frontend’i derle** işlemini tekrarlayın.

Bildirim worker’ı parola sıfırlama ve JIRA hatırlatma kuyruklarına erişince açılış için hazır sayılır. Bekleyen bildirimler ve SMTP gönderimleri worker’da arka planda işlenir.

**Durdur** yalnız ilgili profildeki işlemi ve ona bağlı süreçleri kapatır. Manager penceresini kapatırsanız iki profilin de işlemleri durdurulur ve süreçlerin kapanması beklenir. Terminalde kullanılan `launcher.py prod` kendi dağıtım kontrollerini çalıştırmaya devam eder.

## Windows paketi

Tam çevrimdışı paket için hedef seçerseniz Manager oraya yazar. Varsayılan hedef kullanıcı klasörünüzdeki `Downloads\AWCenter` dizinidir. Aynı içerik yeniden istendiğinde Manager önce son çıktının bütünlüğünü doğrular. Eksik dosya bekleyen tek bir hazırlığın doğrulanmış girdileri yeniden kullanılabilir. Hazırlık tamamlanınca ara kopyalar kaldırılır.

Kurulan Python ve npm paketleri çalışma ortamında kalır. Paket indirmeleri geçicidir. Manager’ın yönettiği sürümlerde kurulu dosyalar katalogdaki bütünlük kaydıyla doğrulanabiliyorsa kurulum ayrıca arşiv saklamaz. Tamamen çevrimdışı yeniden kurulum için seçtiğiniz depoyu veya dışa aktardığınız paketi saklayın.

Windows x64 üzerinde CPython 3.11 ve Tk ile repository kökünden `python scripts/build_manager.py --output AWCenterManager-windows-x64.zip` komutunu çalıştırın. Derleyici ZIP’i ve arşivin SHA-256 değerini içeren `.sha256` dosyasını üretir. Dosya bazında bütünlük manifesti ZIP’in içinde bulunur. Paketleme ve dağıtım doğrulamaları günlük Manager çalıştırmasından bağımsızdır.

### GitHub Actions kontrolleri

Her push ve pull request için Windows üzerinde Manager sözleşmeleri, başlangıç, izinler, güvenlik duvarı, TLS ve araç doğrulamaları çalışır. Yalnızca uygulama arayüzü değiştiğinde bu kontroller tamamlanır ve Manager ZIP’i üretilmez. Genel CI ve Certification Dashboard kontrolleri kendi kurallarını izler.

Manager, launcher, paketleme, kurulum araçları, ilgili testler, bağımlılık kilitleri veya Manager iş akışı değiştiğinde kaynak kurulumu, ZIP üretimi ve yedi paketli Windows denemesi de çalışır. [İş akışındaki](../.github/workflows/manager-windows.yml) `scope` işi tüm push farkını veya pull request’in hedef dalla birleşmiş hâlini karşılaştırır. Taşınan dosyaların eski yolu da denetlenir. Yeni dalda veya karşılaştırma yapılamadığında tam kontrol seçilir.

Her etiket, `release/*` dalı, bu dalları hedefleyen pull request’ler ve her gece Türkiye saatiyle 01:17 için planlanan koşu tam doğrulamayı başlatır. Dağıtımdan önce ilgili sürümün tam doğrulamasını kontrol edin. Gerektiğinde **Actions → Portable Windows desktop manager → Run workflow** üzerinden hedef dalı seçin.

Tam koşuda Python, Node.js ve npm arşivlerinin önbellek anahtarı `scripts/launcher/installation_catalog.json` içeriğine bağlıdır. Her kullanımda dosya listesi ve SHA-256 değerleri yeniden doğrulanır. Eksik veya değiştirilmiş bir arşiv doğrulamayı durdurur. Kurulu ortamlar, Manager ZIP’i ve kabul sonuçları her tam koşuda yeniden oluşturulur.
