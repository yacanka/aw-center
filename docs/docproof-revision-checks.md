# DocProof yayın ve revizyon kontrolü

Bir kaydın `pr_status` değeri **EDMS** ise belge yayımlanmıştır. En son yayımlanan belgenin revizyonunu söylemek için o yayının teknik dosyasındaki `issue` değerini de doğrulayabilmek gerekir.

## Önce ve sonra

Örnek belge numarası `TD-42`, AW Center’a kaydedilmiş revizyon `3` olsun. Örneklerin her biri bağımsızdır.

| DocProof yanıtı | Önceki sonuç | Yeni sonuç |
| --- | --- | --- |
| Arama tamamlandı, hiç kayıt yok | Belge bulunamadı | Belge bulunamadı. Erişim reddi veya bağlantı hatası ayrı ele alınır. |
| Tüm kayıtlar okundu. Hiçbirinde EDMS yok | Yayımlanmadı | Yayımlanmadı |
| `pr_no=7` EDMS, `issue=03`. `pr_no=8` taslak | 3 | 3. Yeni taslak yayımlanmış revizyonu değiştirmez. |
| `pr_no=7` EDMS ve `issue=09`. `pr_no=8` EDMS ve `issue=04` | 4 | 4. Yayın sırası `pr_no` ile belirlenir. En büyük sayısal `issue` seçilmez. |
| İlk sayfada taslak, ikinci sayfada `EDMS` ve `issue=05` var | İlk sayfaya bakıp yayımlanmadı diyebiliyordu | Güvenilir devam bağlantısıyla ikinci sayfa da okunur. Revizyon 5, kayıtlı 3’ten farklıdır. |
| İki kayıt bildirildi, yalnızca bir taslak geldi, devam sayfası yok | Yayımlanmadı | Sonuçlar eksik. İkinci kaydın durumu bilinmiyor. |
| İki kayıt bildirildi, yalnızca bir EDMS kaydı geldi | İlk yayının revizyonu son revizyon sayılabiliyordu | EDMS’te yayımlandı, son revizyon doğrulanamadı. İkinci kayıt daha yeni olabilir. |
| EDMS kaydı var, klasör boş veya desteklenen sayısal `issue` yok | Yayımlanmadı | EDMS’te yayımlandı, son revizyon doğrulanamadı |
| Son EDMS klasöründe hem 3 hem 5 var | İlk desteklenen revizyon seçiliyordu | EDMS’te yayımlandı, son revizyon doğrulanamadı. Klasör sırası sonucu değiştirmez. |
| Aynı proje içinde A ve B şirketlerinin `TD-42` belgeleri var | Aynı sonuç iki şirkete de uygulanabiliyordu | Kapsamlı manuel ve takip kontrolleri karşılaştırmayı durdurur. Şirketler arası revizyon paylaşılmaz. |

## Kişisel takipteki etkisi

Önceden kayıtlı revizyon 3, son doğrulanmış yayın 5 ise eksik yanıtın ardından son doğrulanmış değer 5 olarak kalır. Kontrol zamanı ileri alınmaz. Yeni bir fark kaydı üretilmez. Önceden doğrulanmış farka dayanan uyarı korunabilir. Manuel kontrol en son denemenin sonucunu gösterir. Sonraki tam kontrol yayımlanan revizyonu yeniden doğrular.

Belgeler için proje, sağlayıcı ve numara kapsamı korunur. Aynı projede takibe alınmayan belgeler de şirket çakışması denetimine katılır. Boş şirket ve bilinen şirket farklı değerlerdir. DocProof sorgusu ilk `/` öncesini kullandığından `TD-42/A` ve `TD-42/B` bu denetimde aynı numaradır. Teamcenter tam numarayı kullanır. Tek bir şirketle ilişkilendirilebilen bir belge için uzak sistemde şirket doğrulandığı varsayılmaz. Ortak kapak kendi proje kimliğini korur.

Şirket eşleştirmesini tamamlamak için her sağlayıcıdaki güvenilir yayımlayan şirket kimliği ve yerelde karşılık geldiği alan gerekir. Benzer adlar ve dosya adları kimlik olarak kullanılmaz. Proje seçilmeden yapılan bağımsız araç sorgusu yerel belgeye sonuç yazmaz.

## Bağlayıcı sözleşmesi

1. `search_documents`, mevcut `GET /realtime-queries/dprf_search_proof_readin` sorgusuna `inline=true` ve `input_document_number` ile gider. Arama doküman numarasına özeldir. Genel DQL çalıştırmaz.
2. Aramada `total` ile alınan kayıt sayısı karşılaştırılır. Klasör yanıtlarında toplam varsa aynı kontrol yapılır. Yalnız aynı servis yoluna ait, filtreleri değiştirmeyen ve bir sonraki sayfayı açıkça belirten `rel=next` bağlantısının sayfa parametreleri yeniden kullanılır. Bağlantıdaki adres doğrudan çağrılmaz. Toplam değişirse, aramada kimlik yinelenirse veya devam güvenilir değilse sonuç doğrulanamaz. [OpenText sayfalama sözleşmesi](https://opentext.github.io/d2sv-sdk/25.4.0/dctm-rest/com/emc/documentum/rest/paging/PageUri.html) sayfa numaralandırmasını ve sabit sayfa boyutunu açıklar.
3. Rutin kontrol tam sonuçtaki EDMS kayıtlarını ayırır ve en yüksek `pr_no` değerinin klasörünü okur. `get_document_details`, mevcut `GET /folders/dprf_proof_reading/{id}/objects` yolundan satır içi üst veriyi alır. `dprf_technical_document` ve `dprf_cdcp_document` tiplerindeki sayısal değerler kullanılır. `03` API’de 3 olarak kalır.
4. `get_revision_history` ihtiyaç halinde EDMS kayıtlarını yayın sırasıyla okur. Normal kontrol tüm klasörleri indirmez. `get_workflow_status` en yeni inceleme kaydının `pr_status` değerini döndürür. En yeni inceleme taslakken eski yayımlanmış bir revizyon bulunabilir.
5. Koleksiyon başına 20 sayfa ve 5.000 giriş, geçmiş için 20 yayımlanmış klasör sınırı vardır. Yeni HTTP çağrıları 30 saniyelik ortak süre bütçesiyle başlatılır. Sınır aşımında kırpılmış bir geçmiş döndürülmez.

Başarılı manuel sorgunun yanıtı önceki gibi sayıdır. `DOCPROOF_INCOMPLETE_RESULTS`, `DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE` ve `AMBIGUOUS_COMPANY` durumlarında otomatik ikinci bir DocProof denemesi yapılmaz. Oturum reddi ve erişim reddi kendi hata kodlarını korur.

## Kuruma özgü alanların doğrulanması

Yetkili olduğunuz bir belgeyi açın. Tarayıcının geliştirici araçlarında **Ağ → Fetch/XHR** bölümünden ilgili okuma isteğini seçin. Yalnız HTTP yöntemi, sunucu adı çıkarılmış yol, parametre adları ve anonimleştirilmiş yanıt yapısı gereklidir. Örneğin aşağıdaki kurgusal kayıtlar yalnızca mevcut alanları gösterir.

```json
{
  "total": 2,
  "entries": [
    {"content": {"properties": {"pr_status": "EDMS", "pr_no": 7, "id": "sample-7"}}},
    {"content": {"properties": {"pr_status": "DRAFT", "pr_no": 8, "id": "sample-8"}}}
  ]
}
```

Alan adları ve veri tipleri korunsun. Gerçek kullanıcı, kurum, belge numarası, dosya içeriği, iç ağ adresi, yetki başlığı, çerez, imzalı bağlantı, ham HAR ve cURL komutu paylaşılmamalıdır. Yazma akışları için servis tanımı veya anonimleştirilmiş test örneği kullanın. Şema çıkarmak amacıyla belge yüklemek veya onaya göndermek gerekmez.

Yayımlanma tarihi, bekleyen onaylayanlar, onay geçmişi, belge indirme, yükleme ve onaya gönderme için kuruma ait sözleşme doğrulanana kadar çağrı yapılmaz. Sıradan Documentum kaynak adlarından kuruma ait xCP uçları türetilmez.
