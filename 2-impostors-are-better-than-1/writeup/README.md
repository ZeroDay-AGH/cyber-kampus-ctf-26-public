# Two impostors are better than one - solution

## First part

First program to decompile and understand is a `.dll` library written in .NET.

```bash
󰍟 file among_us.dll
among_us.dll: PE32 executable for MS Windows 4.00 (console), Intel i386 Mono/.Net assembly, 3 sections
```

So the user would need to inspect it through programs such as ILSpy. There are 5 functions named stragely and the Main function. The user would need to understand what those functions do and decode a hardcoded domain and password. This would be needed to access second part of this challenge. Below one can find what each funtion is doing:

- `aa` - Rail Fence Cipher Decoder
- `aaa` - Downloads a file from given website
- `aaaa` - Extracts a file from an encrypted ZIP archive (password needed)
- `aaaaa` - Runs the given program

Now the user should decode all strings and download next stage from domain `https://anotherone.kliprmimo.com/another_one.zip`.

## Second part

#TODO zmienic wszystkie hashe i zdjecia na nowe

After downloading `.zip` file, user needs to unzip it using password found in the first part - `infected`.

First thing, a user should do is to find out what type of file is the extracted file.

```bash
󰍟 file another_one.exe
another_one.exe: ELF 64-bit LSB shared object, x86-64, version 1 (SYSV), BuildID[sha1]=959ef0831fd6f048a3fca85c1b226007c3a22438, for GNU/Linux 3.2.0, statically linked, no section header
```

So it's a Linux binary. We should find out whether it's encrypted or compressed. We can use an app - *Detect It Easy* for this task:

![die](photos/die.png)

The binary is packed using [UPX](https://upx.github.io). After unpacking it using their official tool, we can begin analysis.

```
upx.exe -d another_one.exe -o unpacked.exe
```

The main function of this app is `FUN_00101a2d`. From this function one can explore other functions to understand their functionalities. Without too deep analysis, below are shown what each function does:

- `FUN_0010172e` - Base64 decoder
- `FUN_00101945` - Converts string to hex
- `FUN_0010147d` - Calculates md5 sum of the given string
- `FUN_001011b9` - Rotates left by 8 bits

In high level this app:

1. Takes a key from user
2. Decodes first base64 string - let's call it *SECRET*
3. Takes first 8 bytes from *SECRET* - let's call this variable *secret*
4. Performs XOR operation on user given password and *secret* and calculates MD5 sum of it
5. Reorders decoded cipher using hardcoded array
6. Performs several mathematical operations (see code below) on a cipher to calculate flag
7. Computes the hash of the flag to check whether it is correct
8. Returns a message whether it was correct or no

Code from 6th step:
```c
state = *key_hash_hex ^ 0x6d;
for (j = 0; (int)j < 0x20; j = j + 1) {
    k = key_hash_hex[j * 5 + 3 & 0x1f];
    mask = rotl8(j + (uint)k + (uint)state & 0xff,j & 7);
    plain[(int)j] = reordered[(int)j] ^ mask;
    cVar1 = rotl8(state,j);
    state = key_hash_hex[j & 0x1f] + cVar1 + plain[(int)j];
}
```

The hard part was to understand mathematical operations, understand the functions found in the code. The hardest part was however how to get to the flag. User cannot calculate it backwards, due to the MD5 operation. So he can only have hash and operate on it. There are several solutions to this task, the writeup shows how to solve it using Z3. Having enough knowledge about how the flag looks like and about the operations executed on cipher we can use it to build a script to solve it. See [solution](solve.py) here.

### Hints

1. The flag is 32 bytes long
2. Flag is built like `zeroday{[a-z_!]}`

### Extra Super Hint to get anyone solve that (probably)

1. Input is 8 bytes long
