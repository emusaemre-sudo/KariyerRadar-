import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scraper import (
    classify_civil_ad,
    classify_civil_subcategories,
    classify_university_ad,
    match_any_bachelor,
    match_ilkogretim_matematik,
    normalize_tr,
)


class TestTurkishNormalization(unittest.TestCase):
    def test_turkish_case_and_hyphenation(self):
        raw = "İLKÖĞRETİM MATE-\nMATİK ÖĞRETMENLİĞİ ve IĞDIR"
        norm = normalize_tr(raw)
        self.assertIn("ilköğretim matematik öğretmenliği", norm)
        self.assertIn("ığdır", norm)


class TestMatchingRules(unittest.TestCase):
    def test_ilkogretim_matematik_matches(self):
        ok, reason, _ = match_ilkogretim_matematik(
            "Üniversitelerin İlköğretim Matematik Öğretmenliği lisans programından mezun olmak."
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "İlköğretim Matematik Öğretmenliği")

    def test_ilkogretim_matematik_egitimi_matches(self):
        ok, reason, _ = match_ilkogretim_matematik(
            "İlköğretim Matematik Eğitimi Anabilim Dalı Araştırma Görevlisi"
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "İlköğretim Matematik Öğretmenliği")

    def test_general_matematik_ogretmenligi_matches(self):
        ok, reason, _ = match_ilkogretim_matematik("Matematik Öğretmenliği mezunu olmak")
        self.assertTrue(ok)
        self.assertEqual(reason, "Matematik Öğretmenliği")

    def test_ortaogretim_matematik_ogretmenligi_does_not_match(self):
        ok, _, _ = match_ilkogretim_matematik("Ortaöğretim Matematik Öğretmenliği mezunu olmak")
        self.assertFalse(ok)

    def test_plain_matematik_bolumu_does_not_match(self):
        ok, _, _ = match_ilkogretim_matematik("Fen-Edebiyat Fakültesi Matematik Bölümü mezunu")
        self.assertFalse(ok)

    def test_herhangi_bir_lisans_matches(self):
        ok, _, _ = match_any_bachelor(
            "Yükseköğretim kurumlarının herhangi bir lisans programından mezun olmak."
        )
        self.assertTrue(ok)

    def test_dort_yillik_herhangi_birinden_matches(self):
        ok, _, _ = match_any_bachelor(
            "En az dört yıllık eğitim veren fakültelerin herhangi birinden mezun olmak."
        )
        self.assertTrue(ok)

    def test_4001_code_matches_with_context(self):
        ok, reason, _ = match_any_bachelor("Nitelik Kodu: 4001 (KPSS P3)")
        self.assertTrue(ok)
        self.assertIn("4001", reason)

    def test_4001_law_number_does_not_match(self):
        ok, _, _ = match_any_bachelor("4001 sayılı Kanun kapsamında KPSS şartı aranır.")
        self.assertFalse(ok)

    def test_yuksek_lisans_does_not_match_any_bachelor(self):
        ok, _, _ = match_any_bachelor(
            "Herhangi bir yüksek lisans programından mezun olmak."
        )
        self.assertFalse(ok)

    def test_negative_mezun_olmayip_does_not_match(self):
        ok, _, _ = match_any_bachelor(
            "Kütüphanecilik lisans programından herhangi birinden mezun olmayıp Osmanlı Paleografyası..."
        )
        self.assertFalse(ok)

    def test_restricted_en_az_lisans_does_not_match(self):
        ok, _, _ = match_any_bachelor(
            "Yukarıdaki tabloda belirtilen bölümlerden en az lisans düzeyinde mezun olmak."
        )
        self.assertFalse(ok)

    def test_listed_engineering_programs_herhangi_birinden_does_not_match(self):
        ok, _, _ = match_any_bachelor(
            "Bilgisayar Mühendisliği, Telekomünikasyon Mühendisliği lisans programlarının herhangi birinden mezun olmak."
        )
        self.assertFalse(ok)

    def test_universitelerin_lisans_programlarinin_herhangi_birinden_matches(self):
        ok, _, _ = match_any_bachelor(
            "Yükseköğretim kurumlarının lisans programlarının herhangi birinden mezun olmak."
        )
        self.assertTrue(ok)


class TestClassifiers(unittest.TestCase):
    def test_civil_ad_unsuitable_image_needs_manual_check(self):
        res = classify_civil_ad(
            "Nükleer Düzenleme Kurumu 7 VKHİ Alacak",
            "Yukarıdaki tabloda belirtilen bölümlerden mezun olmak.",
            has_image_table=True,
            checked_pdf=False,
        )
        self.assertFalse(res["suitable"])
        self.assertTrue(res["needs_manual_check"])

    def test_civil_ad_unsuitable_checked_pdf_no_manual_warning(self):
        res = classify_civil_ad(
            "Nükleer Düzenleme Kurumu 7 VKHİ Alacak",
            "İktisat veya İşletme fakültelerinden mezun olmak.",
            has_image_table=True,
            checked_pdf=True,
        )
        self.assertFalse(res["suitable"])
        self.assertFalse(res["needs_manual_check"])

    def test_university_ad_ignores_any_bachelor(self):
        res = classify_university_ad(
            "Sinop Üniversitesi Öğretim Elemanı Alımı",
            "Herhangi bir lisans mezunu olup alanında 2 yıl tecrübe sahibi olmak.",
        )
        self.assertFalse(res["suitable"])

    def test_university_ad_matches_ilkogretim_matematik(self):
        res = classify_university_ad(
            "Eğitim Fakültesi İlanı",
            "İlköğretim Matematik Öğretmenliği lisans mezunu olmak ve tezli yüksek lisans yapmak.",
        )
        self.assertTrue(res["suitable"])


class TestSubcategories(unittest.TestCase):
    def test_pure_4b(self):
        subs, grp = classify_civil_subcategories(
            "Nükleer Düzenleme Kurumu 7 VKHİ Alacak",
            ["4/B"],
        )
        self.assertEqual(subs, ["4/B"])
        self.assertEqual(grp, "4/B")

    def test_pure_mahalli(self):
        subs, grp = classify_civil_subcategories(
            "Bergama Belediyesi 4 Memur Alacak",
            ["Mahalli", "KPSS-B"],
        )
        self.assertEqual(subs, ["Mahalli"])
        self.assertEqual(grp, "Mahalli")

    def test_combined_4b_and_mahalli(self):
        subs, grp = classify_civil_subcategories(
            "Safranbolu Belediyesi 1 Sözleşmeli Alacak",
            ["4/B", "Mahalli", "KPSS-B"],
        )
        self.assertEqual(subs, ["4/B", "Mahalli"])
        self.assertEqual(grp, "Mahalli")

    def test_kpss_b_non_municipal_goes_to_diger(self):
        subs, grp = classify_civil_subcategories(
            "Hakimler ve Savcılar Kurulu 8 Memur Alacak",
            ["KPSS-B"],
        )
        self.assertEqual(subs, ["Diğer"])
        self.assertEqual(grp, "Diğer")

    def test_standalone_rg_belediye_goes_to_mahalli(self):
        subs, grp = classify_civil_subcategories(
            "Karabük İli Safranbolu Belediye Başkanlığından",
            [],
            "4/B sözleşmeli personel alınacaktır.",
        )
        self.assertEqual(subs, ["4/B", "Mahalli"])
        self.assertEqual(grp, "Mahalli")

    def test_standalone_rg_contract_goes_to_4b(self):
        subs, grp = classify_civil_subcategories(
            "Enerji Piyasası Düzenleme Kurumundan — Sözleşmeli Personel Alım İlanı",
            [],
            "657 sayılı Kanunun 4/B maddesi kapsamında sözleşmeli personel alınacaktır.",
        )
        self.assertEqual(subs, ["4/B"])
        self.assertEqual(grp, "4/B")


if __name__ == "__main__":
    unittest.main()
