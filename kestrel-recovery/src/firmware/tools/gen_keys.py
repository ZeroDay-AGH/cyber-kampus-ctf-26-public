#!/usr/bin/env python3
"""Generate organizer Ed25519 key material and embed the public key for the BL."""

from __future__ import annotations

import argparse
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives import serialization


def write_pubkey_artifacts(out_dir: Path, pk: bytes) -> None:
    if len(pk) != 32:
        raise SystemExit("public key has invalid length")
    public = Ed25519PublicKey.from_public_bytes(pk)
    pk_pem = public.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    (out_dir / "organizer_ed25519_pk.bin").write_bytes(pk)
    (out_dir / "organizer_ed25519_pk.pem").write_bytes(pk_pem)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--pubkey-c", type=Path, required=True)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    sk_path = args.out_dir / "organizer_ed25519_sk.pem"
    pk_bin_path = args.out_dir / "organizer_ed25519_pk.bin"

    if sk_path.is_file() and pk_bin_path.is_file():
        pk = pk_bin_path.read_bytes()
        write_pubkey_artifacts(args.out_dir, pk)
    else:
        private = Ed25519PrivateKey.generate()
        public = private.public_key()
        pk = public.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        sk_pem = private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        sk_path.write_bytes(sk_pem)
        sk_path.chmod(0o600)
        write_pubkey_artifacts(args.out_dir, pk)

    lines = [
        "/* Auto-generated — do not edit. */",
        '#include "image_format.h"',
        "",
        "const uint8_t g_embedded_pubkey[ED25519_PUBLIC_KEY_SIZE] "
        "__attribute__((section(\".rodata.embedded_pubkey\"))) = {",
    ]
    for i in range(0, 32, 8):
        chunk = ", ".join(f"0x{b:02x}" for b in pk[i : i + 8])
        lines.append(f"    {chunk},")
    lines.append("};")
    lines.append("")
    args.pubkey_c.parent.mkdir(parents=True, exist_ok=True)
    args.pubkey_c.write_text("\n".join(lines), encoding="utf-8")
    print(f"embedded pubkey -> {args.pubkey_c}")
    print(f"organizer keys  -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
