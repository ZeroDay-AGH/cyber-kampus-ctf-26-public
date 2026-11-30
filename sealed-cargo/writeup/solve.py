#!/usr/bin/env python3
"""Sealed Cargo -- solver.

Usage:  sudo python3 solve.py /path/to/mounted/rootfs

The argument is the root filesystem of skeld-storage.qcow2 mounted read-only (see
writeup/README.md for how to mount it). Needs `pip install cryptography` and enough
privileges to read var/lib/containers/storage (root-only directories).

It does what a player does by hand:
  1. read the cron job to learn which image seals the cargo,
  2. look the image up in Podman's image store and read its config (build history),
  3. map the history step that ran keygen.sh to an on-disk overlay layer,
  4. take priv.der from that layer's diff/ directory (it is whited-out one layer up),
  5. unwrap the AES key and decrypt the sealed manifest.
"""
import base64
import json
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, padding as sym_padding, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b"VENT1"


def big_data_path(image_dir: Path, key: str) -> Path:
    """containers/storage stores big-data items whose key is not a plain file name
    as '=' + base64url(key)."""
    return image_dir / ("=" + base64.urlsafe_b64encode(key.encode()).decode())


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    storage = root / "var/lib/containers/storage"

    # 1. which image does the cron job run, and on which volume?
    cron = (root / "etc/crontabs/root").read_text()
    m = re.search(r"podman run .*-v (\S+):/cargo (\S+)", cron)
    volume, image_ref = m.group(1), m.group(2)
    print(f"[*] cron job runs {image_ref} on volume {volume}")

    # 2. find the image record and its config blob
    images = json.loads((storage / "overlay-images/images.json").read_text())
    image = next(i for i in images if image_ref in i.get("names", []))
    print(f"[*] image id  {image['id']}")
    config_path = big_data_path(storage / "overlay-images" / image["id"], "sha256:" + image["id"])
    config = json.loads(config_path.read_text())

    # 3. history -> layer. Every history entry without empty_layer owns one layer,
    #    in order from the base image upwards.
    layers = {l["id"]: l for l in json.loads((storage / "overlay-layers/layers.json").read_text())}
    chain = []
    cur = image["layer"]
    while cur:
        chain.append(cur)
        cur = layers[cur].get("parent")
    chain.reverse()                                   # base first

    steps = [h for h in config["history"] if not h.get("empty_layer")]
    assert len(steps) == len(chain) == len(config["rootfs"]["diff_ids"])
    for step, layer_id in zip(steps, chain):
        print(f"    {layer_id[:12]}  {step.get('created_by', '')[:80]}")
    idx = next(i for i, h in enumerate(steps) if "keygen.sh" in h.get("created_by", ""))
    key_layer = chain[idx]
    print(f"[*] keygen layer {key_layer}")

    # 4. the deleted key is still in the lower layer's diff directory
    priv_path = storage / "overlay" / key_layer / "diff/opt/o2/priv.der"
    priv = serialization.load_der_private_key(priv_path.read_bytes(), password=None)
    print(f"[*] recovered {priv_path.relative_to(root)}")

    # 5. unseal:  "VENT1" | RSA-OAEP(K || IV) [256 bytes] | AES-256-CBC(file)
    sealed = (storage / "volumes" / volume / "_data/manifest.csv.sealed").read_bytes()
    assert sealed[:5] == MAGIC
    wrapped, body = sealed[5:261], sealed[261:]
    # `openssl pkeyutl -pkeyopt rsa_padding_mode:oaep` defaults to SHA-1 for OAEP and MGF1
    kiv = priv.decrypt(wrapped, padding.OAEP(padding.MGF1(hashes.SHA1()), hashes.SHA1(), None))
    key, iv = kiv[:32], kiv[32:]
    dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = dec.update(body) + dec.finalize()
    unpadder = sym_padding.PKCS7(128).unpadder()
    manifest = (unpadder.update(padded) + unpadder.finalize()).decode()

    flag = re.search(r"zeroday\{[^}]*\}", manifest).group(0)
    print(flag)


if __name__ == "__main__":
    main()
