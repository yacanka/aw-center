import type { ErrorFeedback } from './apiError.ts'

type Copy = readonly [detail: string, hint: string]
const signIn: Copy = ['AW Center oturumunuz sona erdi.', 'Devam etmek için yeniden giriş yapın.']
const forbidden: Copy = [
  'Bu işlem için yetkiniz yok.',
  'Doğru projeyi seçtiğinizi kontrol edin. Gerekirse proje yöneticisinden erişim isteyin.'
]
const changed: Copy = [
  'Kayıt siz düzenlerken değişti.',
  'Güncel sürümü açıp değişikliklerinizi karşılaştırın.'
]
const incomplete: Copy = [
  'İşlemin sonucu doğrulanamadı.',
  'Tekrar göndermeden önce mevcut kaydı kontrol edin.'
]
const jira: Copy = [
  'JIRA bağlantınızın süresi doldu.',
  'Devam etmek için JIRA’ya yeniden bağlanın.'
]
const missing: Copy = [
  'Kayıt bulunamadı veya artık erişilemiyor.',
  'Listeyi yenileyin ve kaydı tekrar açın.'
]
const invalid: Copy = [
  'Bazı bilgiler eksik veya geçersiz.',
  'İşaretli alanları kontrol edip düzeltin.'
]
const upload: Copy = ['Dosya okunamadı.', 'Dosya biçimini kontrol edin ve geçerli bir kopya seçin.']
const timeout: Copy = [
  'Yanıt zamanında alınamadı.',
  'Tekrar göndermeden önce işlem sonucunu kontrol edin.'
]
const invitation: Copy = [
  'Davet bağlantısı geçersiz veya süresi dolmuş.',
  'Yöneticinizden yeni bir davet isteyin.'
]
const preview: Copy = [
  'Önizleme artık geçerli değil.',
  'Yeni önizlemeyi inceleyip değişiklikleri tekrar onaylayın.'
]
const rateLimit: Copy = ['Çok sık istek gönderildi.', 'Bir süre bekleyip tekrar deneyin.']
const source: Copy = [
  'Kaydedilmiş dosya kullanılamıyor.',
  'Mevcut işi ve tamamlanan adımları kontrol edin. Gerekirse özgün dosyayı yeniden seçin.'
]
const codes: Record<string, Copy> = {
  AUTHENTICATION_FAILED: ['Giriş yapılamadı.', 'Kullanıcı adınızı ve parolanızı kontrol edin.'],
  NOT_AUTHENTICATED: signIn,
  PERMISSION_DENIED: forbidden,
  FORBIDDEN: forbidden,
  NOT_FOUND: missing,
  VALIDATION_ERROR: invalid,
  PARSE_ERROR: invalid,
  THROTTLED: rateLimit,
  UNSUPPORTED_MEDIA_TYPE: upload,
  INVITATION_INVALID: invitation,
  INVITATION_EXPIRED: invitation,
  INVITATION_REVOKED: invitation,
  INVITATION_USED: ['Bu davet daha önce kullanılmış.', 'Oluşturduğunuz hesapla giriş yapın.'],
  INVITATION_SESSION_ACTIVE: ['Zaten oturum açtınız.', 'Daveti kabul etmek için önce çıkış yapın.'],
  JIRA_SESSION_INVALID: jira,
  JIRA_RECONNECT_REQUIRED: jira,
  DCC_SESSION_INVALID: jira,
  JIRA_SESSION_REQUIRED: ['JIRA bağlantısı gerekiyor.', 'Devam etmek için JIRA’ya bağlanın.'],
  JIRA_SAVED_TOKEN_INVALID: [
    'Kayıtlı JIRA bağlantısı geçersiz.',
    'Yeni kişisel erişim anahtarınızla yeniden bağlanın.'
  ],
  JIRA_RESOURCE_NOT_FOUND: [
    'JIRA kaydı bulunamadı.',
    'Görev anahtarını ve bağlı hesabın erişimini kontrol edin.'
  ],
  JIRA_SUBTASK_MARKER_LOOKUP_FAILED: [
    'Önceki alt görevler doğrulanamadı.',
    'JIRA’ya yeniden bağlanıp önceki işleme devam edin.'
  ],
  JIRA_SUBTASK_CREATE_REJECTED: [
    'JIRA alt görevi kabul etmedi.',
    'Tamamlanan görevleri kontrol edip yalnızca eksik olanları düzeltin.'
  ],
  JIRA_SUBTASK_FIELDS_UNAVAILABLE: [
    'Alt görev alanları alınamadı.',
    'Ana görevi ve proje erişimini kontrol edip alanları yenileyin.'
  ],
  JIRA_WORKBOOK_ROWS_INVALID: [
    'Bazı satırlar düzeltme gerektiriyor.',
    'İşaretli hücreleri düzeltin ve dosyayı yeniden seçin.'
  ],
  JIRA_SUBTASK_SUMMARY_UNAVAILABLE: [
    'JIRA’da Summary alanı kullanılamıyor.',
    'JIRA yöneticisinden Summary alanını etkinleştirmesini isteyin ve alanları yenileyin.'
  ],
  MEETING_MINUTES_INVALID: [
    'Toplantı tutanağı okunamadı.',
    'Word şablonunu ve eylem tablosundaki dört sütunu kontrol edip düzeltilmiş dosyayı seçin.'
  ],
  JIRA_DRAFT_PREFLIGHT_BLOCKED: [
    'Taslak yayıma hazır değil.',
    'Taslakta belirtilen eksikleri giderip yayım kontrolünü tekrar çalıştırın.'
  ],
  JOB_FAILED: [
    'İş tamamlanamadı.',
    'Yeniden başlatmadan önce İş Merkezi’nde tamamlanan adımları kontrol edin.'
  ],
  DCC_PREVIEW_EXPIRED: preview,
  DCC_PREVIEW_SUPERSEDED: preview,
  DCC_COMPDOC_SOURCE_CHANGED: preview,
  DCC_PROJECT_CHANGED: preview,
  DCC_PREVIEW_NOT_FOUND: preview,
  DCC_SNAPSHOT_INVALID: preview,
  DCC_READINESS_ACK_REQUIRED: [
    'Önizleme onay bekliyor.',
    'Belgeyi oluşturmadan önce uyarıları inceleyin ve onaylayın.'
  ],
  DCC_READINESS_ACK_INVALID: preview,
  DCC_TEMPLATE_UNAVAILABLE: [
    'Belge şablonu bulunamadı.',
    'Proje yöneticinizden şablonu kontrol etmesini isteyin.'
  ],
  INTEGRATION_CONNECTION_REQUIRED: ['Bağlantı gerekiyor.', 'İlgili hizmete yeniden bağlanın.'],
  TEAMCENTER_AUTH_FAILED: ['Teamcenter oturumunuz sona erdi.', 'Teamcenter’a yeniden bağlanın.'],
  TEAMCENTER_RESPONSE_TOO_LARGE: [
    'Arama çok fazla sonuç döndürdü.',
    'Parça veya revizyon girerek aramayı daraltın.'
  ],
  DOCPROOF_NOT_FOUND: ['DocProof belgesi bulunamadı.', 'Belge numarasını kontrol edin.'],
  DOCPROOF_UNPUBLISHED: ['Belge henüz yayımlanmadı.', 'Yayımlandıktan sonra tekrar kontrol edin.'],
  DOCPROOF_INCOMPLETE_RESULTS: ['DocProof sonuçları eksik.', 'Daha sonra tekrar kontrol edin.'],
  DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE: [
    'Belge EDMS’te yayımlandı.',
    'Son revizyonu DocProof üzerinden kontrol edin.'
  ],
  AMBIGUOUS_COMPANY: [
    'Belge numarası birden fazla şirkete ait.',
    'Yayımlayan şirketi ve belge numarasını kontrol edin.'
  ],
  DOORS_CLIENT_NOT_RUNNING: ['DOORS açık değil.', 'DOORS’u başlatın ve bağlantıyı kontrol edin.'],
  DOORS_WORKER_UNAVAILABLE: [
    'DOORS worker kullanılamıyor.',
    'Windows üzerindeki DOORS worker bağlantısını kontrol edin.'
  ],
  COMPDOC_DOORS_PATH_LOCKED: [
    'Modül yolu yönetici tarafından sabitlendi.',
    'Aktarımı yeniden açıp projenin varsayılan DOORS modülünü kullanın.'
  ],
  COMPDOC_DOORS_TARGET_OPEN: [
    'Hedef modül DOORS’ta açık.',
    'Modülü kaydedip kapatın ve yeni bir önizleme oluşturun.'
  ],
  COMPDOC_DOORS_PREVIEW_STALE: preview,
  COMPDOC_DOORS_MATCH_INVALID: [
    'Nesne eşlemesi geçersiz.',
    'Önizlemede her kayıt için farklı bir nesne seçin.'
  ],
  PANEL_IN_USE: ['Bu panel hâlâ kullanılıyor.', 'Silmeden önce bağlı kayıtları inceleyin.'],
  PANEL_CHAPTER_IN_USE: [
    'Bu ATA bölümü hâlâ kullanılıyor.',
    'Bağlı belgeleri, sorumluları ve açık numara taleplerini inceleyin.'
  ],
  NUMARATOR_OPEN_ALLOCATIONS: [
    'Açık numara talepleri var.',
    'Bağlantıyı değiştirmeden önce açık talepleri kontrol edin.'
  ],
  DASHBOARD_TEMPLATE_UNAVAILABLE: [
    'Dashboard HTML şablonu kullanılamıyor.',
    'Yöneticinizden AW Center arayüzünü yeniden derleyip HTML şablonunu doğrulamasını isteyin.'
  ],
  COVER_TEMPLATE_UNAVAILABLE: [
    'Projenin kapak şablonu kullanılamadı.',
    'Yöneticinizden Proje özellikleri → Sertifikasyon altındaki Word şablonunu kontrol etmesini isteyin.'
  ],
  COVER_PAGE_INCOMPLETE: [
    'Kapak numarası veya revizyonu eksik.',
    'Kapak sayfası oluşturmadan önce iki alanı da doldurup belgeyi kaydedin.'
  ],
  COVER_PAGE_ROWS_EMPTY: [
    'Kapak oluşturulabilecek satır yok.',
    'Belge numarası ve revizyon alanlarını kontrol edip düzeltilmiş dosyayı seçin.'
  ],
  IMPORT_ROW_LIMIT: [
    'Aktarılabilecek kayıt sayısı aşıldı.',
    'Veriyi daha küçük gruplar halinde aktarın.'
  ],
  RECONCILIATION_REQUIRED: incomplete,
  JOB_TIMEOUT: timeout,
  JOB_INPUT_MISSING: source,
  JOB_INPUT_CORRUPT: source,
  JOB_LEASE_EXPIRED: [
    'İşin ilerleme bilgisi kesildi.',
    'Yeni bir işlem başlatmadan önce son durumu kontrol edin.'
  ],
  JOB_OUTPUT_MISSING: [
    'İndirilecek dosya artık yok.',
    'İş Merkezi’nde güncel sonucu kontrol edin.'
  ],
  JOB_OUTPUT_TOO_LARGE: [
    'Çıktı boyut sınırını aşıyor.',
    'Daha küçük bir çıktı için ayarları değiştirin.'
  ],
  COMPARE_MATCHING_REQUIRED: [
    'Bazı tablolar eşleştirilemedi.',
    'Eski ve yeni tablolardaki eşleşmeleri inceleyin.'
  ],
  COMPARE_INSPECTION_REQUIRED: [
    'Tabloların tekrar incelenmesi gerekiyor.',
    'Güncel dosyalarla tabloları inceleyin.'
  ],
  COMPARE_TEXT_UNAVAILABLE: [
    'Belgede okunabilir metin bulunamadı.',
    'Metni seçilebilen bir kopya kullanın.'
  ],
  COMPARE_WORD_INVALID: upload,
  PDF_INVALID: upload,
  PDF_ENCRYPTED: ['PDF şifreli.', 'Okuma yetkiniz olan şifresiz bir kopya seçin.'],
  PDF_SPLIT_PARAMETERS_INVALID: [
    'Bölme değerini kontrol edin.',
    'Pozitif tam sayı girin. En fazla 1.000 parça oluşturabilirsiniz.'
  ],
  DDF_IMPORT_INVALID: [
    'DDF tablosu okunamadı.',
    'Başlıkları ve tabloyu kontrol edip düzeltilmiş DOCX dosyasını seçin.'
  ],
  DDF_ASSESSMENT_CONFLICT: [
    'Yorumlar değişti.',
    'Güncel yorumları inceleyin ve seçiminizi kontrol edin.'
  ],
  OUTLOOK_ATTACHMENT_INTEGRITY_FAILED: [
    'Ek doğrulanamadı.',
    'Özgün MSG dosyasını yeniden açıp eki tekrar seçin.'
  ],
  MEDIA_CONVERSION_FAILED: ['Dönüştürme tamamlanamadı.', 'Kaynakla uyumlu bir çıkış biçimi seçin.'],
  PRESENTATION_JOB_ACTIVE: [
    'Dönüştürme devam ediyor.',
    'İş Merkezi’nden mevcut dönüştürmeyi açın.'
  ],
  PRESENTATION_JOB_REPLACED: [
    'Daha yeni bir dönüştürme var.',
    'Listeyi yenileyip güncel işi açın.'
  ],
  SLIDE_THUMB_MISSING: ['Küçük görsel bulunamadı.', 'Slaydın tam boyutunu açın.'],
  REPORT_CAPTURE_CONFLICT: [
    'Rapor daha önce kaydedilmiş olabilir.',
    'Kayıtlı raporları kontrol edin.'
  ],
  AI_UNAVAILABLE: [
    'Asistan şu anda yanıt veremiyor.',
    'Bağlantı geri geldiğinde son mesajınızı tekrar gönderebilirsiniz.'
  ],
  ERR_NETWORK: [
    'AW Center’a ulaşılamadı.',
    'Ağ bağlantınızı ve son işleminizin sonucunu kontrol edin.'
  ],
  ETIMEDOUT: timeout,
  ECONNABORTED: timeout
}
const statuses: Record<number, Copy> = {
  400: invalid,
  401: signIn,
  403: forbidden,
  404: missing,
  408: timeout,
  409: changed,
  413: ['Dosya boyut sınırını aşıyor.', 'Daha küçük bir dosya seçin veya veriyi bölün.'],
  415: upload,
  422: invalid,
  429: rateLimit,
  500: incomplete,
  502: incomplete,
  503: [
    'Hizmete geçici olarak ulaşılamıyor.',
    'Bağlantı geri geldiğinde tekrar göndermeden önce son işleminizi kontrol edin.'
  ],
  504: timeout
}

/** Translate only stable identifiers. Never translate or display the upstream body. */
export function turkishFeedback(code: string, status?: number, reason?: string): ErrorFeedback {
  if (reason === 'csrf')
    return {
      detail: 'Form mevcut oturumla doğrulanamadı.',
      hint: 'Girdilerinizi koruyup sayfayı yenileyin ve oturumunuzu kontrol edin.'
    }
  if (reason === 'reset_link')
    return {
      detail: 'Parola yenileme bağlantısı geçersiz veya süresi dolmuş.',
      hint: 'Giriş ekranından yeni bir bağlantı isteyin.'
    }
  if (code === 'ERR_CANCELED' || code === 'REQUEST_CANCELLED') return 'İstek iptal edildi.'
  const [detail, hint] = Object.hasOwn(codes, code) ? codes[code] : fallback(code, status)
  return { detail, hint }
}

function fallback(code: string, status?: number): Copy {
  if (code.endsWith('VERSION_CONFLICT')) return changed
  if (/_(ACCESS_DENIED|FORBIDDEN|PERMISSION|WRITE_DENIED)$/.test(code)) return forbidden
  if (/_(PREVIEW_EXPIRED|PREVIEW_STALE)$/.test(code)) return preview
  if (/^(FILE_|UPLOAD_)|_(FILE_INVALID|WORKBOOK_INVALID)$/.test(code)) return upload
  if (code.endsWith('_NOT_CONFIGURED'))
    return [
      'Hizmet yapılandırılmamış.',
      'Yöneticinizden bağlantı ayarlarını kontrol etmesini isteyin.'
    ]
  if (code.endsWith('_TIMEOUT')) return timeout
  if (code.startsWith('DOORS_'))
    return [
      'DOORS işlemi tamamlanamadı.',
      'İstemciyi ve hedef modülü kontrol edin. Yeniden göndermeden önce sonucu doğrulayın.'
    ]
  if (status && Object.hasOwn(statuses, status)) return statuses[status]
  return incomplete
}
