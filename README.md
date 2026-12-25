# Staj Yönetim Sistemi

[![Testler](https://github.com/silaispir/staj-yonetim-sistemi/actions/workflows/test.yml/badge.svg)](https://github.com/silaispir/staj-yonetim-sistemi/actions/workflows/test.yml)

Yapay zekâ destekli, KVKK'ya uygun tasarlanmış **uçtan uca staj başvuru ve takip sistemi**.
Öğrencinin başvuru formunu yüklemesinden danışmanın not girişine kadar tüm süreç tek bir siteden yürür:

> Başvuru → YZ ön kontrolü (28 madde) → Komisyon onayı → Staj bürosuna toplu Excel → Onaylı belge →
> Staj → Defter yükleme + YZ özeti → Sayfa bazında red / onay → Sicil fişi arşivi + ön kontrolü (15 madde) → Danışman listesine aktarım

Proje, staj komisyonunun ders kaydında anlattığı gereksinimlerden çıkarılmıştır. Gereksinim → uygulama eşlemesi için
[docs/GEREKSINIM_ANALIZI.md](docs/GEREKSINIM_ANALIZI.md) dosyasına bakın.

---

## Öne çıkanlar

| Özellik | Açıklama |
|---|---|
| **YZ ön kontrolü** | Başvuru formu 28 maddeye göre saniyeler içinde kontrol edilir: form sürümü, sayfa düzeni, T.C. kimlik algoritması, telefon, vergi no, tarihler, **akademik takvime göre iş günü**, imza ve kaşe varlığı, Ek-2, Excel sütunları… Eksik varsa öğrenciye gerekçeleriyle geri döner. |
| **"YZ algılar, kod karar verir"** | Model yalnızca *okur* (taranmış belgedeki alanlar, imza/kaşe var mı). Karar deterministik kurallarla verilir; aynı belge her seferinde aynı sonucu alır, tarih hesabında halüsinasyon olmaz. |
| **İtiraz hakkı** | YZ yanılırsa öğrenci "İmzam tam, komisyon baksın" diyerek başvuruyu yine de komisyona iletebilir. |
| **Komisyon paneli** | Yapılacaklar listesi, filtreli başvuru listesi, ön kontrol raporu, onay/düzeltme/red, toplu seçim. |
| **Staj bürosu entegrasyonu** | Onaylanan öğrenciler seçilip **tek Excel + tek e-posta** ile staj bürosuna gönderilir (adres Ayarlar'dan değişir). |
| **Staj defteri analizi** | Defterin özeti, kullanılan teknolojiler, kısa / kopya / tarih dışı sayfalar otomatik çıkarılır; komisyon yalnızca sorunlu sayfaları reddedebilir. |
| **Sicil fişi kontrolü** | Komisyonun tarayıp yüklediği sicil fişi arşivlenir ve **15 maddeye göre onaylı başvuruyla karşılaştırılır**: öğrenci, işyeri, tarihler, çalışılan iş günü (eksik gün), puanlar, sonuç, imza ve kaşe. İşyerinin değerlendirmesi gizlidir; öğrenci fişi ve puanları göremez. |
| **Danışman listesi** | Onaylanan stajlar ortak Excel'e "Aktar"ılır; öğrenciye *"Staj süreciniz staj komisyonu tarafından tamamlanmıştır. Danışmanınızın not girişi beklenmektedir"* bildirimi gider. |
| **Staj asistanı (chatbot)** | Sağ alttaki asistan yalnızca staj sorularını yönerge + onaylı SSS'den yanıtlar; tarih sorularını **akademik takvim ve resmî tatillerden hesaplar**; konu dışı soruları reddeder; bilemediğini uydurmaz, komisyona iletir. Komisyon cevaplayınca öğrenciye *"Sorunuz cevaplanmıştır"*, YZ cevabını doğrulayınca *"Size verilen yanıt doğrudur"* bildirimi gider. Benzer bekleyen sorular tek seferde cevaplanır. |
| **Bildirim tercihleri** | Web (her zaman), e-posta, Telegram — öğrenci seçer. PWA olarak telefona kurulabilir. |
| **Bilgi sayfaları** | Süreç adımları, belgeler ve boş formlar, takvim & iş günü hesaplayıcı, yönerge & SSS, KVKK aydınlatma metni, yapay zekânın ne yaptığını ve neyi yapmadığını anlatan sayfa (`/yapay-zeka`). |
| **Değiştirilebilir YZ** | `rule` (yerel, ücretsiz) · `ollama` (kurum içi LLM) · `claude` (yalnızca sahte veriyle demo). Komisyon ayarlarından tek tıkla değişir; hata olursa otomatik olarak kural tabanlıya düşer. |
| **Demo verisini sıfırlama** | Tanıtım kurulumunda **Komisyon › Ayarlar**'daki düğme bütün kayıtları silip demo verisini baştan kurar (sunumdan önce temiz başlangıç). Gerçek kayıt tutan kurulumda (`SEED_DEMO_DATA=false`) düğme görünmez, istek reddedilir. |

## Hızlı başlangıç

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/generate_sample_documents.py   # boş formlar, örnek belgeler, PWA simgeleri
uvicorn app.main:app --reload
```

Tarayıcıda <http://localhost:8000> adresini açın. İlk açılışta demo verisi otomatik yüklenir.

**Docker ile:**

```powershell
docker compose up --build                          # yalnızca uygulama
docker compose --profile ollama up --build         # + kurum içi LLM sunucusu
```

### Canlı tanıtım sürümü (Vercel)

<https://staj-yonetim-sistemi.vercel.app>

Bu sürüm yalnızca tanıtım içindir; **gerçek kişisel bilgi veya belge girmeyin**. Demo hesapları herkese açık olduğu için girdiğiniz kayıtları başkaları görebilir.

Kayıtlar kalıcıdır: Vercel'de kalıcı disk olmadığından veriler projeye bağlı bir PostgreSQL veritabanında (Neon, Frankfurt) tutulur; yüklenen belgeler de aynı veritabanına yazılır (`STORAGE_BACKEND=db`). Aynı anda açılan sunucu kopyaları şemayı ve demo verisini bir kez kurar (danışma kilidi). Dosya boyutu Vercel'in istek sınırı nedeniyle 4 MB'tır; staj bürosu e-postası gerçekten gönderilmez (SMTP tanımlı değil).

Kendi hesabınızda yayınlamak için:

1. Vercel projesine uzun, rastgele bir `SECRET_KEY` ortam değişkeni ekleyin.
2. Projeye bir PostgreSQL veritabanı bağlayın (ör. `vercel integration add neon`); `DATABASE_URL` kendiliğinden tanımlanır. Veritabanı bağlanmazsa uygulama geçici SQLite ile çalışır ve sitede "kayıtlar kalıcı değildir" uyarısı gösterir.
3. `vercel deploy --prod` çalıştırın.

### Demo hesapları

| Rol | E-posta | Şifre |
|---|---|---|
| Staj komisyonu | `komisyon@ornek.edu.tr` | `Komisyon123!` |
| Öğrenci (başvurusu yok, sıfırdan deneyin) | `ogrenci@ornek.edu.tr` | `Ogrenci123!` |
| Sürecin farklı aşamalarındaki 7 öğrenci | Komisyon panelinde listelenir | `Ogrenci123!` |

> Tüm demo verileri ve `samples/` klasöründeki belgeler **sahtedir**. Örnek T.C. numaraları algoritmaya uygun ama rastgele üretilmiştir.

### Denemek için öneri senaryo

1. `ogrenci@ornek.edu.tr` ile girin → **Yeni başvuru** → `samples/02_kasesiz.pdf` yükleyin → sistem "işyeri kaşesi yok" diyerek geri gönderir.
2. **Yeniden yükle** ile `samples/01_dogru_form.pdf` → başvuru komisyona geçer.
3. Komisyon hesabıyla onaylayın → **Başvurular › Onaylandı** filtresinde seçip **Staj bürosuna gönder** → `var/outbox/` altında Excel ekli e-posta oluşur.
4. Komisyon hesabıyla **Stajda** durumundaki bir başvuruyu açın → `samples/sicil_fisi_kasesiz.pdf` yükleyin → sistem fişi arşivler, puanları gösterir ve "işyeri kaşesi bulunamadı" der.
5. Sağ alttaki asistana sorun: *"5 Temmuz 2027'de başlarsam 20 iş günlük stajım ne zaman biter?"*, *"İME sınavı ne zaman?"*, *"Staj yerimde sadece teknisyen var, olur mu?"*

## Testler

```powershell
python -m pytest                         # 128 test: takvim, 28 + 15 kontrol, chatbot ve asistan değerlendirme seti, uçtan uca süreç, güvenlik, şema güncellemesi, YZ sağlayıcıları
python scripts/poc_degerlendirme.py      # örnek belgelerle başarım tablosu (PoC)
```

Testler geçici bir veritabanı kullanır, ağa çıkmaz; Claude ve Ollama sağlayıcıları sahte istemcilerle doğrulanır.
Her gönderimde (push) GitHub Actions aynı testleri ve PoC ölçümünü Python 3.11 ve 3.13 ile, ayrıca canlı kurulumdaki gibi PostgreSQL üzerinde çalıştırır.
Testleri kendi PostgreSQL sunucunuzda denemek için `TEST_DATABASE_URL` (tabloları silinir!) ve `TEST_STORAGE_BACKEND=db` verin.

## Yapay zekâ sağlayıcıları

| Sağlayıcı | Ne zaman | Not |
|---|---|---|
| `rule` (varsayılan) | Her zaman çalışır | Metin katmanlı PDF'lerde 28 kontrolün tamamı; taranmış belgede belgeye bağlı kontroller "komisyon kontrolü"ne düşer. Chatbot TF-IDF + kapsama eşiğiyle çalışır. |
| `ollama` | **Üretim için önerilen** | Veri kurumdan çıkmaz. `OLLAMA_VISION_MODEL` verilirse taranmış belgelerde alan, imza ve kaşe okunur. |
| `claude` | Yalnızca geliştirme/demo | Kişisel veri yurt dışına aktarılacağı için **gerçek öğrenci belgesiyle kullanılmamalıdır**; arayüzde uyarı gösterilir, sohbet metnindeki kişisel veriler maskelenir. Kimlik bilgisi: `ant auth login` veya `ANTHROPIC_API_KEY`. |

Seçenekler, donanım ve maliyet karşılaştırması: [docs/YZ_SECENEKLERI_VE_MALIYET.md](docs/YZ_SECENEKLERI_VE_MALIYET.md).
Gerçek modelle yapılan PoC denemesi ve bulgular: [docs/POC_SONUCLARI.md](docs/POC_SONUCLARI.md).

## Mimari (özet)

```
app/
├── main.py              FastAPI uygulaması, güvenlik başlıkları (CSP), oturum, hata sayfaları
├── models.py            Veri modeli + başvuru durum makinesi (11 durum)
├── migrations/          Veritabanı şema güncellemeleri (Alembic); açılışta kendiliğinden uygulanır
├── routers/             auth · pages (bilgi sayfaları) · student · staff (komisyon) · api (chat, dosya)
├── services/
│   ├── document_checks.py   28 maddelik ön kontrol (kurallar)
│   ├── record_sheet.py      Staj sicil fişinin 15 maddelik ön kontrolü
│   ├── document_reader.py   PDF metin/alan/imza-bölgesi okuma
│   ├── calendar.py          Akademik takvim, resmî tatil, iş günü hesabı
│   ├── workflow.py          Durum geçişleri, bildirimler, staj bürosu, aktarım
│   ├── chatbot.py           Staj asistanı (konu filtresi, takvim hesabı, komisyona eskalasyon)
│   ├── logbook.py           Staj defteri analizi ve özeti
│   └── ai/                  rule · ollama · claude sağlayıcıları (Strategy deseni + otomatik geri düşme)
├── templates/           Jinja2 sayfaları (sunucu tarafı, JavaScript'siz de çalışır)
└── static/              CSS tasarım sistemi, PWA (manifest + service worker), boş formlar
data/knowledge/          Staj yönergesi, SSS, akademik takvim (komisyon düzenler)
samples/                 PoC için doğru ve kasıtlı hatalı sahte belgeler
tests/                   pytest
```

Ayrıntılar: [docs/MIMARI.md](docs/MIMARI.md) · KVKK ve güvenlik: [docs/KVKK_VE_GUVENLIK.md](docs/KVKK_VE_GUVENLIK.md)

## Yapılandırma

Tüm ayarlar ortam değişkenleri veya `.env` dosyasıyla verilir; örnekler [.env.example](.env.example) içinde.
Staj bürosu e-posta adresi, YZ sağlayıcısı ve danışman listesi webhook'u **Komisyon › Ayarlar** sayfasından değiştirilir.
SMTP veya Telegram tanımlı değilse giden mesajlar `var/outbox/` klasörüne `.eml` / `.txt` olarak yazılır (demo için).
Bu durumda ekranlar "gönderildi" demez: staj bürosu listesi hazırlanır, postanın gitmediği açıkça yazılır ve Excel elle indirilebilir.

**Veritabanı şeması** [Alembic](https://alembic.sqlalchemy.org) ile sürümlenir. Uygulama her açılışta bekleyen güncellemeleri
uygular; mevcut kayıtlar korunur. Modele yeni sütun/tablo eklediğinizde:

```powershell
alembic revision --autogenerate -m "açıklama"   # app/migrations/versions altında göç dosyası üretir
```

## Lisans

MIT
