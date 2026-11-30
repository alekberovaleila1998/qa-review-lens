import json
import os
import unittest
from unittest.mock import patch

from qa_review.core import FESTIVAL_EXTRA_RULES, RULES, ReviewError, extract_selection, format_report, validate_report
from qa_review.gigachat import _prompt, _response_schema, review_code


def sample_report():
    return {
        "checks": [
            {
                "rule": rule,
                "status": "issue" if rule == "assertions" else "ok",
                "observation": "Нет проверки результата" if rule == "assertions" else "",
                "recommendation": "Добавить assert" if rule == "assertions" else "",
            }
            for rule in RULES
        ],
        "verdict": "revise",
        "conclusion": "Добавьте проверку результата перед принятием теста.",
        "ideas": [],
    }


def festival_report():
    report = sample_report()
    report["checks"].extend(
        {
            "rule": rule,
            "status": "issue" if rule == "concurrency" else "ok",
            "observation": "Вызовы идут друг за другом" if rule == "concurrency" else "",
            "recommendation": "Запустить обе попытки одновременно" if rule == "concurrency" else "",
        }
        for rule in FESTIVAL_EXTRA_RULES
    )
    return report


class SelectionTests(unittest.TestCase):
    def test_extracts_exact_multiline_selection(self):
        source = "before\nassert result == 1\nafter\n"
        self.assertEqual(
            extract_selection(source, 2, 1, 2, 19),
            "assert result == 1",
        )

    def test_extracts_crlf_selection(self):
        source = "first\r\nsecond\r\n"
        self.assertEqual(extract_selection(source, 1, 1, 2, 7), "first\r\nsecond")

    def test_rejects_empty_selection(self):
        with self.assertRaisesRegex(ReviewError, "непустой"):
            extract_selection("abc\n", 1, 2, 1, 2)


class ReportTests(unittest.TestCase):
    def test_renders_all_six_rules_and_conclusion(self):
        output = format_report(sample_report())
        self.assertIn("Ассерты и проверяемость результата", output)
        self.assertIn("🔴 Замечание", output)
        self.assertIn("Итог: 🔴 Нужны правки", output)
        self.assertEqual(output.count("Наблюдение:"), 1)

    def test_renders_nonblocking_ideas_separately(self):
        report = sample_report()
        report["ideas"] = ["Добавить полезное имя теста"]
        output = format_report(report)
        self.assertIn("🔵 Идеи (не влияют на итог):", output)
        self.assertIn("Добавить полезное имя теста", output)
        self.assertIn("Итог: 🔴 Нужны правки", output)

    def test_rejects_empty_idea(self):
        report = sample_report()
        report["ideas"] = [" "]
        with self.assertRaisesRegex(ReviewError, "Идеи должны быть списком"):
            validate_report(report)

    def test_rejects_duplicate_rule(self):
        report = sample_report()
        report["checks"][1]["rule"] = "reliability"
        with self.assertRaisesRegex(ReviewError, "повторяется"):
            validate_report(report)

    def test_rejects_unexplained_issue(self):
        report = sample_report()
        report["checks"][1]["recommendation"] = ""
        with self.assertRaisesRegex(ReviewError, "причина и исправление"):
            validate_report(report)

    def test_rejects_verdict_that_contradicts_checks(self):
        report = sample_report()
        report["verdict"] = "accept"
        with self.assertRaisesRegex(
            ReviewError,
            "противоречит проверкам: модель вернула «Можно принять», по статусам ожидается «Нужны правки»",
        ):
            validate_report(report)

    def test_festival_profile_renders_all_eleven_rules(self):
        output = format_report(festival_report(), "festival")
        self.assertIn("Одновременность попыток бронирования", output)
        self.assertIn("10. Итоговое состояние бронирований и мест", output)
        self.assertIn("11. Победитель определяется по фактическим ответам", output)
        self.assertIn("QA REVIEW LENS — FESTIVAL", output)

    def test_festival_profile_rejects_missing_custom_rule(self):
        report = festival_report()
        report["checks"].pop()
        with self.assertRaisesRegex(ReviewError, "ровно 11 проверок"):
            validate_report(report, "festival")

    def test_standard_profile_rejects_festival_report(self):
        with self.assertRaisesRegex(ReviewError, "ровно 6 проверок"):
            validate_report(festival_report())


class GigaChatContractTests(unittest.TestCase):
    def test_standard_prompt_explains_six_rules_and_verdict(self):
        system = _prompt("assert result", "test_example.py")[0]["content"]
        self.assertEqual(sum(f"{rule} —" in system for rule in RULES), 6)
        self.assertIn("фиксированные паузы", system)
        self.assertIn("успешный HTTP-статус", system)
        self.assertIn("явно отсутствует действие/проверка", system)
        self.assertIn("Статус unknown", system)
        self.assertIn("при хотя бы одном issue — revise", system)
        self.assertIn("сверь verdict со статусами checks", system)

    def test_sends_selected_code_and_uses_separate_auth_token(self):
        calls = []
        report = sample_report()

        def fake_request(url, headers, body, context):
            calls.append((url, headers, body))
            if len(calls) == 1:
                return {"access_token": "temporary-token"}
            return {"choices": [{"message": {"content": json.dumps(report)}}]}

        with (
            patch.dict(os.environ, {"GIGACHAT_CREDENTIALS": "example-key", "GIGACHAT_SCOPE": "GIGACHAT_API_PERS"}, clear=True),
            patch("qa_review.gigachat._ssl_context"),
            patch("qa_review.gigachat._request_json", side_effect=fake_request),
        ):
            actual = review_code("assert value == 1", "test_example.py", "GigaChat-2")

        self.assertEqual(actual, report)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][1]["Authorization"], "Basic example-key")
        self.assertEqual(calls[1][1]["Authorization"], "Bearer temporary-token")
        payload = json.loads(calls[1][2])
        self.assertEqual(payload["model"], "GigaChat-2")
        self.assertIn("assert value == 1", payload["messages"][1]["content"])
        self.assertEqual(payload["response_format"]["type"], "json_schema")

    def test_festival_schema_and_prompt_include_contract(self):
        schema = _response_schema("festival")
        self.assertEqual(schema["properties"]["checks"]["minItems"], 11)
        self.assertEqual(schema["properties"]["checks"]["maxItems"], 11)
        self.assertIn("idempotency", schema["properties"]["checks"]["items"]["properties"]["rule"]["enum"])
        self.assertIn("winner_neutrality", schema["properties"]["checks"]["items"]["properties"]["rule"]["enum"])
        self.assertIn("ideas", schema["required"])
        messages = _prompt("assert result", "festival_test.py", "festival", "Осталось одно место")
        self.assertIn("Осталось одно место", messages[1]["content"])
        self.assertEqual(sum(f"{rule} —" in messages[0]["content"] for rule in FESTIVAL_EXTRA_RULES), 5)
        self.assertIn("два последовательных вызова", messages[0]["content"])
        self.assertIn("идентификатора исходной и повторной брони", messages[0]["content"])
        self.assertIn("ровно одной успешной брони", messages[0]["content"])
        self.assertIn("Повтор двух одинаковых действий", messages[0]["content"])

    def test_festival_requires_brief_before_network_call(self):
        with self.assertRaisesRegex(ReviewError, "--brief"):
            review_code("assert result", "festival_test.py", "GigaChat-2", profile="festival")


if __name__ == "__main__":
    unittest.main()
