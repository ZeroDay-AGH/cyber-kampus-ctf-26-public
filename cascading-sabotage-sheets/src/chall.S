.intel_syntax noprefix
.code16
.arch i8086
.section .text
.global _start

# Flat 8086 image at 0x100. Input remains 16 ASCII characters, processed as
# eight words. Two round records are 50 bytes each; BP advances between them.
_start:
    mov bp, OFFSET tables
    mov dx, 0x61d3
dispatch:
    cmp dx, 0x61d3
    je collect
    cmp dx, 0xb42e
    jne dispatch_mix
    jmp prepare_round
dispatch_mix:
    cmp dx, 0x37a9
    jne dispatch_check
    jmp transform
dispatch_check:
    cmp dx, 0xec05
    jne dispatch_output
    jmp verify
dispatch_output:
    cmp dx, 0x8f72
    jne dispatch
    jmp reveal
collect:
    cmp BYTE PTR [0x2101], 1
    jne collect
    cmp BYTE PTR [0x2102], 16
    je input_ready
    jmp rejected
input_ready:
    mov si, 0x2110
    xor bx, bx
copy_key:
    mov ax, [si]
    mov [bx+0x500], ax
    mov [bx+0x520], ax
    add si, 2
    add bx, 2
    cmp bx, 16
    jne copy_key
    mov WORD PTR [0x5a0], 0
    mov BYTE PTR [0x5b0], 1
    mov dx, 0xb42e
    jmp dispatch
prepare_round:
    xor si, si
    mov cx, 3
    mov dx, 0x37a9
    jmp dispatch
transform:
    mov dx, [bp+48]
    xor dx, 0xd3d3
mix_word:
    mov ax, [si+0x520]
    xor ax, dx
    mov bx, [bp+si+16]
    xor bx, 0x6d6d
    xor ax, bx
    rol ax, cl
    mov bx, [bp+si+32]
    sub bx, 0x3737
    add ax, bx
    mov bx, [bp+si]
    xor bx, 0xa7a7
    mov [bx+0x540], ax
    mov dx, ax
    add si, 2
    cmp si, 16
    jne mix_word
    jmp round_done
    .byte 0xe8, 0xb8, 0xea, 0xff, 0x00
round_done:
    xor si, si
copy_round:
    mov ax, [si+0x540]
    mov [si+0x520], ax
    add si, 2
    cmp si, 16
    jne copy_round
    inc WORD PTR [0x5a0]
    add bp, 50
    cmp WORD PTR [0x5a0], 2
    je rounds_done
    mov dx, 0xb42e
    jmp dispatch
rounds_done:
    mov dx, 0xec05
    jmp dispatch
verify:
    xor si, si
    xor dx, dx
compare_word:
    mov ax, [bp+si]
    xor ax, 0x5151
    xor ax, [si+0x520]
    or dx, ax
    add si, 2
    cmp si, 16
    jne compare_word
    test dx, dx
    jne rejected
    mov dx, 0x8f72
    jmp dispatch
rejected:
    mov BYTE PTR [0x5b0], 2
    jmp stopped
reveal:
    xor si, si
    mov cx, [bp+18]
    mov dx, [bp+20]
    mov di, 0x126b
decrypt_word:
    mov bx, si
    and bx, 15
    mov ax, [bx+0x500]
    rol ax, 1
    rol ax, 1
    rol ax, 1
    xor ax, [bp+si+22]
    xor ax, dx
    sub ax, di
    mov [si+0x560], ax
    mov dx, [bp+si+22]
    add di, 0x27
    add si, 2
    dec cx
    jnz decrypt_word
    mov BYTE PTR [0x5b0], 3
stopped:
    jmp stopped

tables:
    .include "tables.inc"
