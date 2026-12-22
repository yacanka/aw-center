# AW Center Windows Manager

ZIP’in tamamını aynı klasöre çıkarın ve `AWCenterManager.exe` dosyasını açın. `backend`, `frontend`, `launcher.py` ve `_internal` EXE’nin yanında bulunur. Kaynak checkout’unda giriş noktası `AWCenterManager.pyw` dosyasıdır.

İlk açılışta **Local** veya **Prod** seçin. Seçim profilin formunu açar. **Geri** ile diğer profile geçebilirsiniz. Sonraki açılışta Manager son profili gösterir ve **Çalıştır** düğmesine basmanızı bekler.

## Profil ayarları

İlk kurulumda her iki profil için de **Kaynaklar → Paketleri kur** adımından sonra **Sunucu → Çalıştır** yeterlidir. `.env` seçmeniz gerekmez. Manager yeni SQLite veritabanı için uygulama anahtarlarını üretir ve ilk yönetici hesabını sorar. Sonradan yalnız değiştireceğiniz ayarları içeren bir `.env` seçebilirsiniz.

Local, `127.0.0.1` üzerinde Django için `8000`, Vite için `5173` portunu kullanır. Varsayılan veritabanı `backend/db.sqlite3` dosyasıdır. **Canlı yenileme** Django ve Vite’ın kaynak değişikliklerine tepkisini yönetir.

Prod, makinede algılanan IPv4 adresini ve HTTPS için `443` portunu kullanır. Adres bulunamazsa yalnız bu bilgisayardan erişilebilen `127.0.0.1` kullanılır. Varsayılan veritabanı `%LOCALAPPDATA%\AWCenter\state\production\db.sqlite3` dosyasıdır. Ağdan erişim için sunucunun sabit IPv4 adresini kullanın.

Prod ilk açılışta varsayılan TLS konumunda iki dosya da yoksa seçili adres için kendinden imzalı bir sertifika ve özel anahtar oluşturur. **Çalıştır** mevcut dosyaları değiştirmez. Özel yollar seçtiğinizde iki dosyanın da bulunması gerekir. Tarayıcı kendinden imzalı sertifika için güven uyarısı gösterebilir. Adres değiştiğinde sertifikayı **Bu IP için sertifika oluştur** ile yenileyebilirsiniz. Bu işlem seçili dosyaların üzerine yazar.

Her profil kendi `.env` dosyasını seçebilir. Seçili dosyadaki bağlantı değerleri formda görünür ve o dosya seçiliyken salt okunur olur. Örneğin `IPV4_ADDRESS` adresi, `PORT` Local ve Prod backend portunu, `DEV_FRONTEND_PORT` Local frontend portunu belirler. Dosya seçimini kaldırdığınızda elle girdiğiniz profil değerleri geri gelir. Manager seçilen dosyayı değiştirmez.

## Veritabanı bakımı

**Disk kullanımı.** Manager aynı SQLite dosya kimliği için en yeni iki tamamlanmış migration yedeğini tutar. Eski kopyayı kaldırmadan önce kalan yedeklerin veritabanını, özel dosyalarını ve manifestlerini doğrular. Açık migration bulunan veritabanının doğrulanmış yedekleri inceleme süresince korunur. Migration başlamadan duran, aynı manifest ve içeriğe sahip başarısız prova kopyalarından en yenisi kalır.

SQLite günlük kurtarması aynı girdiler için saklanan kopyayı yeniden kullanır. Yeni kurtarma başarıyla tamamlanınca aynı veritabanı yolunun önceki başarılı günlük kopyası kaldırılır. Farklı başarısız kurtarmalar inceleme için saklanır. Windows kaynak kilitleri işlem bitince bırakılır ve boş kilit dosyası temizlenir. Çökmeden kalan boş kilit dosyaları sonraki veritabanı bakımında temizlenir.

Otomatik yedek temizliği bu sürümle oluşturulan kopyalar için geçerlidir. Önceki sürümlerde oluşturulmuş yedeklerin kaldırılması ayrı bir operatör kararıdır.

Windows’ta bakım işlemi, seçili SQLite dosyasında ve denetim sırasında okuduğu yönetilen profil dosyalarında üst klasörden devralınan izinleri gerektiğinde otomatik olarak kullanıcıya özel hale getirir. İşlem çıktısında düzenlenen yol görünür. Başka bir hesap dosyanın sahibiyse veya güvenilmeyen bir hesaba yazma izni verilmişse Manager ilgili yolu bildirir.

**Veritabanını denetle ve onar** düğmesi durdurulmuş Local veya Prod profilinde çalışır. Seçili profilin SQLite dosyasını kullanan diğer araçları kapatın. İşlem çıktısı SQLite bütünlük ve ilişki kontrollerini, bekleyen migration durumunu ve tamamlanmış bir migration kaydının doğrulama sonucunu gösterir. Günlük bulunursa Manager ana veritabanını ve işlem günlüklerini `%LOCALAPPDATA%\AWCenter\recovery\<profil>\<işlem>\original` altında saklar ve SQLite kurtarmasını önce ayrı bir kopyada dener. Daha önce elle taşınmış bir günlüğü veritabanının yanına geri koymayın.

Yarım kalan güncellemede **Veritabanını denetle ve onar** önce uygulanmış adımları, kayıtlı planı, yedeği ve fiziksel şemayı doğrular. Kalan migration’lar atomikse mevcut veritabanının ve özel dosyaların yeni yedeğini alır. Migration’ları ayrı kopyada çalıştırır ve prova başarılı olduğunda asıl veritabanına uygular. Son doğrulamadan sonra profili **Çalıştır** ile açabilirsiniz. Prova hatasının ayrıntısı işlem çıktısında görünür.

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

Çalıştır ilk kez kullanılacak bir SQLite dosyası için yönetici kullanıcı adı ve parolasını ister, şemayı hazırlar ve sunucuyu başlatır. Mevcut bir veritabanını güncellemek için Local veya Prod profilinde **Sunucu → İsteğe bağlı ayarlar → Bekleyen migration’ları uygula** seçeneğini işaretleyip **Çalıştır** düğmesine basın. Seçenek varsayılan olarak kapalıdır ve her profil için ayrı kaydedilir. Bekleyen migration varsa Manager önce veritabanı ve özel dosyaların yedeğini doğrular. Migration veya son kontrol başarısız olursa sunucu ve worker’lar başlatılmaz.

Prod ilk açılışta derlenmiş arayüz eksikse arayüzü derler ve statik dosyaları yayımlar. Kaynak değişikliklerinden sonra **Frontend’i derle** ile yeniden derleyebilirsiniz. **Gelişmiş ayarlar** altında Django dağıtım kontrolü, bekleyen migration kontrolü, statik dosyaları toplama ve frontend çıktısını doğrulama ayrı ayrı seçilebilir. Dördü de ilk kullanımda kapalıdır. Seçtiğiniz adım başarısız olursa başlatma durur ve hata ekranda gösterilir.

Bildirim worker’ı kuyruk tablolarına erişince açılış için hazır sayılır. Bekleyen bildirimler ve SMTP gönderimleri worker’da arka planda işlenir.

**Durdur** Manager’ın başlattığı sunucuyu ve worker süreçlerini kapatır. Terminalde kullanılan `launcher.py prod` kendi dağıtım kontrollerini çalıştırmaya devam eder.

## Windows paketi

Tam çevrimdışı paket için hedef seçerseniz Manager oraya yazar. Varsayılan hedef kullanıcı klasörünüzdeki `Downloads\AWCenter` dizinidir. Aynı içerik yeniden istendiğinde Manager önce son çıktının bütünlüğünü doğrular. Eksik dosya bekleyen tek bir hazırlığın doğrulanmış girdileri yeniden kullanılabilir. Hazırlık tamamlanınca ara kopyalar kaldırılır.

Kurulan Python ve npm paketleri çalışma ortamında kalır. Paket indirmeleri geçicidir. Manager’ın yönettiği sürümlerde kurulu dosyalar katalogdaki bütünlük kaydıyla doğrulanabiliyorsa kurulum ayrıca arşiv saklamaz. Tamamen çevrimdışı yeniden kurulum için seçtiğiniz depoyu veya dışa aktardığınız paketi saklayın.

Windows x64 üzerinde CPython 3.11 ve Tk ile repository kökünden `python scripts/build_manager.py --output AWCenterManager-windows-x64.zip` komutunu çalıştırın. Derleyici ZIP’i ve arşivin SHA-256 değerini içeren `.sha256` dosyasını üretir. Dosya bazında bütünlük manifesti ZIP’in içinde bulunur. Paketleme ve dağıtım doğrulamaları günlük Manager çalıştırmasından bağımsızdır.
