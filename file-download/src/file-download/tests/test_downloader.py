from fdd.downloader import filename_from_url


def test_filename_plain():
    assert filename_from_url("https://x.io/a/b/file.zip") == "file.zip"


def test_filename_query():
    assert filename_from_url("https://x.io/file.zip?token=1") == "file.zip"


def test_filename_fallback():
    assert filename_from_url("https://x.io/") == "download.bin"
