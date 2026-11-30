# Sealed Cargo - writeup

**Category:** forensics (medium) | **Flag:** `zeroday{wh1t30ut5_d0nt_3r4s3_l0w3r_l4y3r5}`

Handout: `skeld-storage.qcow2.xz`

| file | sha256 |
| --- | --- |
| `skeld-storage.qcow2.xz` | `95476393f7433beabbe0bce3caf07fb84431449e925d1adf5184899439d88407` |
| `skeld-storage.qcow2` (decompressed) | `8c3101a48580129403fb640cf100d5d265a9c9c11b98cccdf3536aebb2389686` |

The IDs below are from this exact build. Rebuilding from `src/` generates a new RSA key and new image and
layer IDs; the method and `solve.py` stay the same.

## Idea

The disk belongs to a small Alpine VM that runs rootful Podman. An impostor built a ransomware image on the
box. Its build generated an RSA key pair in one layer and deleted the private key in the next layer. In an
overlay-based image a delete only adds a *whiteout* in the upper layer; the file is still stored in the lower
layer's directory on disk. Podman cannot be run on a dead disk, so the image store has to be read by hand.

## 1. Open the image

```sh
xz -d skeld-storage.qcow2.xz
qemu-img convert -O raw skeld-storage.qcow2 img.raw
sfdisk -l img.raw            # p1 EFI, p2 BIOS boot, p3 Linux filesystem (ext4)
sudo losetup -fP --show -r img.raw          # -> /dev/loopN
sudo mount -o ro,noload /dev/loopNp3 /mnt
```

`qemu-nbd -r -c /dev/nbd0 skeld-storage.qcow2` or `guestmount -a skeld-storage.qcow2 -m /dev/sda3 --ro /mnt`
work as well. Most of the storage tree is root-only, so use `sudo`.

## 2. Triage

- `/root/.ash_history -> /dev/null`: someone cleaned up.
- `/etc/crontabs/root` has a line that does not belong to Alpine:

  ```
  */10 * * * * /usr/bin/podman run --rm --network none --name o2-filter-maint -v cargo-data:/cargo localhost/o2-filter-maint:latest >/dev/null 2>&1
  ```

- The volume it mounts, `/var/lib/containers/storage/volumes/cargo-data/_data/`, contains `READ_ME.txt` (the
  note) and `manifest.csv.sealed`, which starts with the magic `VENT1`.
- `/srv/cargo-manifest/Containerfile` is the legitimate service (`localhost/cargo-manifest`). There is no
  Containerfile for `o2-filter-maint` anywhere on disk.

So the target is the image `localhost/o2-filter-maint:latest`.

## 3. Read the image out of Podman's store

Everything is under `/var/lib/containers/storage` (driver `overlay`):

| path | content |
| --- | --- |
| `overlay-images/images.json` | image records: `id`, `names`, `layer` (ID of the **top** layer) |
| `overlay-images/<image-id>/` | "big data": `manifest`, and the image config stored as `=` + base64url(`sha256:<image-id>`) |
| `overlay-layers/layers.json` | layer records: `id`, `parent`, `diff-digest` |
| `overlay/<layer-id>/diff/` | the files that layer adds or changes |

```sh
S=/mnt/var/lib/containers/storage
jq -r '.[] | [.id[:12], (.names // ["<none>"] | join(",")), .layer[:12]] | @tsv' $S/overlay-images/images.json
```

```
3ea06e4cb95e  docker.io/library/alpine:3.24.4    75f1d9657d88
564f9ca07484  localhost/cargo-manifest:latest    860d84d37349
04875d81261c  localhost/o2-filter-maint:latest   bc063d38022e
...           <none> (intermediate build images)
```

The config blob of image `04875d81261c...` holds the build history:

```sh
I=04875d81261c869bd19a50845a9a3a8a594c7539b40be34cb0bd09821f62b40b
CFG="$S/overlay-images/$I/=$(printf 'sha256:%s' $I | base64 -w0 | tr '+/' '-_')"
jq -r '.history[] | [(.empty_layer // false | tostring), .created_by] | @tsv' "$CFG"
```

```
false  ADD alpine-minirootfs-3.24.4-x86_64.tar.gz / # buildkit
true   CMD ["/bin/sh"]
false  /bin/sh -c apk add --no-cache openssl
false  /bin/sh -c #(nop) COPY multi:3192... in /opt/o2/
false  /bin/sh -c /opt/o2/keygen.sh
false  /bin/sh -c rm -f /opt/o2/priv.der /opt/o2/keygen.sh
true   /bin/sh -c #(nop) ENTRYPOINT ["/opt/o2/seal.sh"]
```

A key was generated and then removed in a separate step: the `keygen.sh` layer still has it.

## 4. Map the history step to a layer on disk

Layer IDs in `overlay/` are **not** the `diff_ids` from the image config (only the base layer happens to
match), so the chain has to be walked through `layers.json`: start at the image's `layer` and follow `parent`.

```
bc063d38022e...  <- top:  rm -f /opt/o2/priv.der /opt/o2/keygen.sh
9909e212a26f...  <-       /opt/o2/keygen.sh
74547ae54711...  <-       COPY keygen.sh seal.sh /opt/o2/
5427a0eada52...  <-       apk add --no-cache openssl
75f1d9657d88...  <- base: alpine 3.24.4
```

The history entries without `empty_layer` line up one to one with this chain, base first. Looking into the
`diff/` directories confirms it:

```
overlay/74547ae5.../diff/opt/o2/keygen.sh    regular file
overlay/74547ae5.../diff/opt/o2/seal.sh      regular file
overlay/9909e212.../diff/opt/o2/priv.der     regular file, 1191 bytes   <- the "deleted" key
overlay/9909e212.../diff/opt/o2/pub.pem      regular file
overlay/bc063d38.../diff/opt/o2/priv.der     character device 0,0       <- whiteout
overlay/bc063d38.../diff/opt/o2/keygen.sh    character device 0,0       <- whiteout
```

## 5. Unseal

`seal.sh` documents the format: `"VENT1"` (5 bytes), then 256 bytes of RSA-OAEP(`K || IV`), then
AES-256-CBC(`K`, `IV`, file). `openssl pkeyutl` with `rsa_padding_mode:oaep` uses SHA-1 for OAEP and MGF1 by
default. `priv.der` is an unencrypted PKCS#8 DER key.

```sh
F=$S/volumes/cargo-data/_data/manifest.csv.sealed
KEY=$S/overlay/9909e212a26f951cf7605f6a1298dc108b9739b14073c13cd753faca380c9c75/diff/opt/o2/priv.der

dd if=$F bs=1 skip=5 count=256 2>/dev/null \
  | openssl pkeyutl -decrypt -inkey $KEY -keyform DER -pkeyopt rsa_padding_mode:oaep > kiv
K=$(head -c 32 kiv | od -An -v -tx1 | tr -d ' \n')
IV=$(tail -c 16 kiv | od -An -v -tx1 | tr -d ' \n')
tail -c +262 $F | openssl enc -d -aes-256-cbc -K $K -iv $IV | grep zeroday
```

```
SK-0137,D6,unlisted crate,35,Skeld,-,quarantined,override code zeroday{wh1t30ut5_d0nt_3r4s3_l0w3r_l4y3r5}
```

## Solver

```sh
pip install cryptography
sudo python3 solve.py /mnt
```

`solve.py` follows the same steps: cron job -> image record -> config history -> layer chain -> `priv.der` ->
decrypt.
