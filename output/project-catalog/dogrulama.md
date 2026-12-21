# AW Center proje kataloğu doğrulaması

Denemeler ayrılmış veritabanlarında çalıştırıldı. Kurulu kullanıcı profillerine proje aktarılmadı. Kullanıcı tarafından yönetilen ortam dosyaları değiştirilmedi.

## Kurulum ve aktarım

- SQLite ve PostgreSQL 17 ile boş kurulum ve yalnız başlangıç şeması bulunan kurulum iki kez ileri taşındı. Her ikisi de sıfır projede kaldı. Eski veri adımı uygulanmış örnekte iki geçişte de 27 proje ve 27 Unknown durumu korundu.
- SQLite üzerinde eski kayıtların modülleri kendiliğinden atanmaz. Böyle bir geliştirme kopyasında modül eksikliği katalog denetimine takılabilir. Hazır dosyayı proje yönetiminden inceleyerek uygulama testinde 27 kayıt güncellendi ve bütün birincil anahtarlar korundu. Sonraki katalog denetimi geçti.
- Teslim dosyası önce bir, ardından kalan 26 proje seçilerek içe aktarıldı. 18 etkin, 9 pasif proje ve 27 Unknown durumu oluştu. Rol eklenmedi. Yeniden önizlemede 27 aynı satır görüldü. Dışa aktarılan katalog başka bir boş veritabanına aktarıldı. İki dışa aktarım bayt düzeyinde aynıydı.
- Superuser için genel katalog bir ve 27 projede dört sorguyla okundu. İki ayrı bağlantıdan eşzamanlı yazmada SQLite ve PostgreSQL bir başarı ve bir 409 çakışması döndürdü.
- Chrome ve gerçek Django oturumuyla boş katalogdan 27 proje yüklendi. Bir projenin adı arayüzden değiştirildi ve ikinci sürüm veritabanında doğrulandı.

## Otomatik denetimler

| Denetim | Sonuç |
| --- | --- |
| launcher.py check, prod --help | Başarılı |
| launcher.py test | Django 1.835 testte 13 atlama, launcher 74 testte 3 atlama, Vue 744 başarılı test |
| Çok projeli DCC ve dağıtım kontrolleri | 124 testte 1 atlama, hata yok |
| Mimari ve proje testleri | 96 testte 2 atlama, hata yok |
| Aktarım, sertifika, çevrimdışı okuma | 45 test başarılı |
| Windows araçları | Normal kullanıcıyla 1.451 testin ilk koşusunda 28 atlama ve 3 Manager hatası görüldü. Migration denetimi düzeltildi. Bu üç senaryoyu da içeren 85 testlik tekrar 3 atlama ile geçti. Tüm 1.451 test tekrar çalıştırılmadı. |
| Web ve EXE | Web ve viewer derlendi. Taklit API ile 13 web ve 6 viewer tarayıcı testi geçti. Windows EXE iki adet 2.500 belgeli örnek üzerinden sınandı. |
| Üretim benzeri Windows profili | Migration, collectstatic ve 36 varlık doğrulandı. check --deploy hata vermedi. HSTS alt alan adları ve ön yükleme için W005 ve W021 uyarıları sürdü. |
| Yayın öncesi denemeler | Temel akış ve bildirim denemesi geçti. Bildirim yalnızca bellek içi posta kutusuna gönderildi. |

## Kapsam sınırları

Gerçek kurum ağ paylaşımı, gerçek SMTP, harici entegrasyon servisleri ve Docker dağıtımı denenmedi. Kurum ayarları için [eksik alanlar raporunu](eksik-ayarlar.md) kullanın. İmzacı ve bağımsız DDF değerlendirme politikaları mevcut özel alanlarında kalır. Bu rapor canlı kurulum veya dağıtım onayı vermez.
