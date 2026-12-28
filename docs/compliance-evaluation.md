# Sertifikasyon ekranı ve kişisel takip değerlendirmesi

## [#180](https://github.com/yacanka/aw-center/issues/180) · Sertifikasyon prototipi

Ekli HTML’deki iş akışlarını AW Center’ın proje kapsamı, veri kaynakları ve erişim kurallarıyla karşılaştırdım. Önerim, önce mevcut kayıtlardan üretilebilen panel güncelliğini eklemek. Toplantı ve aktivite takibi için önce veri sahiplerini ve kaynaklarını belirlemek gerekiyor.

| Prototipteki işlev | AW Center’daki karşılığı ve öneri |
| --- | --- |
| Yönetici özeti, panel ve ATA kırılımı, sunum | Mevcut [Dashboard](compliance-dashboard.md) bunları web ve salt okunur Viewer’da sağlıyor. Ortak hesapları ve seçili kapsamı koruyun. |
| Panel ve konu bazında son güncelleme | İlk adımda panel başına son belge değişikliğini, veri bulunmadığında “Kayıt yok” ifadesini ve ilgili belgeye geçişi gösterin. Raporun üretim zamanı ile belge değişim zamanını ayırın. |
| Yaklaşan testler, bekleyen prosedürler ve geçmiş aktiviteler | Test tarihi, prosedür bağı ve sorumlusu için doğrulanmış bir kaynak gerekir. Doküman hedef tarihini test tarihi olarak yorumlamak yanlış uyarı üretir. |
| Açık konular, işlem maddeleri, CRI ve toplantı tutanakları | Hangi kayıtların JIRA’da tutulduğunu belirleyin. Kimlik, durum ve sahiplik eşleşmesi doğrulanmadan ikinci bir kayıt listesi oluşturmayın. Word ayrıştırmasında her öneriyi kaydetmeden önce kaynakla karşılaştırın. |

Prototip proje ayrımlarını ve bazı kuralları tarayıcı kodunda tutuyor, harici betikler yüklüyor ve bazı görünümleri istemcide denetliyor. AW Center’da proje kataloğu veritabanında kalmalı. Erişim her istekte sunucuda denetlenmeli. Raporun çevrimdışı sürümü yalnızca izinli SQLite verisini okumalı. Ek dosyadaki veriler ve betikler ürüne alınmadı.

## [#183](https://github.com/yacanka/aw-center/issues/183) · Tracking & Alerts

Bugün **Follow** ile takip edilen belgenin revizyon farkları ve gecikmeleri Action Center’da görünür. Uygulama açıkken belge ve kapak kontrolleri 30 dakikada bir çalışır.

1. İlk seçenek olarak belge revizyonu, kapak revizyonu ve gecikme bildirimlerini ayrı ayrı açıp kapatmayı öneriyorum. Mevcut takiplerde üçü de açık başlamalı.
2. İsteğe bağlı hatırlatmalar, geçerli hedef tarihten 1, 3 veya 7 gün önce gösterilebilir. Revize tarih varsa o tarih esas alınmalı. Tarihi olmayan kayıt için hatırlatma üretilmemeli.
3. Belge bazında belirli bir güne kadar erteleme, geçici gürültüyü azaltabilir. Süre dolduğunda yalnızca devam eden durumlar gösterilmeli.

Tercihler kullanıcı ve belge kapsamında saklanmalı. Proje erişimi kaldırıldığında uyarı görünmemeli. Aynı revizyon veya tarih için tekrar bildirim üretilmemeli. Kullanıcı başına sorgu sıklığı ve otomatik e-posta bu aşamada ek yük ve gizlilik riski doğurur. Bunlar değerlendirme önerileridir. Mevcut takip davranışı değişmedi.
