import base64
import hashlib
from z3 import *
import time
import csv

N = 32

route = [
    4,23,12,10,26,11,17,16,
    29,24,31,20,22,15,28,14,
    19,13,1,21,8,9,6,18,
    27,5,7,3,25,30,0,2
]

cipher_base = "1v6aubqAAF7SrXVVimWVNyqi7i+R6Z6zIRNzg68+B90="
expected = "c7c672d5a53a4119025ab7ec87ab1066"

cipher = base64.b64decode(cipher_base)
reordered = [cipher[x] for x in route]

# Rotacja 8-bitowa
def rotl8(x, n):
    n %= 8
    if n == 0:
        return x
    return (x << n) | LShR(x, 8 - n)

solver = Solver()

# 32 znaki MD5 w reprezentacji HEX
K = [BitVec(f"k_{i}", 8) for i in range(32)]

# Każdy znak musi być cyfrą HEX
for k in K:
    solver.add(
        Or(
            And(k >= ord('0'), k <= ord('9')),
            And(k >= ord('a'), k <= ord('f'))
        )
    )

# Plaintext
P = [BitVec(f"p_{i}", 8) for i in range(N)]

# Znany prefiks
prefix = b"zeroday{"

for i, c in enumerate(prefix):
    solver.add(P[i] == c)

# Znany sufiks
solver.add(P[31] == ord('}'))

# Alfabet zawartości flagi
alphabet = b"abcdefghijklmnopqrstuvwxyz_!"

for i in range(8, 31):
    solver.add(
        Or(*[P[i] == c for c in alphabet])
    )

# Początkowy state
state = K[0] ^ BitVecVal(0x6d, 8)

# Model deszyfrowania
for i in range(N):
    k = K[(i * 5 + 3) & 31]

    mask = rotl8(
        k + state + BitVecVal(i, 8),
        i & 7
    )

    solver.add(
        P[i] == (BitVecVal(reordered[i], 8) ^ mask)
    )

    state = (
        rotl8(state, i)
        + P[i]
        + K[i & 31]
    )

print("[+] Constraints created")
print("[+] Checking solver...")

# Szukamy kandydatów

MAX_MODELS = 10000
REPORT_INTERVAL = 1000

start = time.perf_counter()
last_report = start

count = 0
unique_plaintexts = set()
unique_hashes = set()

found = False

with open("candidates.csv", "w", newline="") as file:
    writer = csv.writer(file)

    writer.writerow([
        "number",
        "plaintext",
        "key",
        "md5",
        "elapsed"
    ])

    while count < MAX_MODELS:
        result = solver.check()

        if result == unsat:
            print("[+] Entire search space exhausted")
            break

        if result == unknown:
            print("[-] Solver returned UNKNOWN:", solver.reason_unknown())
            break

        model = solver.model()

        key = bytes([
            model.eval(k).as_long()
            for k in K
        ])

        plain = bytes([
            model.eval(p).as_long()
            for p in P
        ])

        digest = hashlib.md5(plain).hexdigest()

        count += 1
        unique_plaintexts.add(plain)
        unique_hashes.add(digest)

        elapsed = time.perf_counter() - start

        writer.writerow([
            count,
            plain.hex(),
            key.decode("ascii"),
            digest,
            round(elapsed, 4)
        ])

        if digest == expected:
            print("\n[+] FLAG FOUND!")
            print("Flag:", plain.decode("ascii"))
            print("Key:", key.decode("ascii"))
            found = True
            break

        # Blokujemy aktualny klucz
        solver.add(Or(*[
            K[i] != model.eval(K[i])
            for i in range(N)
        ]))

        if count % REPORT_INTERVAL == 0:
            now = time.perf_counter()
            interval = now - last_report
            total = now - start

            print(
                f"[{count:5d}] "
                f"Speed: {REPORT_INTERVAL / interval:.2f}/s | "
                f"Total: {count / total:.2f}/s | "
                f"Unique plaintexts: {len(unique_plaintexts)} | "
                f"Unique hashes: {len(unique_hashes)} | "
                f"Elapsed: {total:.2f}s"
            )

            last_report = now

total_time = time.perf_counter() - start

print("\n========== SUMMARY ==========")
print("Models tested:", count)
print("Unique plaintexts:", len(unique_plaintexts))
print("Unique hashes:", len(unique_hashes))
print("Total time:", round(total_time, 2), "seconds")
print("Average speed:", round(count / max(total_time, 0.001), 2), "models/s")
print("Flag found:", found)
print("Candidates saved to candidates.csv")

