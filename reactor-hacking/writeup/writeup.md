# Reactor authentication - writeup

User is presented with a Linux ELF binary called `reactorAuthentication` that
asks for a password before it will reveal the flag.

By loading the binary into a disassembler/decompiler like
[Ghidra](https://ghidra-sre.org/) and inspecting `main`, the key lines are:

```c
std::operator>>((istream *)std::cin,local_88);
// local_88 = raw user input

base64::to_base64[abi:cxx11](local_68,auVar3._0_8_,auVar3._8_8_);
// local_68 = base64 encoding of local_88

std::__cxx11::string::string<>(local_48,"VXJhbml1bUlzVmVyeVl1bW15",&local_91);
// local_48 = hardcoded base64 string to compare against

bVar1 = std::operator==(local_68,local_48);
// the actual password check: encoded input == hardcoded string

if (bVar1) {
  // "Access granted!" + prints local_88 (the original input) as the flag
}
```

Stripped of the string-constructor/destructor noise and stack-canary
boilerplate, the logic is simply:

```cpp
std::string input;
std::cin >> input;

std::string encoded = base64::to_base64(input);

if (encoded == "VXJhbml1bUlzVmVyeVl1bW15") {
    // Access granted! -> print input as the flag
} else {
    // Access denied!
}
```

- `local_88` is the user's raw input.
- `local_68` is `base64::to_base64(local_88)` — the base64 encoding of the input.
- `local_48` is the hardcoded comparison string `"VXJhbml1bUlzVmVyeVl1bW15"`.
- `std::operator==(local_68, local_48)` is the actual password check.

Since base64 is just a reversible encoding, the embedded string
can simply be decoded to recover the required input:

```
$ echo VXJhbml1bUlzVmVyeVl1bW15 | base64 -d
UraniumIsVeryYummy
```

Feeding that back into the binary confirms the solve:

```
$ echo UraniumIsVeryYummy | ./reactorAuthentication
Enter the password:
Access granted!, the flag is "UraniumIsVeryYummy"
```

**Flag:** `UraniumIsVeryYummy`
