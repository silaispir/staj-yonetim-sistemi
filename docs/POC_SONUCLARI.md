# Kavram Kanıtı (PoC) Sonuçları

Tüm denemeler **sahte** belgelerle yapılmıştır (`samples/`, `scripts/generate_sample_documents.py` ile üretilir).
Tekrar üretmek için:

```powershell
python scripts/poc_degerlendirme.py                     # kural tabanlı
python scripts/poc_degerlendirme.py --provider ollama   # yerel LLM (Ollama çalışıyor olmalı)
```

## 1. Başvuru formu ön kontrolü — kural tabanlı (`rule`)

| Belge | Beklenen | Sonuç | Geçti/Kaldı/Belirsiz | Kalan kontroller | Doğru |
|---|---|---|---|---|---|
| 01_dogru_form.pdf | inceleme | inceleme | 28/0/0 | — | ✅ |
| 02_kasesiz.pdf | duzeltme | duzeltme | 27/1/0 | firma_kase | ✅ |
| 03_ogrenci_imzasi_yok.pdf | duzeltme | duzeltme | 27/1/0 | ogrenci_imza | ✅ |
| 04_eski_form_surumu.pdf | duzeltme | duzeltme | 27/1/0 | form_surumu | ✅ |
| 05_yanlis_is_gunu.pdf | duzeltme | duzeltme | 27/1/0 | is_gunu | ✅ |
| 06_gecersiz_tc.pdf | duzeltme | duzeltme | 26/2/0 | tc_ayni, tc_gecerli | ✅ |
| 07_sayfa_duzeni_bozuk.pdf | duzeltme | duzeltme | 27/1/0 | sayfa_duzeni | ✅ |
| 08_taranmis_goruntu.pdf | inceleme | inceleme | 6/0/22 | — | ✅ |
| 09_eksik_firma_bilgisi.pdf | duzeltme | duzeltme | 26/2/0 | firma_adres, vergi_no | ✅ |

**Doğruluk: 9/9.** Belge başına süre ~7 ms (ilk çağrıda yazı tipi yüklemesiyle ~0,4 sn).

Yorum:
- Bilgisayarda doldurulmuş formda kural tabanlı yaklaşım yeterlidir; her hata doğru gerekçeyle yakalanır.
- `08_taranmis_goruntu.pdf` metin katmanı olmadığı için 22 kontrol "**belirsiz**" olur ve başvuru öğrenciye haksızca geri
  gönderilmez, komisyona "elle kontrol" notuyla gider. Bu belge türü görsel modelin değer kattığı tek yerdir.

## 2. Staj defteri analizi — kural tabanlı

| Örnek | Değerlendirme | Tespit |
|---|---|---|
| Normal defter (5 sayfa) | uygun | — |
| Kopya sayfalı defter | incelenmeli | "Sayfa 4: Sayfa 3 ile neredeyse aynı içerik" |
| Kısa sayfalı defter | incelenmeli | "Sayfa 5: İçerik çok kısa (3 kelime)" |

Sayfa başlığı, "Tarih/Gün" satırı ve imza alanı gibi her sayfada tekrar eden şablon satırları sayımdan ve özetten çıkarılır;
yalnızca öğrencinin yazdığı içerik değerlendirilir.

## 3. Staj sicil fişi ön kontrolü — kural tabanlı

`python scripts/poc_degerlendirme.py` çıktısının ikinci tablosu. Fiş, onaylı başvuruyla (5 Temmuz – 2 Ağustos 2027, 20 iş günü) karşılaştırılır.

| Belge | Beklenen | Sonuç | Geçti/Kaldı/Belirsiz | Kalan kontroller | Doğru |
|---|---|---|---|---|---|
| sicil_fisi_dogru.pdf | uygun | uygun | 15/0/0 | — | ✅ |
| sicil_fisi_kasesiz.pdf | eksik | eksik | 14/1/0 | firma_kase | ✅ |
| sicil_fisi_eksik_gun.pdf | eksik | eksik | 14/1/0 | calisilan_gun | ✅ |
| sicil_fisi_puan_eksik.pdf | eksik | eksik | 13/2/0 | puanlar, sonuc | ✅ |
| sicil_fisi_taranmis.pdf | incelenmeli | incelenmeli | 1/0/14 | — | ✅ |

**Doğruluk: 5/5.** Önemli sınır: gerçek sicil fişi kâğıt olarak gelir ve taranır, yani son satırdaki durum olağan durumdur.
Kural tabanlı sağlayıcı taranmış fişi okuyamaz; 14 maddeyi "komisyon kontrolü" olarak işaretler ve tahmin yürütmez.
Otomatik okuma için görsel yetenekli bir model gerekir (`OLLAMA_VISION_MODEL` veya yalnızca sahte belgeyle `claude`);
bu yol sahte bir görsel modelle test edildi (`tests/test_record_sheet.py`), gerçek modelle ve gerçek el yazısı fişlerle ölçülmedi.

## 4. Yerel LLM denemesi — Ollama `qwen2.5:3b` (geliştirme bilgisayarı)

| Soru | Model ham çıktısı | Sistemin son cevabı (korumalarla) |
|---|---|---|
| "Ücret almıyorsam Ek-2 gerekir mi?" | ❌ "Ücret almıyorsanız Ek-2 formu yüklemem gerekir…" (kaynağın **tersi**) | ✅ Komisyonun onaylı SSS cevabı aynen: "Hayır…" |
| "Staj yerimde sadece teknisyen var, kabul edilir mi?" | ❌ `on_topic: false` ama yine de yorum üretti | ✅ Komisyona iletildi |
| "İME dersinin sınavı ne zaman?" | konu dışı | ✅ Konu dışı (model çağrılmadan) |
| "5 Temmuz 2027'de başlarsam 20 iş günlük stajım ne zaman biter?" | — | ✅ Takvimden hesaplandı: 2 Ağustos 2027, 15 Temmuz tatili belirtildi |
| "Yurt dışında staj yapabilir miyim?" | ✅ Madde 14'e dayalı doğru özet | ✅ |
| Defter özeti (kopya sayfalı) | ✅ Akıcı Türkçe özet, teknolojiler doğru çıkarıldı; ~19 sn | ✅ "incelenmeli" + kopya sayfa uyarısı (kural tarafından) |

İlk çağrı modeli belleğe yüklediği için ~108 sn sürdü; sonraki sorular 5-7 sn.

### Bulgular ve alınan önlemler

1. **3B parametreli model güvenilir değil.** Kaynak metni doğru bulup anlamını tersine çevirebiliyor. Bu, hocanın
   "halüsinasyon" kaygısını doğruluyor ve donanım kademesinin en az "Orta" seçilmesi gerektiğini gösteriyor.
2. Buna karşı sisteme **model bağımsız korumalar** eklendi (testlerle güvence altında: `test_chatbot.py`):
   - Tarih soruları her zaman takvimden **deterministik** hesaplanır; modele bırakılmaz.
   - Komisyonun onayladığı bir SSS ile güçlü eşleşme varsa cevap **aynen** verilir; model yeniden yazmaz.
   - Model "konu dışı" derse yalnızca bilgi tabanında ilgili kayıt yoksa reddedilir; varsa (çelişkili çıktı) soru komisyona gider.
   - Bilgi tabanında karşılığı olmayan ayırt edici terim içeren sorular (IDF-ağırlıklı kapsama < 0,62) cevaplanmaz, komisyona gider.
3. Modelin güçlü olduğu yer **defter özeti** gibi serbest metin üretimi; burada da sayısal tespitler (kopya, kısa sayfa, tarih dışı kayıt) kurallarla yapılır.

## 5. Claude API

Kod hazır ve sahte istemciyle test edildi (`tests/test_ai_providers.py`: model adı, yapılandırılmış çıktı şeması, PDF belge bloğu,
kişisel veri maskeleme, ret yanıtı). Canlı ölçüm için kimlik bilgisi gerekir:

```powershell
ant auth login          # veya: $env:ANTHROPIC_API_KEY = "..."
python scripts/poc_degerlendirme.py --provider claude
```

Yalnızca `samples/` içindeki sahte belgelerle çalıştırılmalıdır.
