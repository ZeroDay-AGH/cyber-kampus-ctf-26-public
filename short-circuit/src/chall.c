// Short Circuit
// gcc -O0 -fno-stack-protector -fPIE -pie -fcf-protection=none -o chall chall.c
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static const char *colors[4] = { "red", "blue", "yellow", "pink" };

static void setup(void)
{
    setvbuf(stdin, NULL, _IONBF, 0);
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    alarm(300);
}

static void banner(void)
{
    puts("   _____________________________");
    puts("  |  [0]==\\      /=====[0]      |");
    puts("  |  [1]===\\====/======[1]      |");
    puts("  |  [2]====X==========[2]      |");
    puts("  |  [3]===/  \\========[3]      |");
    puts("  |_____________________________|");
    puts("");
    puts("  The wires in this panel are a mess.");
    puts("  Wires 0-3, values in hex.");
    puts("");
}

void reroute_power(void)
{
    char flag[128];
    int fd = open("flag.txt", O_RDONLY);
    if (fd < 0) {
        puts("flag.txt not found. Exploit works locally, now try it on the remote instance!");
        exit(1);
    }
    ssize_t n = read(fd, flag, sizeof(flag));
    close(fd);
    puts("\n  [!] Power rerouted. The lights flicker...");
    if (n > 0)
        write(1, flag, n);
    exit(0);
}

static long read_long(void)
{
    char buf[32];
    if (!fgets(buf, sizeof(buf), stdin))
        exit(0);
    return strtol(buf, NULL, 10);
}

static unsigned long read_hex(void)
{
    char buf[32];
    if (!fgets(buf, sizeof(buf), stdin))
        exit(0);
    return strtoul(buf, NULL, 16);
}

static void inspect_wire(unsigned long *wires)
{
    printf("Wire #: ");
    long idx = read_long();
    printf("wire[%ld] = 0x%lx\n", idx, wires[idx]);
}

static void connect_wire(unsigned long *wires)
{
    printf("Wire #: ");
    long idx = read_long();
    printf("Connect to (hex): ");
    wires[idx] = read_hex();
    printf("wire[%ld] -> 0x%lx\n", idx, wires[idx]);
}

static void show_panel(unsigned long *wires)
{
    for (int i = 0; i < 4; i++)
        printf("wire[%d] (%s) = 0x%lx\n", i, colors[i], wires[i]);
}

static void fix_wiring(void)
{
    unsigned long wires[4] = { 0xff0000, 0x0000ff, 0xffff00, 0xff00ff };

    for (;;) {
        puts("---------------------------");
        puts(" 1) Inspect wire");
        puts(" 2) Connect wire");
        puts(" 3) Close panel");
        printf("> ");

        switch (read_long()) {
        case 1:
            inspect_wire(wires);
            break;
        case 2:
            connect_wire(wires);
            break;
        case 3:
            show_panel(wires);
            puts("Closing the panel...");
            return;
        default:
            puts("Unknown option.");
        }
    }
}

int main(void)
{
    setup();
    banner();
    fix_wiring();
    puts("Task complete. Nothing happened.");
    return 0;
}
