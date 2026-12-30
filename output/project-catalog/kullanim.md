# AW Center proje aktarımı

> **Arşiv** — Bu klasördeki v1 dosyaları ve aşağıdaki adımlar eski katalog sürümüne aittir. Sertifikasyon sürümü yalnızca v2 kataloğunu kabul eder. Yeni kurulum için [proje ayarları ve aktarım rehberini](../../docs/private-workflow-configuration.md) kullanın.

1. Dosyayı sakladığınız klasörde PowerShell ile `Get-FileHash .\aw-center-projects.v1.json -Algorithm SHA256` çalıştırın. Sonuç aşağıdaki değerle aynı olmalı.
2. Yeni kurulumda katalog boş açılır. Aktif Superuser hesabıyla **Developer → Projeler → Dosyadan içe aktar** yoluna gidin. Dashboard ile sınırlı hesaplar yönetim yapamaz.
3. **JSON dosyası seç** ile `aw-center-projects.v1.json` dosyasını açın, ardından **Önizle** düğmesine basın. İlk aktarımda 27 yeni proje görünür. Mevcut kayıtlar varsa eski ve yeni değerleri kontrol edin.
4. İstediğiniz satırları seçin. Filtre dışında kalan seçimleri de gözden geçirin. Onay düğmesindeki sayı doğruysa onaylayın. Onay 10 dakika geçerlidir. Dosya veya kayıtlar değişirse yeniden önizleyin.
5. Tümünü içe aldıysanız 18 etkin ve 9 pasif proje beklenir. Aynı dosyayı hemen tekrar önizlediğinizde 27 kayıt aynı görünür. İkinci kez kaydetmeniz gerekmez.
6. [Eksik ayarlar](eksik-ayarlar.md) raporundaki ihtiyaçları tamamlayın. Kapak etiketlerini **Document Tools → Cover Page → Kapak ayarları** bölümünde düzenleyin. Kullanıcı ve grup rollerini ayrıca atayın. Pasif bir modül veya proje yeniden açıldığında korunmuş roller tekrar geçerli olur.
7. Sonraki kurulumlar için **Tümünü dışa aktar** ile güncel proje tanımlarınızı alın. Bu dosya özel eşleştirmeler içerebilir. Erişimini sınırlayın. Veritabanı ve özel dosya yedeklerini ayrıca saklayın.

## SHA-256

`20d1a1b30230b90a50c2f43de96969c2baf82f7dd2960a8a1499862e9fb3b922`

Sürüm 1, UTF-8 JSON. Üst sınır 2 MiB ve 1.000 proje. Dosya uygulama başlatılırken okunmaz.
