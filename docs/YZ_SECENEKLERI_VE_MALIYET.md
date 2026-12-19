# Yapay Zekâ Seçenekleri ve Maliyet

Ders kaydında üç yol konuşuldu: **kurum içi (on-prem) sunucu**, **Türkiye'de barındırılan GPU** ve **OCR tabanlı düşük maliyetli çözüm**;
bütçe üst sınırı ~**100.000 TL**. Sistem üçünü de aynı kodla destekler: sağlayıcı yalnızca bir ayardır.

> Donanım ve hizmet fiyatları kura ve tedarikçiye göre hızla değiştiği için aşağıda TL fiyatı verilmemiştir.
> Karar öncesinde en az iki tedarikçiden güncel teklif alınmalıdır.

## Seçeneklerin karşılaştırması

| | A. Kural tabanlı + OCR | B. On-prem LLM (Ollama) | C. Türkiye'de kiralık GPU | D. Yabancı API (Claude vb.) |
|---|---|---|---|---|
| Sistemde | `AI_PROVIDER=rule` | `AI_PROVIDER=ollama` | `ollama` + `OLLAMA_URL` uzak sunucu | `AI_PROVIDER=claude` |
| Veri nerede | Sunucuda | Kurum ağında | Yurt içi veri merkezi (sözleşmeye bağlı) | Yurt dışında |
| KVKK | ✅ | ✅ | ✅ (yurt içi + veri işleyen sözleşmesi) | ❌ Gerçek veriyle kullanılmamalı |
| Bilgisayarda üretilmiş PDF | 28/28 kontrol | 28/28 (kurallar aynı) | 28/28 | 28/28 |
| Taranmış belge (imza/kaşe/alan) | Komisyona bırakır | Görsel modelle okur | Görsel modelle okur | En yüksek doğruluk |
| Chatbot | Yalnızca bilgi tabanıyla güçlü eşleşen sorular | Doğal dil yanıtı (+ korumalar) | Aynı, daha büyük model | En yüksek kalite |
| Defter özeti | Cümle seçimi (çıkarımsal) | Üretken özet | Üretken özet | En yüksek kalite |
| İlk yatırım | Yok | Sunucu + GPU | Yok | Yok |
| İşletme gideri | Yok | Elektrik, bakım | Aylık kira | Kullanım başına |

## Önerilen yol: aşamalı geçiş

1. **Hemen (bütçesiz):** `rule`. Öğrencilerin büyük çoğunluğu formu bilgisayarda doldurup PDF olarak yüklerse 28 kontrolün tamamı
   model olmadan çalışır. Bu yüzden süreç sayfasında **"formu bilgisayarda doldurun, imzalatıp kaşeletin"** yönlendirmesi var:
   metin katmanı korunduğunda alan okuma kesin olur, yalnızca imza/kaşe bölgeleri görseldir.
2. **PoC (bütçesiz):** Hocanın önerdiği gibi 8-10 **sahte** belgeyle `claude` sağlayıcısı üst sınır olarak ölçülür,
   aynı belgelerle yerel modeller karşılaştırılır (`scripts/poc_degerlendirme.py --provider ...`).
3. **Üretim:** PoC sonucuna göre B veya C. Yük düşük olduğu için (yılda birkaç yüz başvuru, dönem başlarında yoğunluk)
   tek bir GPU'lu sunucu yeterlidir; istekler kuyrukta sırayla işlenebilir.

## Donanım kademeleri (B seçeneği)

Ollama ile 4-bit nicemlenmiş (Q4) modeller için kabaca gereken GPU belleği:

| Kademe | GPU belleği | Örnek model | Ne sağlar |
|---|---|---|---|
| Giriş | GPU'suz / 8 GB | `qwen2.5:3b` | Çalışır ama **PoC'de yanlış yanıt verdi** (bkz. POC_SONUCLARI.md); yalnızca deneme için |
| Orta | 16-24 GB | `qwen2.5:14b`, `qwen2.5vl:7b` (görsel) | Türkçe soru-cevap ve defter özeti için makul; görsel modelle imza/kaşe tespiti |
| Üst | 32-48 GB | `qwen2.5:32b`, `qwen2.5vl:32b` | Taranmış formlardan alan okuma dahil daha güvenilir sonuç |
| Kurumsal | 80 GB+ | 70B sınıfı modeller | 100.000 TL bütçeyi aşması beklenir |

100.000 TL bütçeyle hedeflenmesi gereken kademe, güncel tekliflere göre **"Orta"** veya mümkünse **"Üst"** kademedir.
Hangisinin alınabileceği teklif aşamasında netleşir; sistem tarafında değişen tek şey `OLLAMA_MODEL` ayarıdır.

## Claude API (yalnızca sahte veriyle PoC) maliyet tahmini

Varsayılan model `claude-opus-5-5`: girdi **$4 / milyon token**, çıktı **$20 / milyon token**.

| İşlem | Tahmini token | Tahmini maliyet |
|---|---|---|
| 2 sayfalık başvuru formu okuma | ~4.000 girdi + ~800 çıktı | ≈ $0,03 |
| 10 sayfalık defter özeti | ~15.000 girdi + ~1.500 çıktı | ≈ $0,09 |
| Bir chatbot sorusu (4 kaynakla) | ~2.000 girdi + ~300 çıktı | ≈ $0,014 |

10 sahte belgelik bir PoC turu 1 doların altında kalır. Token sayıları belge yoğunluğuna göre değişen tahminlerdir;
kesin değer API yanıtındaki `usage` alanından okunmalıdır.

## OCR alternatifi hakkında not

Klasik OCR (ör. Tesseract) metni çıkarır ama "bu bölgede imza var mı, kaşe var mı" sorusunu tek başına cevaplamaz ve el yazısında zayıftır.
Bu projede OCR'a gerek kalmadan aynı sonuca daha ucuz bir yoldan varılır: form **dijital doldurulduğunda** metin katmanı zaten vardır;
imza ve kaşe için sabit şablon bölgelerinde görsel nesne olup olmadığına bakmak yeterlidir (`form_template.SIGNATURE_REGIONS`).
Yalnızca elle doldurulup taranan belgeler için görsel model gerekir.
