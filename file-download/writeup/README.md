# Writeup File Download

## Solution

### 1. Run gitleaks with default settings: nothing found

```bash
gitleaks detect --source . -v
```

```
INF 28 commits scanned.
INF no leaks found
```

Gitleaks only scans commits reachable from branches and tags, and the flag
is not in any of them.

### 2. Run gitleaks including the reflog: still nothing found

```bash
gitleaks detect --source . --log-opts="--reflog" -v
```

```
INF 31 commits scanned.
INF no leaks found
```

Still no findings, but notice the number changed: **28 -> 31**. The reflog
contains **3 commits that are not part of any branch**. The scanner saw them
but has no rule that matches their content.

### 3. Identify the 3 hidden commits (compare commit lists with grep)

Dump the commit IDs reachable from refs, and every commit ID the reflog
knows about, into two files:

```bash
git rev-list --all > all_ids.txt                       # commits on branches/tags
git reflog --format=%H | sort -u > reflog_ids.txt      # commits seen by the reflog

wc -l all_ids.txt reflog_ids.txt
#   29 all_ids.txt
#   32 reflog_ids.txt
```

Now keep only the reflog IDs that are **not** in the first list:

```bash
grep -v -F -f all_ids.txt reflog_ids.txt > hidden_ids.txt
cat hidden_ids.txt
```

```
5555027e02367b33143372cea1ecd43913ab98a1
7626fca4be350ac551d8b28259a045564120077d
82515721f3ae388cb576f4a5dc23103e28d4551f
```

Exactly 3 commits, matching the 28 -> 31 difference.

### 4. Inspect the three commits

```bash
git show $(cat hidden_ids.txt)
```

This prints all three commits in full (author, message and diff):

```
commit 5555027...   WIP mirror tests          -> adds tests/test_mirrors.py
commit 7626fca...   WIP: private mirror auth token (obfuscated)

    Don't want the raw token sitting in the repo so it is just xor-ed with
    'cybercampus' and stored as hex in config/mirror_token.hex.
    TODO move to CI secret before merging.

    +++ b/config/mirror_token.hex
    +191c100a160218161744073c115316065313142f1b40154a103a1453130a4301001e

commit 8251572...   Start mirror support      -> adds fdd/mirrors.py, config/mirrors.json
```

Commit `7626fca` adds `config/mirror_token.hex`, and its message tells you the
token is just XOR'd with the key `cybercampus` and stored as hex. The hex string is the `+` line in the diff.

### 5. Decode

```python
h = "191c100a160218161744073c115316065313142f1b40154a103a1453130a4301001e"
key = b"cybercampus"
print(bytes(b ^ key[i % len(key)] for i, b in enumerate(bytes.fromhex(h))).decode())
# zeroday{g1t_h1st0ry_n3v3r_f0rg3ts}
```

Alternative using **CyberChef:** `From Hex` -> `XOR` with key `cybercampus`, and set the key
format dropdown to **UTF8**. 
