"""Selection handling, report validation, and formatting.

This module has no network access. Keeping it separate makes the reviewer's
behavior testable without a GigaChat account or an IntelliJ installation.
"""

from __future__ import annotations

from pathlib import Path


RULES = {
    "reliability": "Надёжность и стабильность тестов",
    "assertions": "Ассерты и проверяемость результата",
    "readability": "Читаемость и намерение кода",
    "test_data": "Хардкод и тестовые данные",
    "dry": "Повторяемость и DRY",
    "architecture": "Архитектура тестов",
}
FESTIVAL_EXTRA_RULES = {
    "last_seat": "Предусловие: осталось одно место",
    "concurrency": "Одновременность попыток бронирования",
    "idempotency": "Повтор запроса и идентичность брони",
    "final_state": "Итоговое состояние бронирований и мест",
    "winner_neutrality": "Победитель определяется по фактическим ответам",
}
PROFILES = {
    "standard": RULES,
    "festival": {**RULES, **FESTIVAL_EXTRA_RULES},
}
STATUSES = {
    "ok": "🟢 В видимом фрагменте замечаний нет",
    "issue": "🔴 Замечание",
    "unknown": "🟡 Недостаточно контекста",
}
VERDICTS = {"accept": "Можно принять", "revise": "Нужны правки", "unknown": "Недостаточно контекста"}
VERDICT_MARKERS = {"accept": "🟢", "revise": "🔴", "unknown": "🟡"}


class ReviewError(Exception):
    """A problem that should be shown to the user without a traceback."""


def get_rules(profile: str) -> dict[str, str]:
    """Return the ordered rubric for a named review profile."""
    try:
        return PROFILES[profile].copy()
    except KeyError as exc:
        raise ReviewError(f"Неизвестный профиль ревью: {profile}.") from exc


def extract_selection(
    source: str,
    start_line: int,
    start_column: int,
    end_line: int,
    end_column: int,
    *,
    column_base: int = 1,
) -> str:
    """Return the half-open range selected in the saved editor file.

    Lines are 1-based. IntelliJ's column convention can be checked with
    --preview-selection; column_base supports either 0 or 1.
    """
    if column_base not in (0, 1):
        raise ReviewError("Основание колонки должно быть 0 или 1.")
    lines = source.splitlines(keepends=True)
    if not lines:
        raise ReviewError("Файл пуст.")

    def offset(line: int, column: int) -> int:
        if not 1 <= line <= len(lines):
            raise ReviewError(f"Строка {line} находится вне файла.")
        position = column - column_base
        line_text = lines[line - 1].rstrip("\r\n")
        if not 0 <= position <= len(line_text):
            raise ReviewError(f"Колонка {column} находится вне строки {line}.")
        return sum(len(item) for item in lines[: line - 1]) + position

    start = offset(start_line, start_column)
    end = offset(end_line, end_column)
    if end <= start:
        raise ReviewError("Нужно выделить непустой фрагмент кода.")
    selection = source[start:end]
    if not selection.strip():
        raise ReviewError("Выделение содержит только пробелы.")
    return selection


def read_selection(path: Path, coordinates: tuple[int, int, int, int], column_base: int) -> str:
    try:
        # newline="" preserves CRLF, so coordinates still match the saved file.
        with path.open("r", encoding="utf-8", newline="") as handle:
            source = handle.read()
    except (OSError, UnicodeError) as exc:
        raise ReviewError(f"Не удалось прочитать файл {path}: {exc}") from exc
    return extract_selection(source, *coordinates, column_base=column_base)


def validate_report(report: object, profile: str = "standard") -> dict:
    """Reject incomplete model output instead of printing a misleading review."""
    rules = get_rules(profile)
    if not isinstance(report, dict):
        raise ReviewError("Модель вернула не JSON-объект.")
    if report.get("verdict") not in VERDICTS:
        raise ReviewError("Модель вернула неизвестный итоговый статус.")
    if not isinstance(report.get("conclusion"), str) or not report["conclusion"].strip():
        raise ReviewError("В ответе модели нет понятного заключения.")
    checks = report.get("checks")
    if not isinstance(checks, list) or len(checks) != len(rules):
        raise ReviewError(f"Модель должна вернуть ровно {len(rules)} проверок.")
    ideas = report.get("ideas", [])
    if not isinstance(ideas, list) or len(ideas) > 3 or any(
        not isinstance(idea, str) or not idea.strip() for idea in ideas
    ):
        raise ReviewError("Идеи должны быть списком из не более трёх непустых строк.")
    seen: set[str] = set()
    for check in checks:
        if not isinstance(check, dict) or check.get("rule") not in rules:
            raise ReviewError("В ответе модели есть неизвестное правило.")
        rule = check["rule"]
        if rule in seen:
            raise ReviewError(f"Правило {rule} повторяется в ответе модели.")
        seen.add(rule)
        if check.get("status") not in STATUSES:
            raise ReviewError(f"Некорректный статус правила {rule}.")
        for field in ("observation", "recommendation"):
            if not isinstance(check.get(field), str):
                raise ReviewError(f"Для правила {rule} отсутствует поле {field}.")
        if check["status"] == "issue" and (
            not check["observation"].strip() or not check["recommendation"].strip()
        ):
            raise ReviewError(f"Для замечания по правилу {rule} нужны причина и исправление.")
        if check["status"] == "unknown" and not check["observation"].strip():
            raise ReviewError(f"Для правила {rule} нужно объяснить нехватку контекста.")
    statuses = {check["status"] for check in checks}
    expected_verdict = "revise" if "issue" in statuses else "unknown" if "unknown" in statuses else "accept"
    if report["verdict"] != expected_verdict:
        raise ReviewError(
            f"Итоговый статус противоречит проверкам: модель вернула «{VERDICTS[report['verdict']]}», "
            f"по статусам ожидается «{VERDICTS[expected_verdict]}»."
        )
    return report


def format_report(report: dict, profile: str = "standard") -> str:
    report = validate_report(report, profile)
    rules = get_rules(profile)
    checks = {item["rule"]: item for item in report["checks"]}
    output = ["QA REVIEW LENS" + (" — FESTIVAL" if profile == "festival" else ""), ""]
    for number, (rule, title) in enumerate(rules.items(), 1):
        check = checks[rule]
        output.append(f"{number}. {title} — {STATUSES[check['status']]}")
        if check["observation"].strip():
            output.append(f"   Наблюдение: {check['observation'].strip()}")
        if check["recommendation"].strip():
            output.append(f"   Что сделать: {check['recommendation'].strip()}")
    if report.get("ideas"):
        output.extend(["", "🔵 Идеи (не влияют на итог):"])
        output.extend(f"   - {idea.strip()}" for idea in report["ideas"])
    output.extend(["", f"Итог: {VERDICT_MARKERS[report['verdict']]} {VERDICTS[report['verdict']]}", report["conclusion"].strip()])
    return "\n".join(output)
