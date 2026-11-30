"""Python mirrors of the ROM's crypto, used by the build to produce ciphertext."""
M = 0xFFFFFFFF
K1_INIT, K2_INIT = 0x243F6A88, 0x85A308D3


def rotl(v, r):
    return ((v << r) | (v >> (32 - r))) & M


def derive_key(lanes):
    """lanes: [(l1, l2) per crate id] at the moment the player steps onto the exit."""
    k1, k2 = K1_INIT, K2_INIT
    for l1, l2 in lanes:
        k1 = (rotl(k1 ^ l1, 5) * 0x9E3779B1) & M
        k2 = ((((k2 + l2) & M) * 0x85EBCA77) & M) ^ (k1 >> 15)
    for _ in range(16):
        k1 = (k1 + k2) & M
        k2 = rotl(k2, 9) ^ k1
        k1 = (k1 * 0x2C1B3C6D + 0x297A2D39) & M
    return k1, k2


def flag_stream(k1, k2, n):
    out = []
    for _ in range(n):
        k1 = (k1 + 0x6D2B79F5) & M
        k2 = ((k2 ^ k1) * 0x85EBCA6B) & M
        k2 ^= k2 >> 13
        out.append(((k1 ^ k2) >> 24) & 0xFF)
    return bytes(out)


def region_stream(seed, n):
    s = seed
    out = []
    for _ in range(n):
        s = (s * 1103515245 + 12345) & M
        out.append((s >> 16) & 0xFF)
    return bytes(out)
