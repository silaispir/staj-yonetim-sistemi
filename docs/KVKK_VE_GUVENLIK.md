# KVKK ve Güvenlik

> Bu belge teknik önlemleri özetler; hukuki görüş yerine geçmez. Üretime geçmeden önce kurumun KVKK irtibat kişisi ve
> bilgi işlem birimiyle birlikte gözden geçirilmelidir.

## İşlenen kişisel veriler

| Veri | Amaç | Nerede |
|---|---|---|
| Ad soyad, öğrenci no, e-posta, telefon | Başvuru, iletişim, bildirim | Veritabanı |
| T.C. kimlik no | SGK işe giriş bildirimi (staj bürosu) | Veritabanı; komisyon ekranında maskeli (`626•••••964`) |
| Başvuru formu, Ek-2, defter, sicil fişi | Staj sürecinin yürütülmesi ve arşiv | Belge deposu (web kökü dışında) |
| Sohbet soruları | Soru-cevap hizmeti | Veritabanı |

## Yurt dışına aktarım ve YZ servisleri

Ders kaydında da belirtildiği gibi, öğrenci belgelerinin yabancı ticari YZ servislerine gönderilmesi KVKK açısından
yurt dışına veri aktarımı sayılır ve ek hukuki koşullar gerektirir. Bu nedenle:

1. **Varsayılan sağlayıcı `rule`** — hiçbir veri sunucudan çıkmaz.
2. **Üretim için `ollama`** — model kurumun kendi sunucusunda çalışır; veri kurum ağında kalır.
3. **`claude` yalnızca geliştirme/demo** içindir; yalnızca `samples/` gibi sahte belgelerle kullanılmalıdır.
   Bu sağlayıcı seçiliyken her sayfada uyarı bandı görünür ve sohbet metnindeki T.C. no, telefon, e-posta, IBAN
   `mask_pii` ile maskelenerek gönderilir. Belge içerikleri ise doğası gereği kişisel veri içerir; bu yüzden üretimde kapalı tutulmalıdır.

## Uygulanan teknik önlemler

| Önlem | Uygulama |
|---|---|
| Açık rıza / aydınlatma | Kayıtta KVKK onay kutusu zorunlu; `/kvkk` aydınlatma metni |
| Şifre saklama | PBKDF2-SHA256, 600.000 tur, kullanıcıya özel tuz |
| Oturum | İmzalı çerez, `HttpOnly`, `SameSite=Lax`, üretimde `Secure`; girişte oturum yenilenir (session fixation önlemi) |
| CSRF | Tüm POST isteklerinde form alanı veya `X-CSRF-Token` başlığı ile belirteç doğrulaması |
| XSS | Jinja2 otomatik kaçış; **CSP** `script-src 'self'; style-src 'self'` (satır içi betik/stil yok) |
| Güvenlik başlıkları | `X-Content-Type-Options`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy` |
| Yetkilendirme | Rol tabanlı (öğrenci / komisyon); öğrenci yalnızca kendi başvuru ve belgelerini görür (başkasınınkine 404); **sicil fişini** (işyerinin gizli değerlendirmesi) yalnızca komisyon açabilir |
| Dosya yükleme | Boyut sınırı, uzantı + **dosya imzası** doğrulaması, UUID adlandırma, yol geçişi (path traversal) koruması |
| Denetim kaydı | Giriş, belge indirme, karar, gönderim, ayar değişikliği gibi işlemler `AuditLog`'a yazılır (`/komisyon/denetim`) |
| Kötüye kullanım | Sohbet API'sinde oturum başına dakikada 12 soru sınırı |
| Şifre deneme koruması | 15 dakikada aynı adresten aynı hesaba 5, bir hesaba toplam 20, bir adresten toplam 30 hatalı denemeden sonra giriş geçici olarak kapanır; sayaç denetim kaydından okunur (sunucu yeniden başlasa da korunur) |
| Veri minimizasyonu | Staj bürosuna yalnızca onaylanan öğrencilerin işe giriş bildirimi için gereken bilgileri gider; T.C. no ekranlarda maskelenir |
| Saklama süresi | `RETENTION_YEARS` (varsayılan 5); eski belge sürümleri silinmez, pasif tutulur |

Bu önlemler `tests/test_workflow.py::test_yetkilendirme_ve_csrf`, `test_sahte_uzanti_reddedilir`, `tests/test_guvenlik.py` (şifre deneme koruması)
ve `tests/test_record_sheet.py::test_komisyon_yukler_rapor_olusur_ogrenci_acamaz` ile doğrulanır.

## Üretime geçiş kontrol listesi

- [ ] `SECRET_KEY` uzun ve rastgele, `SECURE_COOKIES=true`, HTTPS (ters vekil arkasında)
- [ ] `SEED_DEMO_DATA=false`, demo hesapları silinmiş
- [ ] `AI_PROVIDER=ollama` veya `rule`; `claude` kapalı
- [ ] PostgreSQL + düzenli şifreli yedek; belge deposu için disk şifreleme. Veritabanı ve belgeler **kurumun kendi sunucusunda** olmalı: canlı tanıtımdaki bulut veritabanı (Neon, AB bölgesi) yurt dışına veri aktarımı sayılır ve yalnızca sahte veriyle kullanılabilir
- [ ] Kurumsal SMTP ve (isteniyorsa) Telegram botu
- [ ] KVKK aydınlatma metni hukuk birimince onaylanmış
- [ ] Saklama süresi dolan kayıtlar için imha prosedürü
