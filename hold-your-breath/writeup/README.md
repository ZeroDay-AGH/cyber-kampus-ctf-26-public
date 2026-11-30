# Hold Your Breath — writeup

## Overview

`chall` is its own multi-threaded TCP server: every connection gets a thread, and all of them share one
global array of O2 filters:

```c
struct filter {
    char label[0x20];
    int (*log_func)(const char *msg);   // = puts, ship log (server console)
};
static struct filter *filters[8];
```

`Clean filter` logs `f->label` with `f->log_func`. `Add log entry` reads a message into `malloc(0x28)` and
logs it with `puts`; the message is never freed.

Protections: everything on (PIE, canary, NX, full RELRO), no win function. `libc.so.6` from the server is in
the handout.

Bugs:

1. **libc leak**: `Install filter` reads the label with `read()` (up to 0x20 bytes) and never adds a NUL.
   `Status` prints it with `%s`, so a 0x20-byte label also prints `log_func`, which is the address of `puts`
   in libc.
2. **Race → UAF**: `Clean filter` takes the pointer under the mutex, **unlocks**, "cleans" for 5 seconds,
   and only then calls `f->log_func(f->label)`:

   ```c
   pthread_mutex_lock(&lock);
   f = filters[i];
   pthread_mutex_unlock(&lock);
   ...
   for (int s = 0; s < 5; s++) { sleep(1); dprintf(fd, "."); }   // <- another connection can free f here
   f->log_func(f->label);                                        // <- use after free
   ```

   During those 5 seconds a second connection can `Eject filter` (`free`) and `Add log entry`: the message
   is `malloc(0x28)`, the same size as `struct filter`, so it gets the freed chunk with 0x28 bytes of our
   data. A script needs milliseconds, so the race is effectively deterministic.

`f->label` is the start of the chunk, so after the reclaim the call is `system(<our first bytes>)`.

## Solution

Two connections: `c1` (server fd 4, fd 3 is the listening socket) and `c2` (fd 5).

1. `c1`: `Install filter` → slot 0, label of exactly 0x20 bytes. `Status` → the bytes after the label are
   `puts` → libc base.
2. `c1`: `Clean filter` → slot 0. It prints `Pulling out leaves` and sleeps 5 s, holding `f`.
3. `c2` (within those 5 s): `Eject filter` → slot 0, then `Add log entry`:

   ```
   b"sh <&4 >&4 2>&4".ljust(0x20, b"\0") + p64(system)
   ```

   `add_log_entry` sets the last byte (`msg[0x27]`) to `\0`, but that is the top byte of the address,
   which is `0x00` anyway.

4. When the sleep ends, `c1` calls `system("sh <&4 >&4 2>&4")` → a shell on `c1`'s socket. Without a
   shell, `cat flag.txt >&4` works the same way.

Full script: [`solve.py`](solve.py). Run it from `writeup/`: `python3 solve.py` (starts `../src/chall` with
the system libc) or `python3 solve.py REMOTE` (for an instance set `HOST`, `PORT = 443`, `SSL = True`).

Flag: `zeroday{h0ld_y0ur_br34th_4nd_y0ur_p01nt3rs}`

## Notes for organizers

### Key ideas

- **Check-then-use across a lock**: the mutex protects the array, not the object. Once it is released, `f`
  is a stale copy.
- **Widening the window**: real races are often made reliable by finding a slow operation between check
  and use. Here it is an explicit 5-second "cleaning", visible as dots.
- **tcache reuse**: same size class (`0x30`), `free` + `malloc` in the same thread (`c2`) → same chunk.
- **The missing `free` matters**: if the message were freed after logging, the chunk would go back to tcache
  and its first 16 bytes (the command) would be overwritten by tcache pointers.
- **Function pointer + first argument**: we control both the pointer and the string it gets, so
  `system` is enough. No ROP needed.

### Hints (gentlest first)

1. "The banner says several crewmates may be connected at the same time. Try two `ncat` windows."
2. "Look at `clean_filter()`: what can happen to `f` between the unlock and `f->log_func(...)`?"
3. "How big is the log message in `add_log_entry`? How big is `struct filter`? Free a filter while another
   connection is cleaning it, then add a log entry."
4. "What does `Status` print for a 32-byte label? What would `system` do with `f->label`?"

### Common problems

- Doing everything over one connection: after `Eject`, the slot is `NULL` and `Clean` refuses it.
- Typing step 3 by hand: freeing the filter within 5 s works over `ncat` and is a good experiment (the
  server still calls `puts`, but logs tcache garbage instead of the label). The final payload has
  non-printable bytes, so the exploit itself needs a script.
- `io.interactive()` with closed stdin (e.g. `< /dev/null` in CI) exits before the 5 s pass and nothing
  shows up; send commands with `sendline` and read with `recvuntil` instead.
- `system("/bin/sh >&4")` only redirects stdout: the shell reads commands from the server's stdin and
  seems dead. Redirect stdin too (`<&4`).
- Using the local libc for remote offsets: use `libc.so.6` from the handout (`pwninit`, or
  `./ld-linux-x86-64.so.2 --library-path . ./chall` to run it locally with the right libc).
- `system` output goes to the server's stdout, not the player: redirect it to the socket (`>&4`). If other
  connections were opened earlier, the fd is higher.
- About 1% of server starts put a `0x00` byte inside the address of `puts`, so the `%s` leak is cut short
  (`solve.py` checks for 6 bytes). The same process keeps the same addresses: restart the instance (or crash
  it, the container restarts it with new ASLR) and try again.
- A wrong pointer crashes the whole server (one process). The container restarts it in about 1 s with new
  ASLR, so leaks from before the crash are useless.
- Rebuilding: the Makefile copies `libc.so.6` from `ubuntu:24.04` **before** `apt-get` (installing gcc can
  upgrade libc6). If the `ubuntu:24.04` tag is re-pulled, run `make release` again.
- The instance is behind TLS: `ncat --ssl <host> 443`, in pwntools `remote(host, 443, ssl=True)`.
