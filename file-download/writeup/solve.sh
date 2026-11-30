#!/bin/bash
git show 7626fca:config/mirror_token.hex | python3 -c "import sys;h=sys.stdin.read().strip();k=b'cybercampus';print(bytes(b^k[i%len(k)] for i,b in enumerate(bytes.fromhex(h))).decode())"
