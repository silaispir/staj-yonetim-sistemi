"""Sitede gösterilen staj içeriği (süreç adımları, belgeler, sorumluluklar).

Hem sayfalar hem de asistan bu tek kaynaktan beslenir; böylece "Belgeler" sayfasında
yazan ile asistanın söylediği hiçbir zaman birbirinden ayrılmaz.
"""
from __future__ import annotations

PROCESS_STEPS = [
    ("search", "Staj yeri bulun", "Bölümün staj yönergesine uygun bir işyeri bulun. İşyerinde mühendis gözetiminde çalışacağınızdan emin olun."),
    ("file", "Güncel formu indirin", "Belgeler sayfasından güncel Staj Başvuru Formu'nu (STJ-F01 Rev.4) indirin; eski formlar otomatik reddedilir."),
    ("pen", "Formu doldurup imzalatın", "Formu bilgisayarda doldurun; kendi imzanızı atın, işyeri yetkilisine imzalatıp kaşeletin."),
    ("upload", "Sisteme yükleyin", "Formu tarayıp PDF olarak yükleyin. Ücretli stajda Ek-2, ayrıca öğrenci bilgi Excel dosyası gerekir."),
    ("cpu", "Otomatik ön kontrol", "Sistem 28 maddelik kontrolü saniyeler içinde yapar: tarih, iş günü, T.C. no, imza, kaşe, form sürümü…"),
    ("check", "Komisyon onayı", "Komisyon başvurunuzu inceler. Onay/düzeltme bilgisi size e-posta ve/veya Telegram ile anında iletilir."),
    ("shield", "Sigorta girişi", "Onaylanan başvurular toplu olarak staj bürosuna iletilir. Staja başlamadan e-Devlet'ten işe giriş bildirgenizi kontrol edin."),
    ("briefcase", "Stajınızı yapın", "Onaylı kabul belgenizi sistemden indirip işyerine gösterebilirsiniz. Staj defterinizi her gün düzenli doldurun."),
    ("book", "Defteri yükleyin", "Staj bitince defterinizi tarayıp yükleyin. Sicil fişi işyerince mühürlü zarfta komisyona teslim edilir."),
    ("award", "Değerlendirme", "Komisyon stajınızı onaylayıp danışman listesine aktarır; danışmanınız OBS'ye notunuzu girer."),
]

DOCUMENTS = [
    ("Staj Başvuru Formu (STJ-F01 Rev.4)", "Tüm öğrenciler — zorunlu", "/static/forms/staj_basvuru_formu_bos.pdf"),
    ("Ek-2 Ücret Bildirim Formu", "Yalnızca ücretli stajlarda", "/static/forms/ek2_ucret_formu_bos.pdf"),
    ("Öğrenci Bilgi Excel Şablonu", "Tüm öğrenciler — zorunlu", "/static/forms/ogrenci_bilgi_sablonu.xlsx"),
    ("Staj Defteri Şablonu", "Staj süresince doldurulur", "/static/forms/staj_defteri_sablonu.pdf"),
]

SICIL_NOTE = ("Staj sicil fişi öğrenciye verilmez; işyerine komisyon tarafından iletilir ve işyerince "
              "mühürlü zarfla geri gönderilir.")

RESPONSIBILITIES = [
    ("Başvuru ve belge yükleme", "Öğrenci"),
    ("Ön kontrol", "Sistem (otomatik)"),
    ("Evrak onayı", "Staj komisyonu"),
    ("Sigorta girişi", "Fakülte staj bürosu"),
    ("Defter yükleme", "Öğrenci"),
    ("Sicil fişi teslimi", "İşyeri (mühürlü zarf)"),
    ("Staj onayı ve aktarım", "Staj komisyonu"),
    ("Not girişi (OBS)", "Danışman"),
]

COMMON_MISTAKES = [
    "Bölüm sayfasındaki güncel form yerine eski yıllardan kalma formu kullanmak.",
    "Formu LibreOffice/Word'de açıp sayfa düzenini bozmak (form tek sayfa olmalı).",
    "İş gününü hesaplarken resmî tatilleri (ör. 15 Temmuz) düşmemek.",
    "İşyeri kaşesini veya yetkili imzasını unutmak.",
    "Ücretli stajda Ek-2 formunu eklememek.",
]
