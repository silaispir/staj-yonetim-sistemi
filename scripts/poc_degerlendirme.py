"""PoC (kavram kanıtı) değerlendirmesi: samples/ klasöründeki sahte belgeleri ön kontrolden geçirir,
beklenen sonuçla karşılaştırır ve Markdown tablo üretir.

Kullanım:
    python scripts/poc_degerlendirme.py                 # kural tabanlı (varsayılan)
    python scripts/poc_degerlendirme.py --provider ollama
    python scripts/poc_degerlendirme.py --provider claude   # yalnızca sahte belgelerle!

Hocanın istediği "8-10 örnek belgeyle başarım ölçümü"nün tekrarlanabilir hâlidir.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services import sample_docs as sd  # noqa: E402
from app.services.ai import get_provider  # noqa: E402
from app.services import record_sheet  # noqa: E402
from app.services.document_checks import run_checks  # noqa: E402

SAMPLES = ROOT / "samples"
TC = sd.make_tc(1)
FORM = {
    "full_name": "Ayşe Yılmaz", "student_no": "220201001", "tc_no": TC,
    "company_name": "Örnek Yazılım Teknolojileri A.Ş.", "start_date": date(2027, 7, 5), "end_date": date(2027, 8, 2),
    "saturday_included": False, "paid": False,
}
SUBMITTED = date(2027, 6, 1)

# dosya → (beklenen karar, mutlaka "kaldı" olması gereken kontroller)
EXPECTED = {
    "01_dogru_form.pdf": ("inceleme", set()),
    "02_kasesiz.pdf": ("duzeltme", {"firma_kase"}),
    "03_ogrenci_imzasi_yok.pdf": ("duzeltme", {"ogrenci_imza"}),
    "04_eski_form_surumu.pdf": ("duzeltme", {"form_surumu"}),
    "05_yanlis_is_gunu.pdf": ("duzeltme", {"is_gunu"}),
    "06_gecersiz_tc.pdf": ("duzeltme", {"tc_gecerli", "tc_ayni"}),
    "07_sayfa_duzeni_bozuk.pdf": ("duzeltme", {"sayfa_duzeni"}),
    "08_taranmis_goruntu.pdf": ("inceleme", set()),  # metin yoksa karar komisyona bırakılır
    "09_eksik_firma_bilgisi.pdf": ("duzeltme", {"firma_adres", "vergi_no"}),
}


# Sicil fişi: dosya → (beklenen karar, mutlaka "kaldı" olması gereken kontroller)
RECORD_APP = {**FORM, "workdays": 20, "supervisor_name": "Mert Aksoy"}
RECORD_EXPECTED = {
    "sicil_fisi_dogru.pdf": ("uygun", set()),
    "sicil_fisi_kasesiz.pdf": ("eksik", {"firma_kase"}),
    "sicil_fisi_eksik_gun.pdf": ("eksik", {"calisilan_gun"}),
    "sicil_fisi_puan_eksik.pdf": ("eksik", {"puanlar", "sonuc"}),
    "sicil_fisi_taranmis.pdf": ("incelenmeli", set()),  # okunamayan fiş komisyona bırakılır
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="rule", choices=["rule", "ollama", "claude"])
    args = ap.parse_args()
    provider = get_provider(args.provider)
    excel = (SAMPLES / "ogrenci_bilgi.xlsx").read_bytes()

    rows, correct = [], 0
    for name, (exp_decision, exp_fail) in EXPECTED.items():
        path = SAMPLES / name
        if not path.exists():
            print(f"Eksik örnek: {path} — önce scripts/generate_sample_documents.py çalıştırın.")
            return 1
        t = time.perf_counter()
        r = run_checks(FORM, path.read_bytes(), excel_bytes=excel, submitted_on=SUBMITTED, provider=provider)
        ms = (time.perf_counter() - t) * 1000
        failed = {x["id"] for x in r["results"] if x["status"] == "kaldi"}
        ok = r["decision"] == exp_decision and exp_fail <= failed
        correct += ok
        s = r["summary"]
        rows.append(f"| {name} | {exp_decision} | {r['decision']} | {s['gecti']}/{s['kaldi']}/{s['belirsiz']} | "
                    f"{', '.join(sorted(failed)) or '—'} | {ms:.0f} ms | {'✅' if ok else '❌'} |")

    print(f"Sağlayıcı: {provider.name}\n")
    print("| Belge | Beklenen | Sonuç | Geçti/Kaldı/Belirsiz | Kalan kontroller | Süre | Doğru |")
    print("|---|---|---|---|---|---|---|")
    print("\n".join(rows))
    print(f"\nDoğruluk: {correct}/{len(EXPECTED)}")

    record_rows, record_correct = [], 0
    for name, (exp_decision, exp_fail) in RECORD_EXPECTED.items():
        path = SAMPLES / name
        if not path.exists():
            print(f"Eksik örnek: {path} — önce scripts/generate_sample_documents.py çalıştırın.")
            return 1
        t = time.perf_counter()
        r = record_sheet.run_checks(RECORD_APP, path.read_bytes(), provider)
        ms = (time.perf_counter() - t) * 1000
        failed = {x["id"] for x in r["results"] if x["status"] == "kaldi"}
        ok = r["decision"] == exp_decision and exp_fail <= failed
        record_correct += ok
        s = r["summary"]
        record_rows.append(f"| {name} | {exp_decision} | {r['decision']} | {s['gecti']}/{s['kaldi']}/{s['belirsiz']} | "
                           f"{', '.join(sorted(failed)) or '—'} | {ms:.0f} ms | {'✅' if ok else '❌'} |")
    print("\nSicil fişi ön kontrolü\n")
    print("| Belge | Beklenen | Sonuç | Geçti/Kaldı/Belirsiz | Kalan kontroller | Süre | Doğru |")
    print("|---|---|---|---|---|---|---|")
    print("\n".join(record_rows))
    print(f"\nDoğruluk: {record_correct}/{len(RECORD_EXPECTED)}")
    return 0 if correct == len(EXPECTED) and record_correct == len(RECORD_EXPECTED) else 2


if __name__ == "__main__":
    raise SystemExit(main())
