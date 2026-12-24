# Mimari

## Genel bakış

```mermaid
flowchart LR
    subgraph Kullanıcılar
        O[Öğrenci<br/>tarayıcı / PWA]
        K[Staj komisyonu]
    end
    subgraph Uygulama["FastAPI uygulaması (sunucu tarafı HTML)"]
        R[routers<br/>auth · pages · student · staff · api]
        W[workflow<br/>durum makinesi]
        DC[document_checks<br/>28 kural]
        CB[chatbot]
        LB[logbook]
        CAL[calendar<br/>akademik takvim]
        AI{{ai sağlayıcı<br/>rule · ollama · claude}}
    end
    DB[(SQLite / PostgreSQL)]
    FS[(Belge deposu<br/>UUID adlı, web kökü dışında)]
    LLM[Ollama<br/>kurum içi LLM]
    OUT[SMTP · Telegram<br/>veya outbox]

    O & K --> R
    R --> W & CB
    W --> DC & LB
    DC & CB & LB --> AI
    DC & CB --> CAL
    AI -. on-prem .-> LLM
    W --> DB & FS & OUT
```

## Temel tasarım kararları

### 1. "YZ algılar, kod karar verir"

Hocanın vurguladığı iki risk — **öngörülemezlik** ve **halüsinasyon** — nedeniyle modele karar yetkisi verilmez.

```
Belge (PDF) ──► Algılama ──────────────► Yapılandırılmış veri ──► 28 kural ──► Karar
               • metin katmanı varsa:     {alanlar, imza/kaşe}        (Python)     (duzeltme / inceleme)
                 pypdf (kesin)
               • taranmışsa: görsel LLM
```

- Metin katmanlı PDF'te alanlar form şablonundaki bölge koordinatlarından okunur; imza/kaşe, ilgili bölgede bir görsel nesne olup olmadığıyla anlaşılır. Model gerekmez.
- Taranmış belgede (metin yok) alan okuma görsel modele bırakılır. Model yoksa belgeye bağlı kontroller "**komisyon kontrolü**" (belirsiz) olarak işaretlenir ve başvuru öğrenciye haksız yere geri gönderilmez.
- Kritik kontrol kalırsa öğrenciye döner; yalnızca "uyarı" kalırsa komisyona not olarak gider.

### 2. Strategy deseni ile değiştirilebilir YZ

`app/services/ai/base.py` dört işlevi tanımlar: `read_application_document`, `read_record_sheet`, `summarize_logbook`, `answer_question`.
Her sağlayıcı aynı JSON şemasını döndürür (Claude'da `output_config.format`, Ollama'da `format` alanıyla zorlanır).
`call_with_fallback` herhangi bir hata/ret durumunda kural tabanlı sağlayıcıya düşer; sistem YZ sunucusu kapalıyken de çalışır.

### 3. Chatbot karar akışı

```mermaid
flowchart TD
    Q[Soru] --> T{Staj terimi var mı<br/>veya bilgi tabanıyla<br/>güçlü örtüşme?}
    T -- hayır --> KD[Konu dışı]
    T -- evet --> D{Tarih sorusu mu?}
    D -- evet --> CAL[Takvimden hesapla<br/>deterministik]
    D -- hayır --> S{Onaylı SSS ile<br/>güçlü eşleşme?}
    S -- evet --> SSS[Komisyon cevabını<br/>aynen ver]
    S -- hayır --> M[Sağlayıcı:<br/>kaynaklarla yanıtla]
    M --> C{Kaynakla<br/>yanıtlanabilir mi?}
    C -- evet --> Y[YZ yanıtı<br/>komisyon doğrulayabilir]
    C -- hayır / çelişkili --> P[Komisyona ilet<br/>öğrenciye bildirim]
```

Güven ölçütü iki bileşenlidir: TF-IDF benzerliği **ve** IDF-ağırlıklı kapsama (sorudaki ayırt edici terimlerin kaynakta geçme oranı). Bilgi tabanında hiç geçmeyen bir terim ("teknisyen") en yüksek ağırlığı alır; böylece genel kelimelerle yakalanan yanlış eşleşmeyle cevap uydurulmaz. Türkçe için "ilk 5 harf" köklemesi kullanılır.

### 4. Akademik takvim

`data/knowledge/akademik_takvim.json` komisyon tarafından güncellenir: dönemler, sınav haftaları, staj dönemleri, resmî tatiller (yarım gün arifeler dahil).
İş günü hesabı, dönem çakışması ve "en erken başlangıç" bu dosyadan hesaplanır; aynı servis hem ön kontrolde hem chatbot'ta kullanılır.

### 5. Belge saklama

- Dosyalar UUID adla `var/uploads/` altında, web kökünün dışında saklanır (`STORAGE_BACKEND=db` ise içerik veritabanındaki `stored_files` tablosuna yazılır: Vercel gibi kalıcı diski olmayan barındırmalar için); indirme yalnızca yetki kontrolü yapan `/dosya/{id}` ile ve denetim kaydı düşülerek yapılır.
- Yeniden yüklenen belge eskisini silmez, pasif yapar (arşiv ve itiraz incelemesi için).
- Yükleme türü uzantıya değil **dosya imzasına (magic bytes)** göre doğrulanır.

## Veri modeli

```mermaid
erDiagram
    USER ||--o{ APPLICATION : "başvurur"
    APPLICATION ||--o{ DOCUMENT : "sürümlü belgeler"
    APPLICATION ||--o{ STATUS_EVENT : "zaman çizelgesi"
    BATCH ||--o{ APPLICATION : "staj bürosu gönderimi"
    USER ||--o{ NOTIFICATION : alır
    USER ||--o{ QUESTION : sorar
    KNOWLEDGE_ITEM }o--o{ QUESTION : kaynak
    USER ||--o{ AUDIT_LOG : "işlem kaydı"
```

## Teknoloji seçimi

| Katman | Seçim | Gerekçe |
|---|---|---|
| Web | FastAPI + Jinja2 (sunucu tarafı) | Tek dil (Python), YZ kütüphaneleriyle doğal uyum; JavaScript olmadan da çalışan, erişilebilir sayfalar |
| Veri | SQLAlchemy 2 + SQLite / PostgreSQL (psycopg 3) + Alembic | Yerelde kurulumsuz SQLite; canlı tanıtımda PostgreSQL (Neon). Testler ikisinde de çalışır; şema değişiklikleri göç dosyalarıyla, kayıt kaybetmeden uygulanır |
| PDF | pypdf (okuma), reportlab (üretim), pypdfium2 (görsel modele PNG) | Saf Python, sunucuya ek kurulum gerektirmez |
| Excel | openpyxl | Staj bürosu ve danışman listeleri |
| YZ | Ollama (on-prem), Anthropic SDK (demo) | Bkz. YZ seçenekleri belgesi |
| Test | pytest + TestClient | Ağsız, geçici veritabanıyla |
