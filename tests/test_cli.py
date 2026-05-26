import pytest

from src.cli.main import build_parser


def test_cli_accepts_supported_output_modes():
    parser = build_parser()

    args = parser.parse_args(["--output", "json", "status"])

    assert args.output == "json"
    assert args.command == "status"


def test_cli_uses_text_output_by_default():
    parser = build_parser()

    args = parser.parse_args(["status"])

    assert args.output == "text"


def test_cli_rejects_unsupported_output_modes():
    parser = build_parser()

    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--output", "yaml", "status"])

    assert exc_info.value.code == 2
