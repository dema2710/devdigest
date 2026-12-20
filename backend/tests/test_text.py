"""Text helper tests, including Unicode word counting and quote grounding (regression for live run bug)."""
from __future__ import annotations

from app.core.text import count_words, normalize_for_match, quote_is_grounded


def test_count_words_counts_english_and_strips_markdown_and_citations():
    markdown = (
        "# Duplicate Title\n\n"
        "## Section heading\n\n"
        "FastAPI supports async/await well [1]. It includes automatic docs [2, 3].\n\n"
        "```python\nprint('code should not count')\n```\n\n"
        "See [the docs](https://example.com/some/path) for details.\n\n"
        "## References\n\n1. [Source](https://example.com) — example.com\n"
    )
    # Heading words + body words; code block, URL, citation markers and references are excluded.
    assert count_words(markdown) == 18


def test_count_words_counts_cyrillic_and_ukrainian_text():
    text = (
        "## Вступ: знайома суперечка\n\n"
        "Уявіть розробника, який гортає форум із looksmaxxing і натрапляє на твердження: "
        "«бий себе молотком по обличчю — і закон Вольфа виростить тобі вилиці» [1].\n\n"
        "Коротка відповідь: біологія за цим є, але практика небезпечна [2, 3].\n"
    )
    # Must be a realistic word count (dozens), not the old ASCII-only 3-4 words.
    count = count_words(text)
    assert count >= 30
    # The Latin word "looksmaxxing" is counted once alongside all Cyrillic words.
    assert count == len([w for w in text.split() if any(ch.isalpha() for ch in w)])


def test_count_words_does_not_collapse_non_latin_article_to_near_zero():
    # Mimics the persisted live run: ~1,200 Ukrainian words previously reported as 39.
    ukrainian_sentence = "Це речення українською мовою містить десять слів для перевірки лічильника. "
    text = "## Розділ\n\n" + ukrainian_sentence * 100 + " [1]."
    count = count_words(text)
    assert count >= 900
    assert count > 100 * 9  # ten words per sentence minus heading effects


def test_count_words_handles_cjk_characters_individually():
    text = "## 标题\n\n这是一个测试句子。另一個句子！\n"
    # Heading (2 chars) + 8 chars + 5 chars = 15 CJK characters; punctuation excluded.
    assert count_words(text) == 15


def test_count_words_keeps_latin_words_inside_mixed_script_text():
    text = "Python и FastAPI позволяют писать async код [1]."
    assert count_words(text) == 7


def test_normalize_for_match_and_quote_is_grounded_support_cyrillic():
    source = "Закон Вольфа описує адаптацію кістки до навантажень, які на неї діють."
    quote = "Закон Вольфа описує адаптацію кістки до навантажень"
    assert normalize_for_match(quote) in normalize_for_match(source)
    assert quote_is_grounded(quote, source) is True
    assert quote_is_grounded("Ця цитата тут відсутня повністю", source) is False
