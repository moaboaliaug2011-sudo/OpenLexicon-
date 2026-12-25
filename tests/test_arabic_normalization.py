import unittest

from tools.arabic_normalization import (
    contains_arabic, normalize_arabic, normalize_search_text
)


class ArabicNormalizationTests(unittest.TestCase):
    def test_vowel_marks_and_tatweel_are_ignored(self):
        self.assertEqual(normalize_arabic("مُحَمَّد"), "محمد")
        self.assertEqual(normalize_arabic("مـحمد"), "محمد")

    def test_alef_variants_are_normalized(self):
        self.assertEqual(normalize_arabic("أَكْل"), "اكل")
        self.assertEqual(normalize_arabic("إِدارة"), "ادارة")
        self.assertEqual(normalize_arabic("آثار"), "اثار")
        self.assertEqual(normalize_arabic("ٱسم"), "اسم")

    def test_alef_maqsura_and_persian_keyboard_variants(self):
        self.assertEqual(normalize_arabic("على"), "علي")
        self.assertEqual(normalize_arabic("کلی"), "كلي")

    def test_distinct_letters_are_not_collapsed(self):
        self.assertNotEqual(normalize_arabic("مدرسة"), normalize_arabic("مدرسه"))
        self.assertNotEqual(normalize_arabic("مسؤول"), normalize_arabic("مسوول"))

    def test_language_aware_search_key(self):
        self.assertEqual(normalize_search_text("إِدارة", "ar"), "ادارة")
        self.assertEqual(normalize_search_text("RUN FAST", "en"), "run fast")
        self.assertTrue(contains_arabic("قاموس"))
        self.assertFalse(contains_arabic("dictionary"))


if __name__ == "__main__":
    unittest.main()
