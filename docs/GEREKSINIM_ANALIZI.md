# Gereksinim Analizi ve İzlenebilirlik

Kaynak: Staj komisyonu ile yapılan ders kaydı (staj sisteminin anlatıldığı oturum).
Her gereksinim için sistemde nerede karşılandığı ve hangi testle doğrulandığı aşağıdadır.

## 1. Paydaşlar

| Paydaş | İhtiyaç |
|---|---|
| Öğrenci | Başvuruyu tek yerden yapmak, eksiği hemen öğrenmek, sürecin nerede olduğunu görmek, sorusuna hızlı cevap almak |
| Staj komisyonu | Evrak kontrol yükünü azaltmak, toplu işlem yapmak, arşive bir yıl sonra da ulaşabilmek, aynı soruları tekrar tekrar cevaplamamak |
| Staj bürosu (SGK işlemleri) | Onaylı öğrencilerin listesini tek Excel'de almak |
| Danışman | Kabul edilen stajları ortak listede görüp not girmek |
| Kurum (KVKK sorumlusu) | Kişisel verinin kurum dışına çıkmaması, erişimin kayıt altında olması |

## 2. Fonksiyonel gereksinimler

| # | Gereksinim (ders kaydından) | Karşılandığı yer | Test |
|---|---|---|---|
| G1 | Öğrenci staj başvurusunu çevrimiçi yapar; başvuru formu, ücretliyse Ek-2, bilgi Excel'i yüklenir | `routers/student.py` → `/basvuru/yeni`, `workflow.submit_application` | `test_workflow::test_tam_staj_sureci` |
| G2 | YZ belgeleri kontrol eder (tarih, imza, kaşe, form sürümü, T.C., telefon… ~23-24 madde) | `services/document_checks.py` — **28 madde** | `test_document_checks` (10 hatalı varyant + taranmış belge) |
| G3 | Eksik varsa gerekçeleriyle öğrenciye geri döner | `AppStatus.YZ_DUZELTME`, rapor ekranı `partials/macros.html` | `test_eksik_evrak_duzeltme_ve_itiraz` |
| G4 | Öğrenci "imzam tam" diyerek yine de komisyona iletebilir | `/basvurularim/{id}/itiraz`, `workflow.object_to_precheck` | `test_itiraz_ile_komisyona_iletme` |
| G5 | Komisyon onaylar / reddeder, öğrenciye anında bildirim gider | `/komisyon/basvurular/{id}/karar`, `notifications.notify` | `test_tam_staj_sureci` |
| G6 | Bildirim kanalını öğrenci seçer (mail, Telegram, web; PWA olabilir) | `/profil`, `services/notifications.py`, `static/js/sw.js` | `test_workflow` (bildirim başlıkları) |
| G7 | Onaylananlar seçilip tek Excel ile tek e-postada staj bürosuna gider; e-posta adresi ayarlardan değişir | `/komisyon/staj-burosu-gonder`, `export.staj_burosu_excel`, `/komisyon/ayarlar` | `test_tam_staj_sureci` (tek e-posta + xlsx eki) |
| G8 | Komisyon ıslak imzalı onay belgesini tarayıp öğrenciye geri yükler | `/komisyon/basvurular/{id}/onay-belgesi` → `STAJDA` | `test_tam_staj_sureci` |
| G9 | Staj sonrası öğrenci defteri yükler, YZ özetler | `/basvurularim/{id}/defter`, `services/logbook.py` | `test_tam_staj_sureci` (özet, teknoloji, kopya sayfa) |
| G10 | Komisyon belirli sayfaları reddedebilir, öğrenci yeniden yükler | `/defter-karar` (`pages[]`), `DEFTER_DUZELTME` | `test_tam_staj_sureci` |
| G11 | Komisyon sicil fişini tarayıp arşive yükler; YZ sicil fişini de değerlendirir | `/komisyon/basvurular/{id}/sicil-fisi`, `services/record_sheet.py` — **15 madde**, onaylı başvuruyla karşılaştırma | `test_record_sheet` (12 hatalı varyant, taranmış fiş, gizlilik) |
| G12 | Staj onaylanınca "Aktar" ile danışman ortak Excel listesine eklenir, öğrenciye "…Danışmanınızın not girişi beklenmektedir" bildirimi gider | `/komisyon/aktar`, `export.append_to_advisor_list`, `STUDENT_MESSAGES` | `test_tam_staj_sureci` |
| G13 | Sağ altta chatbot; yalnızca staj sorularını yönerge + önceki soru-cevaplardan yanıtlar | `services/chatbot.py`, `knowledge.py`, `base.html` | `test_chatbot` |
| G14 | Tarih sorularını akademik takvim ve tatillere göre hesaplar, uydurmaz | `chatbot.calendar_facts`, `services/calendar.py` | `test_tarih_sorusu_takvimden_hesaplanir`, `test_calendar` |
| G15 | Konu dışı soruya (ör. İME sınavı) "konu dışı" der | `chatbot.ask` konu filtresi | `test_konu_disi_soru_reddedilir` |
| G16 | Cevaplanamayan soru komisyona düşer; komisyon cevaplayınca "Sorunuz cevaplanmıştır" bildirimi | `staff_answer`, `/komisyon/sorular` | `test_bilinmeyen_soru_komisyona_duser_ve_ogrenciye_bildirilir` |
| G17 | Komisyon YZ cevabını işaretlerse "Size verilen yanıt doğrudur" bildirimi | `staff_verify` | `test_dogrulama_bildirimi` |
| G18 | Çok sayıda benzer soru tek seferde yönetilir | `similar_pending`, "benzerlerine de uygula" | `test_bilinmeyen_soru…` (2 soru tek cevap) |
| G19 | Süreç infografikleri, belgeler — her şey bu siteden yürür | `/surec`, `/belgeler`, `/takvim`, `/sss`, `static/forms/` | sayfa testleri |

## 3. Fonksiyonel olmayan gereksinimler

| # | Gereksinim | Çözüm |
|---|---|---|
| N1 | **KVKK**: gerçek veri ticari yabancı YZ servislerine gönderilmemeli | Varsayılan sağlayıcı yerel; üretim için kurum içi Ollama; Claude yalnızca sahte veriyle, arayüzde uyarı + kişisel veri maskeleme. Bkz. [KVKK_VE_GUVENLIK.md](KVKK_VE_GUVENLIK.md) |
| N2 | Öngörülebilirlik: aynı belge aynı sonucu almalı | Kararlar deterministik kurallarla; YZ yalnızca algılayıcı |
| N3 | Halüsinasyon olmamalı (özellikle tarih) | Tarihler takvimden hesaplanır; onaylı SSS cevapları modele yeniden yazdırılmaz; düşük güvenli eşleşme komisyona gider |
| N4 | Bütçe (~100.000 TL) ve donanım seçenekleri | [YZ_SECENEKLERI_VE_MALIYET.md](YZ_SECENEKLERI_VE_MALIYET.md) |
| N5 | 8-10 örnek belgeyle kavram kanıtı | `samples/` + `scripts/poc_degerlendirme.py` → [POC_SONUCLARI.md](POC_SONUCLARI.md) |
| N6 | Arşiv: belge bir yıl sonra bulunabilmeli | Belgeler sürümlü saklanır (eski sürüm silinmez), başvuru detayında tüm geçmiş ve zaman çizelgesi |
| N7 | Erişilebilirlik ve mobil | Duyarlı tasarım, anlamsal HTML, klavye ile kullanım, PWA |

## 4. Durum makinesi

```mermaid
stateDiagram-v2
    [*] --> yz_duzeltme: ön kontrolde eksik
    [*] --> incelemede: ön kontrol temiz
    yz_duzeltme --> incelemede: yeniden yükleme / itiraz
    incelemede --> onaylandi: komisyon onayı
    incelemede --> duzeltme_istendi
    incelemede --> iptal: red
    duzeltme_istendi --> incelemede: yeniden yükleme
    onaylandi --> staj_burosunda: toplu Excel gönderimi
    staj_burosunda --> stajda: onaylı belge yüklendi
    stajda --> defter_incelemede: defter yüklendi
    defter_incelemede --> defter_duzeltme: sayfa reddi
    defter_duzeltme --> defter_incelemede
    defter_incelemede --> staj_onaylandi
    staj_onaylandi --> aktarildi: danışman listesine aktarım
    aktarildi --> [*]
```

## 5. Kapsam dışı / gelecek çalışma

- Öğrenci bilgi sisteminden (OBS) otomatik veri çekme ve tek oturum açma (SSO/LDAP).
- SGK işe giriş bildiriminin staj bürosu sistemine doğrudan entegrasyonu (şu an Excel + e-posta).
- Gerçek belgelerle (NDA kapsamında, kurum içinde) geniş ölçekli doğruluk ölçümü.
- Çok birimli kullanım: ders kaydında sistemin önce fakülteye, sonra üniversiteye yayılması hedeflendi. Şu an tek bölüm
  (tek yönerge, tek komisyon) varsayılır; bölüm bazında yönerge, takvim, form sürümü ve yetki ayrımı eklenmelidir.
- İşyeri değerlendirmesinin çevrim içi alınması: sicil fişi hâlâ mühürlü zarfla geliyor. İşyeri yetkilisine tek kullanımlık
  bağlantı gönderilip puanların doğrudan sisteme girilmesi, tarama ve okuma adımını tamamen kaldırır.
