from fdd.progress import render


def test_render_full():
    assert "100.0%" in render(10, 10)


def test_render_unknown_total():
    assert render(5, 0) == "5 bytes"
