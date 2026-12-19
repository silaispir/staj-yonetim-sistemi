from datetime import date

from app.services.calendar import extract_dates, extract_workday_count, get_calendar


def test_resmi_tatil_is_gunune_sayilmaz():
    cal = get_calendar()
    # 5 Temmuz – 30 Temmuz 2027: 20 hafta içi gün, 15 Temmuz tatil → 19
    assert cal.count_workdays(date(2027, 7, 5), date(2027, 7, 30)) == 19
    assert not cal.is_workday(date(2027, 7, 15))


def test_add_workdays_tatili_atlar():
    cal = get_calendar()
    assert cal.add_workdays(date(2027, 7, 5), 20) == date(2027, 8, 2)


def test_cumartesi_dahil():
    cal = get_calendar()
    assert cal.count_workdays(date(2027, 7, 5), date(2027, 7, 10), saturday=True) == 6
    assert cal.count_workdays(date(2027, 7, 5), date(2027, 7, 10), saturday=False) == 5


def test_yarim_gun_arife_is_gunu_sayilir():
    cal = get_calendar()
    assert cal.is_workday(date(2027, 3, 8))       # Ramazan Bayramı arifesi (yarım gün)
    assert not cal.is_workday(date(2027, 3, 9))   # Bayram 1. gün


def test_donem_disi_staj_reddedilir():
    cal = get_calendar()
    problems = cal.validate(date(2027, 3, 1), date(2027, 3, 31))
    assert any("staj dönemine uymuyor" in p for p in problems)
    assert cal.validate(date(2027, 7, 5), date(2027, 8, 2), declared_workdays=20) == []


def test_beyan_edilen_is_gunu_uyusmazligi():
    problems = get_calendar().validate(date(2027, 7, 5), date(2027, 8, 2), declared_workdays=21)
    assert any("uyuşmuyor" in p for p in problems)


def test_tarih_cikarma():
    assert extract_dates("5 Temmuz'da başlarsam", default_year=2027) == [date(2027, 7, 5)]
    assert extract_dates("01.07.2027 ile 2027-08-02 arası") == [date(2027, 7, 1), date(2027, 8, 2)]
    assert extract_workday_count("30 iş günü staj") == 30
