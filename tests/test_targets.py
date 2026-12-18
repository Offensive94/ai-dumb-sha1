from __future__ import annotations

from gremlin.handlers.admin import parse_target_spec


def test_self_target() -> None:
    spec = parse_target_spec("я Сын натальи Александровны")

    assert spec is not None
    assert spec.kind == "self"
    assert spec.rest == "Сын натальи Александровны"


def test_numeric_id_target() -> None:
    spec = parse_target_spec("123456789 Сварщик, боится собак")

    assert spec is not None
    assert spec.kind == "id"
    assert spec.value == "123456789"
    assert spec.rest == "Сварщик, боится собак"


def test_username_target() -> None:
    spec = parse_target_spec("@GRAM_BAND Сын натальи Александровны")

    assert spec is not None
    assert spec.kind == "username"
    assert spec.value == "GRAM_BAND"
    assert spec.rest == "Сын натальи Александровны"


def test_username_without_text() -> None:
    spec = parse_target_spec("@petya")

    assert spec is not None
    assert spec.kind == "username"
    assert spec.rest == ""


def test_free_text_is_not_a_target() -> None:
    assert parse_target_spec("Сын натальи Александровны") is None
    assert parse_target_spec("@") is None
    assert parse_target_spec("") is None
    assert parse_target_spec(None) is None
