# AW Center proje bazında eksik ayarlar

Bu rapor teslim edilen 27 proje tanımına aittir. **18 proje etkin, 9 proje pasiftir.** Modüller, sıra, grup, kısa etiket, görsel ve bilinen altı DCC iş akışı seçimi JSON içindedir. Grup anahtarı ve başlığı ilgili kaydın içinde yer alır.

**Eksik** ifadesi kaynaktan doğrulanamayan değeri gösterir. **—** ilgili modülün seçilmediğini gösterir. Bu alanlar aktarımı engellemez. Etkinleştireceğiniz işlemlerin gerektirdiği değerleri proje düzenleyicisinde tamamlayın.

| Proje kodu | Durum | JIRA bileşeni ve takma adlar | DCC iş akışı | DCC etiketi ve DOCX adı | E-posta şablonu | Numaratör formatları | TC PDF |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `mmu` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `hrj` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `hsp` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `navy` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `hurkus_2_tc` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `hyeu` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `gokbey_sivil` | Etkin | Eksik | gokbey_variant_dcc | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `gokbey_sivil_mc_hems` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `gokbey_jandarma` | Etkin | Eksik | gokbey_variant_dcc | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `gokbey_jandarma_mc_tei` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `ogm_sah_10_ton_gmh` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `blok30` | Etkin | Eksik | Seçilmedi | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `blok4050` | Etkin | Eksik | Seçilmedi | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `hys` | Etkin | Eksik | flight_manuals_dcc | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `aesa` | Etkin | Eksik | Seçilmedi | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `havasoj_stc1` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `havasoj_stc2` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `bkm` | Etkin | — | — | — | — | Eksik | Ayrı yüklenir |
| `ozgur` | Pasif | Eksik | flight_manuals_dcc | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `piku` | Pasif | Eksik | Seçilmedi | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `havasoj` | Pasif | Eksik | Seçilmedi | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `gokbey` | Pasif | Eksik | gokbey_dcc | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `hurjet` | Pasif | Eksik | Seçilmedi | Eksik | Eksik | Eksik | Ayrı yüklenir |
| `hurkus` | Pasif | Eksik | hurkus_dcc | Eksik | Eksik | Eksik | — |
| `hurkus_aviyonik` | Pasif | — | — | — | — | Eksik | Ayrı yüklenir |
| `aksungur` | Pasif | — | — | — | — | Eksik | Ayrı yüklenir |
| `iha` | Pasif | — | — | — | — | Eksik | Ayrı yüklenir |

## Kuruluma özel adımlar

- Doğrulanmış kurumsal değerleri bulunmayan `jira_component`, `aliases`, `dcc_label`, `dcc_template_name`, `mail_template_name` ve `numarator_formats` dosyaya eklenmedi. Bu sayede güncellemede var olan bu değerler korunur. Boş seçimli görsel ve iş akışı gibi dosyada bulunan alanlar, onaylanan farklara göre güncellenir.
- **Document Tools → Cover Page → Kapak ayarları** bölümünde aranacak metni, eşleşen etiketi ve varsayılan etiketi birlikte girin. İlk veri satırına göre seçilen etiket Excel’den üretilen tüm kapaklara uygulanır.
- Proje rolleri, sertifikalar, gerçek DOCX dosyaları, parolalar, kişisel imza bilgileri ve bağımsız değerlendirme politikaları bu dosyayla taşınmaz. Sertifika olmayan projelerde ilgili düğme gizlidir.
- Numaratör kullanacaksanız hizmet adresini açmadan önce en az bir etkin projeye geçerli format tanımlayın.
