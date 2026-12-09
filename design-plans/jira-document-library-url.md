# Şablon kütüphanesini adresle aç

Kaynak sürümü `a24115467e74fca934c9efe3ab084bfc0ca4ad05` ve yerel Jira değişiklikleri.

## Kanıt ve kapsam

Documents alt görünümü yerel ref ile seçiliyor. Yenileyince seçim kayboluyor. Bu davranışın sahibi frontend/src/features/integrations/jira/pages/Jira.vue.

## Karar ve uygulama

Excel alt görünümündeki jira_tab kalıbını uygula. templateLibrary değerini Documents grubuna bağla. Mevcut documents ve document_job adresleri belge üretimine açılır. Yayıncı için örnek kaydı yalnız bellekte taşı.

## Doğrulama

Doğrudan açılış ve yenilemede kütüphane seçili kalır. Generate document ve örnek kayıttan yeni şablon akışları çalışır. Frontend dizininde `npx playwright test jira-documents.spec.ts` geçmeli.

## Sınırlar

Yetki, backend veya API değişikliği gerekecek olursa kapsamı yeniden değerlendir. Ortak tasarım belgesi güncellemesi gerekmiyor.
