# AW Center Jira arayüzü denetimi

05.12.2026 · İnceleme başlangıcındaki Git revizyonu `a241154`

## Tasarım dili

- İncelenen yüzey AW Center’daki Jira uygulaması, Integration Hub bağlantı adımı ve Jira işlerinin ECR ile Job Center üzerinden ulaşılan ekranları.
- Kaynaklar [AGENTS.md](../AGENTS.md), [uygulama tema sağlayıcısı](../frontend/src/app/App.vue), [ortak stil](../frontend/src/app/styles/main.css) ve [Web Interface Guidelines](https://raw.githubusercontent.com/vercel-labs/web-interface-guidelines/main/command.md).
- Jira, Naive UI bileşenleri ve AW Center temasını kullanır. Formlar erişilebilir ad ve klavye odağı taşır. Dar ekranlarda form eylemleri ve uzun değerler kullanılabilir kalır. Tarih sunumu İstanbul saat dilimindeki ortak biçimleyicileri kullanır.
- Sahiplik zinciri [uygulama rotaları](../frontend/src/app/router/routes.ts) üzerinden [Jira sekmeleri](../frontend/src/features/integrations/jira/pages/Jira.vue), [Integration Hub](../frontend/src/features/integrations/pages/IntegrationHub.vue), [ECR](../frontend/src/features/integrations/jira/components/EcrTask.vue) ve [Job Center iş detayına](../frontend/src/features/jobs/components/JobDetailDrawer.vue) uzanır.
- Belgelenmiş Jira’ya özgü tasarım istisnası bulunmadı.

## Öncelikli bulgular

| Sorun | Gözlenen etki | Uygulanan düzeltme |
| --- | --- | --- |
| Jira ve Documents sekmelerinde klavyeyle gezinme | Varsayılan Naive UI sekmeleri fareyle açılabiliyordu. Sekmeler ve paneller klavyeden bulunabilir rollerle sunulmuyordu. | Sekme ve panel ilişkisini, ok tuşlarını, Home ve End tuşlarını ve görünür odağı ekledik. Etkin araç ve belge alt sekmesi URL’de tutuluyor. |
| Excel üreticisinin sabit sütun oranı | 320 px’de iki düğme ayrı satırlara düşüyor ve üst başvuru alanı daralıyordu. Excel eşleştirme seçimlerinin erişilebilir adında kaynak sütun yoktu. | Başvuru alanı mobilde işlem grubunun üstüne alındı. İşlemler yan yana kaldı ve eşleştirme seçimleri Excel sütunuyla adlandırıldı. |
| ECR planını düzenledikten sonra yeniden kontrol | Plan değiştiğinde eski kontrol geçersiz sayılıyor ve paylaşılan panel yeni kontrolü engelliyordu. Kullanıcı, onay için gerekli yeni sonucu alamıyordu. | Yeniden kontrol açık kaldı. Onay, güncel plan başarıyla kontrol edilene kadar kapalı. |

Kaynak atıfları ve ek düzeltmeler

- `JiraToolTabs.vue:52` — Sekme adı, seçili durum ve panel bağlantısı.
- `SubtaskList.vue:38` — Çift tıklamaya ek olarak klavyeyle de kullanılabilen yeniden adlandırma eylemi.
- `DocumentTemplateEditor.vue:102` — Kitaplıktan ayrılırken veya düzenlemeyi iptal ederken kaydedilmemiş içerik için onay.
- `WatcherDetails.vue:64` — Alt görevi hiç olmayan kayıtlar için, kayıtlı filtre tercihinden bağımsız boş durum.
- `DccCreationPreview.vue` — Uyarı kabulü bağımsız bir onay kutusu. Uzun çıktı adı ve onay düğmesi dar ekranda okunabilir.
- `Jira.vue`, `EcrTask.vue`, `JiraDraftPreflightPanel.vue` — Naive UI uyarı bileşeni eylemleri varsayılan içerik alanında gösteriyor. Yeniden deneme, bağlantı ve öneri eylemleri bu alana taşındı.

## Bileşen ve akış kapsamı

| Giriş | Değerlendirilen öğeler ve durumlar | Tarayıcı senaryoları |
| --- | --- | --- |
| Integration Hub ve Jira girişi | Jira kartı, yapılandırma ve bağlantı durumu, PAT ve Session ID formu, doğrulama hatası, yetkili araçlara dönüş, açılış yüklemesi, proje kataloğu hatası ve yeniden deneme | `jira-connection.spec.ts`, `jira-documents.spec.ts` |
| Watcher | Masaüstü tablo, dar ekran kartları, issue ve başlık filtreleri, sayfalama, senkronizasyon ve hata/boş durumları, rol farkları, detay çekmecesi, alt görev durumları, kayıt menüsü, ekleme ve kaldırma, hatırlatma, ECR değerlendirmesi | `watcher.spec.ts` |
| Watcher ayarları | Bileşen seçenekleri, alan keşfi, çoklu alan seçimi, yükleme hatası, yeniden deneme ve tercihlerin korunması | `watcher-settings.spec.ts` |
| Meeting Minutes ve Jira taslağı | DOCX seçimi, iş durumu, taslak kapsamı ve formu, sürüm ve çakışma, hazır olma kontrolü, yayın onayı, görüşme aksiyonları, kişi ve tarih alanı | `meeting-minutes.spec.ts`, Jira taslak birim testleri |
| DCC Creator | Başvuru, anlık görüntü önizlemesi, kontroller ve uyarılar, uzun çıktı adı, onay, iş durumu, iptal ve indirme denetimleri | DCC senaryoları `subtask-generator.spec.ts` içinde |
| Subtask Generator (List) | Başvuru, alan yükleme ve iş durumu, kayıtlı listeler, yeniden adlandırma, ekleme ve kaldırma, alan seçimi, toplu ve satır bazında düzenleme, kaydetme ve yeniden deneme | `subtask-generator.spec.ts` |
| Subtask Generator (Excel) | Başvuru, alan yükleme, Excel seçme ve kaldırma, zorunlu ve desteklenmeyen alanlar, eşleştirme satırları, iş geri bildirimi | `subtask-generator.spec.ts` |
| Documents | Alt sekmeler, issue arama, eşleşme ve şablon seçimi, manuel değerler, eksik veya desteklenmeyen alanlar, önizleme ve indirme, kitaplık araması, yayıncı izinleri, kaynak yükleme ve değiştirme, arşivleme ve taslaktan ayrılma onayı | `jira-documents.spec.ts` |
| ECR publication | Dosya ve proje seçimi, inceleme kuyruğu, değişiklik özeti, onay planı, alt görev alanları ve etki önerisi, yeniden kontrol ve onay durumu, yayın ve uzlaştırma, audit geçmişi | ECR senaryoları `session.spec.ts` içinde |

Dinamik Jira alanları metin, sayı, tarih, tarih-saat, kişi, doğru/yanlış, tekli ve çoklu seçim, bağlı seçim ve desteklenmeyen alan dalları üzerinden değerlendirildi. API ve iş verileri tarayıcı testlerinde yerel fixture’larla temsil edildi. Gerçek Jira hesabı, dış bildirimler, AI servisi ve işçi tarafından üretilen dosyalar için doğrulama sınırı budur.

## Doğrulama sonucu

- Derlenmiş uygulama yerel Chrome’da test edildi. 66 Jira Playwright senaryosu geçti. Görsel senaryolar 320–1600 px aralığında açık ve koyu tema, masaüstü ve mobil yerleşim, klavye, detay çekmeceleri ve dialogları kapsadı.
- TypeScript ve Prettier kontrolleri geçti.
- Frontend CI dizisi geçti. Vitest’in ana grubunda 584 test geçti. Bu makinedeki Node 26’nın Web Storage API’sinin jsdom depolamasını gölgelemesini engellemek için test komutunda `NODE_OPTIONS=--no-experimental-webstorage` kullanıldı.
