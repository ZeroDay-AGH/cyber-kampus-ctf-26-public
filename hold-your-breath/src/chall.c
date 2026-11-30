// O2 Control Terminal
// multi-user TCP server: ./chall [port]   (default 1337)
#include <arpa/inet.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

#define MAX_FILTERS 8
#define LOG_LEN     0x28

struct filter {
    char label[0x20];
    int (*log_func)(const char *msg);   // ship log (server console)
};

static struct filter *filters[MAX_FILTERS];
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

/* ------------------------------------------------------------------ */

static long read_num(int fd)
{
    char buf[16];
    size_t i = 0;

    while (i < sizeof buf - 1) {
        if (read(fd, &buf[i], 1) != 1)
            return -2;
        if (buf[i] == '\n')
            break;
        i++;
    }
    buf[i] = 0;
    return strtol(buf, NULL, 10);
}

static long ask_slot(int fd)
{
    dprintf(fd, "Filter slot (0-%d): ", MAX_FILTERS - 1);
    long i = read_num(fd);
    if (i < 0 || i >= MAX_FILTERS) {
        dprintf(fd, "No such slot.\n");
        return -1;
    }
    return i;
}

static void install_filter(int fd)
{
    long i = ask_slot(fd);
    if (i < 0)
        return;

    struct filter *f = malloc(sizeof *f);
    f->log_func = puts;
    dprintf(fd, "Filter label: ");
    read(fd, f->label, sizeof f->label);

    pthread_mutex_lock(&lock);
    if (filters[i]) {
        pthread_mutex_unlock(&lock);
        free(f);
        dprintf(fd, "Slot occupied.\n");
        return;
    }
    filters[i] = f;
    pthread_mutex_unlock(&lock);
    dprintf(fd, "Filter installed in slot %ld.\n", i);
}

static void status(int fd)
{
    pthread_mutex_lock(&lock);
    dprintf(fd, "=== O2 filter status ===\n");
    for (int i = 0; i < MAX_FILTERS; i++)
        if (filters[i])
            dprintf(fd, "[%d] %s\n", i, filters[i]->label);
    dprintf(fd, "========================\n");
    pthread_mutex_unlock(&lock);
}

static void clean_filter(int fd)
{
    struct filter *f;

    long i = ask_slot(fd);
    if (i < 0)
        return;

    pthread_mutex_lock(&lock);
    f = filters[i];
    pthread_mutex_unlock(&lock);

    if (!f) {
        dprintf(fd, "Slot is empty.\n");
        return;
    }

    dprintf(fd, "Pulling out leaves");
    for (int s = 0; s < 5; s++) {
        sleep(1);
        dprintf(fd, ".");
    }
    dprintf(fd, "\n");

    f->log_func(f->label);
    dprintf(fd, "Filter cleaned. O2 at 100%%.\n");
}

static void eject_filter(int fd)
{
    long i = ask_slot(fd);
    if (i < 0)
        return;

    pthread_mutex_lock(&lock);
    free(filters[i]);
    filters[i] = NULL;
    pthread_mutex_unlock(&lock);
    dprintf(fd, "Old filter ejected into space.\n");
}

static void add_log_entry(int fd)
{
    char *msg = malloc(LOG_LEN);

    dprintf(fd, "Log entry (max %d chars): ", LOG_LEN - 1);
    read(fd, msg, LOG_LEN);
    msg[LOG_LEN - 1] = 0;
    puts(msg);
    dprintf(fd, "Entry logged.\n");
}

/* ------------------------------------------------------------------ */

static void banner(int fd)
{
    dprintf(fd,
        "   ____  ___     ______            __             __\n"
        "  / __ \\|__ \\   / ____/___  ____  / /__________  / /\n"
        " / / / /__/ /  / /   / __ \\/ __ \\/ __/ ___/ __ \\/ / \n"
        "/ /_/ // __/  / /___/ /_/ / / / / /_/ /  / /_/ / /  \n"
        "\\____//____/  \\____/\\____/_/ /_/\\__/_/   \\____/_/   \n"
        "\n"
        "  Life support terminal. Several crewmates may be connected.\n"
        "  Keep the filters clean or nobody breathes.\n\n");
}

static void menu(int fd)
{
    dprintf(fd,
        "---------------------------\n"
        " 1) Install filter\n"
        " 2) Status\n"
        " 3) Clean filter\n"
        " 4) Eject filter\n"
        " 5) Add log entry\n"
        " 6) Disconnect\n"
        "> ");
}

static void *session(void *arg)
{
    int fd = (int)(long)arg;

    banner(fd);
    for (;;) {
        menu(fd);
        switch (read_num(fd)) {
        case 1: install_filter(fd); break;
        case 2: status(fd);         break;
        case 3: clean_filter(fd);   break;
        case 4: eject_filter(fd);   break;
        case 5: add_log_entry(fd);  break;
        case 6:
        case -2: goto out;
        default: dprintf(fd, "Unknown command.\n");
        }
    }
out:
    close(fd);
    return NULL;
}

int main(int argc, char **argv)
{
    int port = argc > 1 ? atoi(argv[1]) : 1337;
    int one = 1;
    struct sockaddr_in addr = {
        .sin_family = AF_INET,
        .sin_port = htons(port),
        .sin_addr.s_addr = htonl(INADDR_ANY),
    };

    signal(SIGPIPE, SIG_IGN);
    setvbuf(stdout, NULL, _IONBF, 0);

    int srv = socket(AF_INET, SOCK_STREAM, 0);
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (bind(srv, (struct sockaddr *)&addr, sizeof addr) < 0 || listen(srv, 64) < 0) {
        perror("bind/listen");
        return 1;
    }
    printf("O2 control listening on port %d\n", port);

    for (;;) {
        int c = accept(srv, NULL, NULL);
        if (c < 0)
            continue;
        pthread_t t;
        if (pthread_create(&t, NULL, session, (void *)(long)c) != 0) {
            close(c);
            continue;
        }
        pthread_detach(t);
    }
}
