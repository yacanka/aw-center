# Alt görev oluşturma eylemini açıkça adlandır

Kaynak sürümü `a24115467e74fca934c9efe3ab084bfc0ca4ad05` ve yerel Jira değişiklikleri.

## Kanıt ve kapsam

List ve Excel görünümlerindeki Generate düğmesi bir Jira oluşturma işi başlatıyor. Bu davranışın sahibi frontend/src/features/integrations/jira/pages/SubtaskGenerator.vue ve ExcelSubtaskGenerator.vue.

## Karar ve uygulama

İki mevcut NButton etiketini Create subtasks olarak değiştir. Mevcut yüklenme, etkinlik ve gönderim koşullarını koru.

## Doğrulama

Masaüstü ve telefonda düğme bulunur. List ve Excel fixture’ları aynı iş isteğini üretir. Frontend dizininde `npx playwright test subtask-generator.spec.ts` geçmeli.

## Sınırlar

Yetki, backend veya API değişikliği gerekecek olursa kapsamı yeniden değerlendir. Ortak tasarım belgesi güncellemesi gerekmiyor.
