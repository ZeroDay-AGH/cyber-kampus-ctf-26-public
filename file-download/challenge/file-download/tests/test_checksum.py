import hashlib
from fdd.checksum import file_digest, verify


def test_digest(tmp_path):
    p = tmp_path / "a.bin"
    p.write_bytes(b"hello")
    assert file_digest(str(p)) == hashlib.sha256(b"hello").hexdigest()


def test_verify(tmp_path):
    p = tmp_path / "a.bin"
    p.write_bytes(b"hello")
    assert verify(str(p), hashlib.sha256(b"hello").hexdigest().upper())
