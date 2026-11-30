// !sus
// gcc -O0 -fno-stack-protector -no-pie -fcf-protection=none -o chall chall.c
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#define CODE_IMPOSTOR  0x73757321   // "sus!"
#define STATUS_DEAD    0xdeadb0d1

struct scan {
    char name[32];
    unsigned int access_code;
    unsigned int body_status;
    char notes[16];
};

static void setup(void)
{
    setvbuf(stdin, NULL, _IONBF, 0);
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    alarm(300);
}

static void banner(void)
{
    puts("   ___________________________");
    puts("  |      MEDBAY  SCANNER      |");
    puts("  |___________________________|");
    puts("        \\     ( o )     /");
    puts("         \\   /|   |\\   /");
    puts("          \\___|___|___/");
    puts("");
    puts("  Only crewmates pass the scan.");
    puts("");
}

static void win(void)
{
    char flag[128];
    int fd = open("flag.txt", O_RDONLY);
    if (fd < 0) {
        puts("flag.txt not found. Exploit works locally, now try it on the remote instance!");
        exit(1);
    }
    ssize_t n = read(fd, flag, sizeof(flag));
    close(fd);
    puts("\n  [!] SCAN RESULT: IMPOSTOR. Nobody is going to believe this...");
    if (n > 0)
        write(1, flag, n);
    exit(0);
}

int main(void)
{
    struct scan s = {
        .access_code = 0x00000000,
        .body_status = 0x00a1173e,
    };

    setup();
    banner();

    printf("Step onto the scanner and state your name: ");
    if (scanf("%s", s.name) != 1)
        return 0;

    printf("\nScanning %s...\n", s.name);
    printf("  Access code : 0x%08x\n", s.access_code);
    printf("  Body status : 0x%08x\n\n", s.body_status);

    if (s.access_code == CODE_IMPOSTOR)
        puts("  [+] Access code accepted.");
    else
        puts("  [-] Access code rejected.");

    if (s.body_status == STATUS_DEAD)
        puts("  [+] Body status: dead body?!");
    else
        puts("  [-] Body status: alive and well.");

    if (s.access_code == CODE_IMPOSTOR && s.body_status == STATUS_DEAD)
        win();

    puts("\n  Scan complete. You are a crewmate. Go do your tasks.");
    exit(0);
}
