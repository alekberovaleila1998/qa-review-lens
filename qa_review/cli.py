"""Command-line entry point for IntelliJ External Tools and terminal use."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import PROFILES, ReviewError, format_report, read_selection
from .gigachat import review_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ревью выделенного кода автотеста через GigaChat API")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="Сохранённый файл в IntelliJ IDEA")
    source.add_argument("--stdin", action="store_true", help="Читать фрагмент из стандартного ввода")
    for name in ("start-line", "start-column", "end-line", "end-column"):
        parser.add_argument(f"--{name}", type=int)
    parser.add_argument("--column-base", type=int, choices=(0, 1), default=1)
    parser.add_argument("--model", help="Идентификатор модели GigaChat (или GIGACHAT_MODEL)")
    parser.add_argument("--profile", choices=PROFILES, default="standard", help="Набор правил ревью")
    parser.add_argument("--brief", type=Path, help="Описание сценария для профиля festival")
    parser.add_argument("--preview-selection", action="store_true", help="Показать фрагмент без вызова API")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.stdin:
            selected_code = sys.stdin.read()
            filename = "stdin"
        else:
            coordinates = (args.start_line, args.start_column, args.end_line, args.end_column)
            if any(value is None for value in coordinates):
                raise ReviewError("Для --file укажите четыре координаты выделения.")
            selected_code = read_selection(args.file, coordinates, args.column_base)
            filename = args.file.name
        if not selected_code.strip():
            raise ReviewError("Нужно выделить непустой фрагмент кода.")
        if args.preview_selection:
            print("Выделенный фрагмент (без запроса к API):\n")
            print(selected_code)
            return 0
        brief = None
        if args.brief is not None:
            try:
                brief = args.brief.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                raise ReviewError(f"Не удалось прочитать описание сценария {args.brief}: {exc}") from exc
        report = review_code(selected_code, filename, args.model, profile=args.profile, brief=brief)
        print(format_report(report, args.profile))
        return 0
    except ReviewError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
