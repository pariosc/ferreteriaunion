import unittest

from app.core.search import normalize_search_text, search_relevance


class SearchUtilsTests(unittest.TestCase):
    def test_normalizes_accents_and_case(self):
        self.assertEqual(normalize_search_text("Válvula ÁNGULO"), "valvula angulo")

    def test_scores_exact_code_and_all_words_in_any_order(self):
        self.assertLess(
            search_relevance("CINTA", [["CINTA"], ["cinta teflón"]]),
            search_relevance("cinta teflon", [["CT-4"], ["cinta teflon"]]),
        )
        self.assertEqual(
            search_relevance("azul 1/2", [["codigo"], ["azul"], ["manguera 1/2"]]),
            100,
        )


if __name__ == "__main__":
    unittest.main()
