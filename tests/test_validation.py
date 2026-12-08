"""Валідація структурованого виходу на рядках, написаних руками. Без моделі."""

import json

import pytest

from app.main import InvalidOutput, parse_model_output

HITS = [{"source": "returns.md",
         "text": "Повернути товар належної якості можна протягом 14 днів від дня отримання."}]
GOOD = {"answer": "Протягом 14 днів.", "found": True, "sources": ["returns.md"]}


def test_valid_json_is_accepted():
    assert parse_model_output(json.dumps(GOOD), HITS)["found"] is True


def test_json_in_code_fence_is_normalized():
    raw = "```json\n" + json.dumps(GOOD, ensure_ascii=False) + "\n```"
    assert parse_model_output(raw, HITS)["sources"] == ["returns.md"]


def test_text_before_json_is_normalized():
    raw = "Ось відповідь: " + json.dumps(GOOD, ensure_ascii=False)
    assert parse_model_output(raw, HITS)["answer"] == "Протягом 14 днів."


@pytest.mark.parametrize("raw", [
    "",                                                        # порожня відповідь
    "Не можу відповісти на це питання.",                       # текст відмови замість структури
    '{"answer": "Протягом 14 днів", "found": tr',              # обірвано на середині
    '{"answer": "x", "found": true, "sources": ["returns.md"], "extra": 1}',  # зайве поле
    '{"answer": "x", "found": "так", "sources": ["returns.md"]}',  # тип не той
    '{"answer": "x", "found": true}',                          # відсутнє поле
    '{"answer": "", "found": true, "sources": ["returns.md"]}',  # порожня відповідь у полі
])
def test_broken_shape_is_invalid(raw):
    with pytest.raises(InvalidOutput):
        parse_model_output(raw, HITS)


def test_source_outside_context_is_invalid():
    raw = json.dumps({"answer": "x", "found": True, "sources": ["secret.md"]})
    with pytest.raises(InvalidOutput, match="джерело"):
        parse_model_output(raw, HITS)


def test_found_false_with_sources_is_invalid():
    raw = json.dumps({"answer": "Немає.", "found": False, "sources": ["returns.md"]})
    with pytest.raises(InvalidOutput):
        parse_model_output(raw, HITS)


def test_found_true_without_sources_is_invalid():
    raw = json.dumps({"answer": "Протягом 14 днів.", "found": True, "sources": []})
    with pytest.raises(InvalidOutput):
        parse_model_output(raw, HITS)


def test_number_not_in_documents_is_invalid():
    # Правильна форма, неможливий зміст: 30 днів немає в документі (там 14).
    raw = json.dumps({"answer": "Протягом 30 днів.", "found": True, "sources": ["returns.md"]})
    with pytest.raises(InvalidOutput, match="число"):
        parse_model_output(raw, HITS)


def test_damage_to_valid_result_is_caught_by_the_right_check():
    # Перевірка, яка мала спрацювати: зіпсуємо число — впаде саме перевірка чисел.
    broken = dict(GOOD, answer="Протягом 99 днів.")
    with pytest.raises(InvalidOutput, match="число"):
        parse_model_output(json.dumps(broken), HITS)
