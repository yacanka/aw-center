# ECR sayfasına doğal bağlantı sun

Kaynak sürümü `a24115467e74fca934c9efe3ab084bfc0ca4ad05` ve yerel Jira değişiklikleri.

## Kanıt ve kapsam

Watcher masaüstü araç çubuğu ecrTask rotasını bir button tıklamasıyla açıyor. Bu davranışın sahibi frontend/src/features/integrations/jira/pages/Watcher.vue.

## Karar ve uygulama

Jira.vue içindeki özel RouterLink kalıbıyla gerçek href üret. Yetkili masaüstü kullanıcısına bağlantı olarak çizilen NButton sun. İzleyici için mevcut devre dışı düğmeyi, mobil için mevcut menüyü koru.

## Doğrulama

Yetkili kullanıcı bağlantıyı yeni sekmede açabilir. İzleyici için etkin bağlantı bulunmaz. Frontend dizininde `npx playwright test watcher.spec.ts` geçmeli.

## Sınırlar

Yetki, backend veya API değişikliği gerekecek olursa kapsamı yeniden değerlendir. Ortak tasarım belgesi güncellemesi gerekmiyor.
