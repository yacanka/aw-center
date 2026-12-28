# Compliance Docs için proje bazlı anlık güncellemeler

**Planlandı. Uygulamaya henüz başlanmadı.**

## Hedef

Her projenin Compliance Docs ekranı ayrı bir WebSocket odası gibi çalışsın. Tek bir alan değişse bile kayıt başarıyla tamamlandığında aynı projeyi izleyen yetkili kullanıcılar değişikliği sayfayı yenilemeden görsün.

## İlk kapsam

- Proje değiştiğinde eski odadan ayrıl. Oturum sona erdiğinde veya proje erişimi kaldırıldığında bildirimleri kes.
- Oluşturma, düzenleme, silme, durum, revizyon ve kapak değişikliklerini kapsa. Excel ve DOORS içe aktarımları ile arka plan işlerinin yaptığı değişiklikleri de yansıt. Toplu işlemlerde bildirimleri birleştir.
- Yalnızca veritabanı işlemi başarıyla tamamlandıktan sonra değişikliği bildir. Güncel veriyi mevcut yetkili REST API üzerinden al. Filtreleri, sıralamayı ve sayfalamayı koru.
- Açık taslakları ezme. Aynı belge değiştiğinde kullanıcıyı uyar ve mevcut `version` kontrolünü koru. Bağlantı yeniden kurulduğunda kaçırılan değişiklikleri eşitle.

## Doğrulama

İki ayrı oturumda tek alan değişikliğinin aynı projede görünmesini ve başka projeye ulaşmamasını doğrula. Yetki iptali, geri alınan işlem, eş zamanlı düzenleme, bağlantı kesintisi ve ayrı worker üzerinden toplu güncelleme senaryolarını test et.

## Sonraki aşamalarda değerlendirilecekler

Aktif kullanıcılar, düzenleme göstergeleri, değişiklik karşılaştırması ve canlı dashboard güncellemeleri.
