from difflib import unified_diff
from pathlib import Path

import pytest


@pytest.fixture
def service(tmp_path):
    root = tmp_path / "service"
    root.mkdir()
    (root / "price.py").write_text("def price():\n    return 9\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_price.py").write_text(
        "from price import price\n\ndef test_price():\n    assert price() == 10\n"
        "\ndef test_positive():\n    assert price() > 0\n", encoding="utf-8")
    return root


@pytest.fixture
def proposal():
    def make(root: Path, path: str, new: str) -> str:
        old = (root / path).read_text(encoding="utf-8")
        return "".join(unified_diff(old.splitlines(True), new.splitlines(True),
                                    f"a/{path}", f"b/{path}"))
    return make
