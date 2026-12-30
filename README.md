# AW Center

AW Center; proje bazlı uyumluluk dokümanı yönetimini, JIRA ve mühendislik entegrasyonlarını, Office/PDF araçlarını tek uygulamada birleştirir. Django ve Vue ile geliştirilmiştir.

## Veri güvenliği

AW Center, kullanıcı erişimini ve doküman işlemlerini uygulama sunucusunda denetler:

- **Proje bazlı yetkilendirme:** Certification işlemlerinde sunucu, kullanıcıya ve gruplarına tanımlanan proje izinlerini görevden gelen okuma izniyle birleştirir.
- **Oturum koruması:** Kullanıcı oturumları sunucuda yönetilir. Oturum çerezi JavaScript erişimine kapalıdır; veri değiştiren tarayıcı isteklerinde CSRF doğrulaması uygulanır.
- **Korumalı dosya erişimi:** Arka plan işlerinin çıktı dosyaları yalnızca işi başlatan kullanıcıya sunulur. İndirme öncesinde SHA-256 ile dosya bütünlüğü doğrulanır.
- **Dosya yükleme kontrolleri:** Dosya adı, boyutu, uzantısı ve içerik imzası kontrol edilir; arşivlerde açılmış boyut ve dosya yolları da denetlenir.
- **Değişiklik geçmişi:** Uyumluluk dokümanlarındaki değişiklikler geçmiş kayıtlarıyla izlenebilir.
- **Şifreli bağlantı:** Windows production kurulumu HTTPS üzerinden çalışır; tarayıcı ile sunucu arasındaki iletişim TLS ile şifrelenir.

## Gereksinimler

- CPython 3.11.x (geliştirme, CI ve production)
- Node.js 22 ve npm
- Kullanılacak doküman araçlarının sistem bağımlılıkları

## Kurulum ve çalıştırma

Windows’ta taşınabilir ZIP’in tamamını çıkarıp `AWCenterManager.exe` dosyasını açın.
**Local** veya **Prod** profilini seçin. **Kaynaklar** bölümünden eksik paketleri
kontrol edip kurabilirsiniz. Prod frontend derlemesini profil formundan başlatın.
**Çalıştır** seçilen ayarlarla sunucuyu açar. [Masaüstü yöneticisi rehberi](docs/windows-manager.md)
Terminal akışı `AWCenter.cmd` ile kullanılabilir.
[Windows CLI yardımcısı](docs/windows-install-helper.md) ayrıntıları açıklar.

Mevcut Python/Node kurulumu olan development ortamlarında aşağıdaki düşük seviyeli
launcher akışı da kullanılabilir.

Bağımlılıkları kurun:

```bash
python launcher.py setup
```

Ortam yapılandırmasını tamamlayıp uygulamayı başlatın:

```bash
python launcher.py check
python launcher.py dev --migrate
```

Sonraki çalıştırmalarda `python launcher.py dev` yeterlidir. Yeni migration varsa `--migrate` ekleyin. Launcher, uygulama ile arka plan işlerini birlikte başlatır.

Varsayılan adresler:

- Uygulama: http://127.0.0.1:5173/app/
- API: http://127.0.0.1:8000/api/

## Kontroller

```bash
python launcher.py check
python launcher.py test
npm --prefix frontend run build
```

## Windows production

Güncel production kurulumu Windows üzerinde `launcher.py prod` ile çalışır. Kurulum adımları için [deployment rehberini](docs/deployment.md) izleyin.

```bash
python launcher.py prod --help
```

## Proje yönetimi

**Administration → Projects** ekranını Dashboard ile sınırlanmamış aktif Superuser hesapları kullanabilir. **Users** için mevcut kullanıcı yönetimi izinleri geçerlidir. Projeleri sıralamak için filtreleri temizleyip satırdaki okları kullanın. Aynı katalog başka bir kullanıcı tarafından değiştirildiyse uygulama listeyi yeniler.

**Administration → Projects** altında projeyi açıp **Proje → Kataloğa yükle** ile görsel ekleyin. Katalog yeni kurulumda boştur. Tek kareli, en fazla 16 megapiksel JPEG, PNG ve WebP dosyaları kabul edilir. Sunucu görseli WebP olarak `PRIVATE_MEDIA_ROOT/project-artwork/` altında saklar ve dosya adıyla ortak katalogda gösterir. Seçimi projeye bağlamak için **Kaydet** düğmesine basın. **Resim simgesi** seçeneği görseli katalogdan silmeden projeden kaldırır. Görsel yoksa veya yüklenemezse web ve Windows Viewer proje kartlarında resim simgesi görünür.

Proje JSON dosyası yalnız görsel anahtarını taşır. Başka bir kuruluma aktarırken özel görselleri önce aynı adlarla yükleyin. Yedeklere özel görsel klasörünü dahil edin. Windows görüntüleyicisi indirildiği anda erişilebilen projelerin özel görsellerini içerir. Görseller değiştiğinde EXE’yi yeniden indirin.

## Proje özellikleri

Aktif Superuser, **Administration → Projects → Proje yönetimi → Proje özellikleri** bölümünde Sertifikasyon, Office, DOORS, JIRA, DocProof ve Teamcenter seçeneklerini yönetir. Yeni projede Sertifikasyon ve Office seçili gelir. Tümünü kaldırıp kaydedebilirsiniz. Kapalı özelliklerin işlemleri görünmez. Bir özelliği açmak kullanıcıya rol vermez.

Sertifikasyon, proje dokümanlarını ve organizasyonu birlikte açar. Projeye bağlı Excel, Word ve PowerPoint işlemleri için Office gerekir. Ortak kişi dizininin Excel yüklemesi proje ayarlarından bağımsızdır. Revizyon kontrolü ve otomatik takip yalnız o projede açık olan ve kullanıcının erişebildiği kaynakları kullanır. Toplu işlemler tek proje içinde yapılır.

Yeni kurulum boş katalogla başlar. [Katalog rehberi](docs/private-workflow-configuration.md) v2 dosya biçimini açıklar. Eski proje ayarları otomatik taşınmaz.

## Panel, kişi ve doküman izinleri

**Certification → Panels & Contacts** ekranında proje, panel, ATA, rol, ad veya e-posta ile arama yapabilirsiniz. Rehber, Sertifikasyon özelliği açık etkin projelerdeki atamaları gösterir. Rehberi görmek doküman erişimi sağlamaz. Yalnızca Dashboard kullanabilen hesapların mevcut sınırları geçerlidir.

**Administration → Contact admin** altında önce projeyi seçin. Projenin organizasyon yöneticisi panel ve görevleri yönetebilir. Ortak kişi rehberini düzenlemek için ayrıca `orgs.manage_people_directory` gerekir. Superuser veya `orgs.manage_project_roles` izni olan aktif personel hesabı, kişilerle birlikte hesap bağlantılarını, izinleri ve e-posta ayarlarını yönetebilir. Proje kataloğunu yalnızca Superuser değiştirebilir.

- **People ve Responsibles** sekmelerinde bir kişiye proje, panel veya ATA görevi verin. Hesapsız kişiler de alıcı olabilir. Hesap bağlantısı açıkça seçilir. Aynı e-posta adresini kullanmak veya kişi listesini Excel ile yüklemek hesap bağlamaz.
- **Permissions** sekmesinde kullanıcı veya grup için okuma, düzenleme, ekleme, silme ve entegrasyon izinlerini ayrı ayrı seçin. Kişinin görevi, bağlı hesaba projede otomatik okuma sağlar. Son görev kaldırıldığında o projedeki kişisel Certification izinleri de kalkar. Hesap değiştirilirse aynı kural eski hesap için kişinin görevli olduğu tüm projelerde uygulanır. Grup izinleri korunur.
- **Email** sekmesinde Kime ve Bilgi rollerini, normal ve gecikmiş doküman şablonlarını proje bazında ayarlayın. Başlangıçta Kime için CVE seçilidir ve Bilgi boştur.

| İşlem | Okumaya ek olarak gereken izinler |
| --- | --- |
| Excel ile yeni doküman ekleme | Ekleme |
| Excel ile mevcut dokümanı güncelleme | Ekleme ve düzenleme |
| Issue kontrolü | Entegrasyon |
| DOORS aktarımı veya Numaratör ile numara alma | Entegrasyon ve yeni kayıtta ekleme, mevcut kayıtta düzenleme |
| E-posta taslağı hazırlama | Ek izin gerekmez |

İçe aktarma önizlemesi ve geçmişi, izin nedeniyle atlanan satırları hatalı satırlardan ayrı gösterir. İzinler önizlemeden sonra değişirse sonucu tekrar kontrol edin.

Dokümanın sağ tık menüsünden veya Action Center'daki gecikme bildiriminden e-posta hazırlayabilirsiniz. Her panelde her rol için önce ilgili ATA bölümlerindeki, sonra paneldeki, ardından projedeki ilk eşleşen düzey kullanılır. Tekrarlanan adresler bir kez gösterilir. Kime, Bilgi alanına göre önceliklidir. Taslağı varsayılan e-posta uygulamasında açın veya alanları kopyalayın. Uzun bağlantılarda metnin kesilmesini önlemek için kopyalama seçeneğini kullanın. AW Center e-posta göndermez.

## Proje yapısı

- `backend/`: Django API, iş akışları ve entegrasyonlar
- `frontend/src/`: Vue arayüzü
- `scripts/launcher/`: kurulum ve çalıştırma araçları
- `docs/`: teknik dokümantasyon

## Dokümantasyon

- [Mimari](docs/architecture.md)
- [Launcher ve çevrimdışı kurulum](docs/launcher-runtime.md)
- [Test stratejisi](docs/testing-strategy.md)
- [Windows DOORS otomasyonu](docs/doors-worker.md)

Yönetim raporları, haftalık snapshot karşılaştırması ve özel PDF indirme için [Management Reports](docs/management-reports.md) rehberini kullanın.
