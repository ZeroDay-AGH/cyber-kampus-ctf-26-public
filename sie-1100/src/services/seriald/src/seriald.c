/*
 * seriald - serial-to-Ethernet converter daemon (single port)
 *
 * Runs as root: it owns the serial character device, performs termios
 * configuration on it, and multiplexes that single tty across every client
 * connected to its local control socket.
 *
 * The byte path is a dumb pipe in both directions. seriald does not frame,
 * parse, or interpret the data it carries; there is no protocol on the
 * data path.
 *
 * Build: see ../build.sh
 */

#define _GNU_SOURCE

#include <errno.h>
#include <alloca.h>
#include <fcntl.h>
#include <pwd.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/un.h>

#define SERIALD_VERSION "1.4.2"
#define MODEL_ID "SIE-1100"

/* Default control socket path. Overridable with SERIALD_SOCKET. */
#define DEFAULT_SOCKET_PATH "/run/seriald/control.sock"

/* Default configuration file. Overridable with SERIALD_CONFIG. */
#define DEFAULT_CONFIG_PATH "/data/seriald/port.cfg"

/* Default operational log. Overridable with SERIALD_LOG. */
#define DEFAULT_LOG_PATH "/var/log/seriald.log"

/* Maximum number of concurrent control clients. */
#define MAX_CLIENTS 16

/* Size of the per-write staging area on the serial write path. */
#define STAGING_SIZE 512

/*
 * On-disk configuration record.
 *
 * The file is the vendor's binary configuration image: a small fixed
 * header (magic, format version, payload length, CRC32 over the payload)
 * followed by the daemon's own settings struct. The header fields are
 * checked on load; the settings inside are trusted as the administrator
 * left them, exactly as the management console wrote them.
 */
#define CFG_MAGIC   "SRL1"
#define CFG_VERSION 1u

struct cfg_file_header {
    char     magic[4];    /* "SRL1" */
    uint32_t version;     /* format version, little-endian */
    uint32_t len;         /* payload length */
    uint32_t crc32;       /* CRC32 (IEEE 802.3) over the payload */
};

/* The payload layout matches the daemon's in-memory settings struct. */
struct port_cfg {
    int32_t  baud;
    uint8_t  data_bits;
    uint8_t  parity;
    uint8_t  stop_bits;
    uint8_t  port_enabled;
    int32_t  buf_rx;
    int32_t  buf_tx;
};

/* The compiled-in default configuration. */
static const struct port_cfg default_cfg = {
    .baud        = 115200,
    .data_bits   = 8,
    .parity      = 0,      /* 0=none 1=odd 2=even */
    .stop_bits   = 1,
    .port_enabled = 1,
    .buf_rx      = 512,
    .buf_tx      = 512,
};

/* Live configuration, reloaded from disk. */
static struct port_cfg g_cfg = {
    .baud        = 115200,
    .data_bits   = 8,
    .parity      = 0,
    .stop_bits   = 1,
    .port_enabled = 1,
    .buf_rx      = 512,
    .buf_tx      = 512,
};

/* The serial character device seriald owns. */
static int g_tty_fd = -1;

/* Operational log file (-1 when it could not be opened). */
static int g_log_fd = -1;

/* uid/gid of the unprivileged management account, for control-socket
 * access: the socket is group-owned by management, and the peer
 * credential check admits root and that account. */
static uid_t g_mgmt_uid = 1000;
static gid_t g_mgmt_gid = 1000;

/* Byte counters, visible through the status control operation. */
static unsigned long long g_rx_bytes = 0;
static unsigned long long g_tx_bytes = 0;

static volatile sig_atomic_t g_running = 1;

/* ------------------------------------------------------------------ */
/* CRC32 (IEEE 802.3, polynomial 0xEDB88320), table-driven.           */
/* ------------------------------------------------------------------ */

static uint32_t crc32_table[256];
static int crc32_ready = 0;

static void crc32_init(void)
{
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t c = i;
        for (int k = 0; k < 8; k++)
            c = (c & 1) ? (0xEDB88320u ^ (c >> 1)) : (c >> 1);
        crc32_table[i] = c;
    }
    crc32_ready = 1;
}

static uint32_t crc32_buf(const void *data, size_t len)
{
    const uint8_t *p = data;
    uint32_t c = 0xFFFFFFFFu;

    if (!crc32_ready)
        crc32_init();
    for (size_t i = 0; i < len; i++)
        c = crc32_table[(c ^ p[i]) & 0xFF] ^ (c >> 8);
    return c ^ 0xFFFFFFFFu;
}

/* ------------------------------------------------------------------ */
/* Logging: stderr, the operational log file, and an in-memory ring   */
/* the management worker reads back through the control socket.       */
/* ------------------------------------------------------------------ */

#define LOG_RING_ENTRIES 64
#define LOG_LINE_MAX 160

static char log_ring[LOG_RING_ENTRIES][LOG_LINE_MAX];
static int log_ring_next = 0;
static int log_ring_count = 0;

static void log_msg(const char *level, const char *fmt, ...)
{
    char line[LOG_LINE_MAX];
    char stamp[32];
    va_list ap;
    time_t now;
    struct tm tmv;

    time(&now);
    localtime_r(&now, &tmv);
    strftime(stamp, sizeof(stamp), "%Y-%m-%d %H:%M:%S", &tmv);

    va_start(ap, fmt);
    vsnprintf(line, sizeof(line), fmt, ap);
    va_end(ap);

    fprintf(stderr, "[seriald] %s: %s\n", level, line);
    fflush(stderr);

    if (g_log_fd >= 0) {
        char file_line[LOG_LINE_MAX + 40];
        int n = snprintf(file_line, sizeof(file_line), "%s [%s] %s\n",
                         stamp, level, line);
        if (n > 0)
            (void)write(g_log_fd, file_line, (size_t)n);
    }

    snprintf(log_ring[log_ring_next], LOG_LINE_MAX, "%s [%s] %s",
             stamp, level, line);
    log_ring_next = (log_ring_next + 1) % LOG_RING_ENTRIES;
    if (log_ring_count < LOG_RING_ENTRIES)
        log_ring_count++;
}

static void on_signal(int sig)
{
    (void)sig;
    g_running = 0;
}

/*
 * Detach from the controlling terminal's session so the daemon is not
 * killed when the shell that started it goes away.
 *
 * The appliance starts the services as background jobs from the init
 * script. When that script exits, the shell sends SIGHUP to its jobs,
 * and the default action for SIGHUP is to terminate. Ignoring SIGHUP
 * covers the case where the daemon is still in the shell's process
 * group; setsid() additionally gives it a session of its own, so it
 * survives a terminal hangup too.
 */
static void detach_from_terminal(void)
{
    struct sigaction sa;

    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = SIG_IGN;
    sigaction(SIGHUP, &sa, NULL);

    if (setsid() < 0) {
        /* Not fatal: already a session leader, or the kernel refused.
         * The SIGHUP ignore above is the part that matters. */
        log_msg("WARN", "setsid failed: %s", strerror(errno));
    }
}

/*
 * Read the configuration file. The file is the authoritative state for the
 * port parameters. The header is validated; the settings values are taken
 * as they are found on disk.
 */
static int load_config(const char *path)
{
    FILE *f = fopen(path, "rb");
    struct cfg_file_header hdr;
    struct port_cfg tmp;
    uint8_t payload[sizeof(struct port_cfg)];
    uint32_t crc;

    if (!f) {
        log_msg("WARN", "cannot open %s: %s", path, strerror(errno));
        g_cfg = default_cfg;
        return -1;
    }

    memset(&hdr, 0, sizeof(hdr));
    if (fread(&hdr, sizeof(hdr), 1, f) != 1) {
        log_msg("WARN", "short read on %s header, using defaults", path);
        fclose(f);
        g_cfg = default_cfg;
        return -1;
    }

    if (memcmp(hdr.magic, CFG_MAGIC, 4) != 0 || hdr.version != CFG_VERSION ||
        hdr.len != sizeof(payload)) {
        log_msg("WARN", "%s: not a valid configuration image, using defaults", path);
        fclose(f);
        g_cfg = default_cfg;
        return -1;
    }

    if (fread(payload, 1, sizeof(payload), f) != sizeof(payload)) {
        log_msg("WARN", "short read on %s payload, using defaults", path);
        fclose(f);
        g_cfg = default_cfg;
        return -1;
    }
    fclose(f);

    crc = crc32_buf(payload, sizeof(payload));
    if (crc != hdr.crc32) {
        log_msg("WARN", "%s: checksum mismatch, using defaults", path);
        g_cfg = default_cfg;
        return -1;
    }

    memcpy(&tmp, payload, sizeof(tmp));
    g_cfg = tmp;
    log_msg("INFO", "loaded config baud=%d bits=%u parity=%u stop=%u port=%s buf_rx=%d buf_tx=%d",
            g_cfg.baud, g_cfg.data_bits, g_cfg.parity, g_cfg.stop_bits,
            g_cfg.port_enabled ? "up" : "down", g_cfg.buf_rx, g_cfg.buf_tx);
    return 0;
}

static speed_t baud_to_speed(int32_t baud)
{
    switch (baud) {
    case 9600:   return B9600;
    case 19200:  return B19200;
    case 38400:  return B38400;
    case 57600:  return B57600;
    case 115200: return B115200;
    case 230400: return B230400;
    default:     return B115200;
    }
}

static void apply_termios(int fd)
{
    struct termios tio;

    if (tcgetattr(fd, &tio) != 0) {
        log_msg("WARN", "tcgetattr: %s", strerror(errno));
        return;
    }

    cfmakeraw(&tio);
    tio.c_cflag |= CLOCAL | CREAD;
    tio.c_cflag &= (unsigned)~CRTSCTS;

    speed_t sp = baud_to_speed(g_cfg.baud);
    cfsetispeed(&tio, sp);
    cfsetospeed(&tio, sp);

    /* data bits */
    tio.c_cflag &= (unsigned)~CSIZE;
    switch (g_cfg.data_bits) {
    case 5:  tio.c_cflag |= CS5; break;
    case 6:  tio.c_cflag |= CS6; break;
    case 7:  tio.c_cflag |= CS7; break;
    default: tio.c_cflag |= CS8; break;
    }

    /* parity */
    tio.c_cflag &= (unsigned)~(PARENB | PARODD);
    if (g_cfg.parity == 1)
        tio.c_cflag |= PARENB | PARODD;
    else if (g_cfg.parity == 2)
        tio.c_cflag |= PARENB;

    /* stop bits */
    if (g_cfg.stop_bits == 2)
        tio.c_cflag |= CSTOPB;
    else
        tio.c_cflag &= (unsigned)~CSTOPB;

    tio.c_cc[VMIN]  = 0;
    tio.c_cc[VTIME] = 10;

    if (tcsetattr(fd, TCSANOW, &tio) != 0)
        log_msg("WARN", "tcsetattr: %s", strerror(errno));
    else
        log_msg("INFO", "termios applied baud=%d", g_cfg.baud);
}

/* Forward declaration. handle_client_input() sits above handle_write(). */
static void handle_write(const uint8_t *data, size_t len);

/*
 * Write bytes out to the serial device.
 *
 * This is the serial write path. The amount staged per call is taken from
 * the configured transmit buffer size.
 */
static int write_to_tty(const uint8_t *data, size_t len)
{
    size_t off = 0;

    while (off < len) {
        ssize_t w = write(g_tty_fd, data + off, len - off);
        if (w < 0) {
            if (errno == EINTR)
                continue;
            return -1;
        }
        off += (size_t)w;
    }
    g_tx_bytes += (unsigned long long)len;
    return 0;
}

/*
 * Control channel.
 *
 * The control socket carries a raw byte stream destined for the serial
 * port. Short control escapes are recognised only at the head of a
 * client's stream, before any serial data has passed, so the byte path
 * stays a dumb pipe:
 *
 *   \x01r   re-read the configuration file and re-apply the serial settings
 *   \x01s   reply with a status line (byte counters, port state, config)
 *   \x01l   reply with the daemon's recent log lines
 *
 * Access is restricted with socket permissions and a peer-credential
 * check: root and the management account may connect, nobody else.
 */
#define CTRL_HEAD 0x01

/* Per-connection state. */
struct client {
    int      fd;
    /* 0 = awaiting possible escape, 1 = head byte seen, awaiting op. */
    uint8_t  ctrl_state;
    /* Non-zero once serial data has passed: escapes are not matched. */
    uint8_t  data_seen;
};

/* Re-read the configuration file and re-apply the serial parameters. */
static void reload_config(const char *cfg_path)
{
    log_msg("INFO", "reload requested");
    load_config(cfg_path);
    if (g_tty_fd >= 0)
        apply_termios(g_tty_fd);
}

static void send_all(int fd, const char *buf, size_t len)
{
    size_t off = 0;
    while (off < len) {
        ssize_t w = write(fd, buf + off, len - off);
        if (w < 0) {
            if (errno == EINTR)
                continue;
            return;
        }
        off += (size_t)w;
    }
}

/* Reply to \x01s: byte counters, port state, and the live config. */
static void send_status(struct client *c)
{
    char buf[1024];
    int n = snprintf(buf, sizeof(buf),
        "{\"rx_bytes\":%llu,\"tx_bytes\":%llu,"
        "\"port\":\"%s\",\"baud\":%d,\"data_bits\":%u,"
        "\"parity\":%u,\"stop_bits\":%u,\"buf_rx\":%d,\"buf_tx\":%d}\n",
        g_rx_bytes, g_tx_bytes,
        g_cfg.port_enabled ? "up" : "down",
        g_cfg.baud, g_cfg.data_bits, g_cfg.parity, g_cfg.stop_bits,
        g_cfg.buf_rx, g_cfg.buf_tx);
    if (n > 0)
        send_all(c->fd, buf, (size_t)n);
}

/* Reply to \x01l: the ring buffer of recent daemon log lines. */
static void send_logs(struct client *c)
{
    static char buf[LOG_RING_ENTRIES * (LOG_LINE_MAX + 8)];
    size_t off = 0;

    off += (size_t)snprintf(buf + off, sizeof(buf) - off, "{\"logs\":[");
    for (int i = 0; i < log_ring_count; i++) {
        int idx = (log_ring_next - log_ring_count + i + LOG_RING_ENTRIES)
                  % LOG_RING_ENTRIES;
        const char *line = log_ring[idx];
        off += (size_t)snprintf(buf + off, sizeof(buf) - off, "%s\"",
                                i > 0 ? "," : "");
        for (const char *p = line; *p && off < sizeof(buf) - 8; p++) {
            if (*p == '"' || *p == '\\')
                buf[off++] = '\\';
            buf[off++] = *p;
        }
        off += (size_t)snprintf(buf + off, sizeof(buf) - off, "\"");
    }
    snprintf(buf + off, sizeof(buf) - off, "]}\n");
    send_all(c->fd, buf, strlen(buf));
}

/*
 * Match a control escape at the head of the stream. Returns the number of
 * input bytes consumed by the escape and, when a complete one matched, the
 * operation character. On a partial match the state is kept on the client;
 * on a definite non-match the bytes are left to be treated as serial data.
 */
static size_t match_ctrl(struct client *c, const uint8_t *data, size_t len,
                         char *op)
{
    size_t off = 0;

    *op = 0;
    while (off < len) {
        uint8_t b = data[off];
        if (c->ctrl_state == 0) {
            if (b != CTRL_HEAD)
                break;
            c->ctrl_state = 1;
            off++;
        } else {
            if (b == 'r' || b == 's' || b == 'l') {
                *op = (char)b;
                c->ctrl_state = 0;
                off++;
                break;
            }
            /* Not an escape. Re-examine this byte as a fresh head byte. */
            c->ctrl_state = 0;
            if (b == CTRL_HEAD) {
                c->ctrl_state = 1;
                off++;
            } else {
                break;
            }
        }
    }
    return off;
}

/*
 * Handle bytes received from a control client.
 *
 * Control escapes are matched only before any serial data has passed on
 * the connection. Once the connection has carried serial data, everything
 * that follows is serial data too, so the byte path stays a dumb pipe.
 */
static void handle_client_input(struct client *c, const uint8_t *data,
                                size_t len, const char *cfg_path)
{
    size_t off = 0;

    if (!c->data_seen) {
        char op;
        off = match_ctrl(c, data, len, &op);
        if (op == 'r') {
            reload_config(cfg_path);
            c->data_seen = 1;
        } else if (op == 's') {
            send_status(c);
            c->data_seen = 1;
        } else if (op == 'l') {
            send_logs(c);
            c->data_seen = 1;
        }
    }

    if (off < len) {
        c->data_seen = 1;
        handle_write(data + off, len - off);
    }
}

/*
 * Handle a chunk of data received from a control client. The bytes are
 * destined for the serial port.
 *
 * The staging area is a fixed-size compile-time constant. The number of
 * bytes staged into it is taken from the configured transmit buffer size,
 * which is not related to the size of the staging area.
 */
__attribute__((noinline))
static void handle_write(const uint8_t *data, size_t len)
{
    uint8_t *staging;
    size_t n;

    /* The transmit buffer size comes from the configuration file. */
    n = (size_t)g_cfg.buf_tx;
    if (n > len)
        n = len;

    staging = alloca(STAGING_SIZE);
    memcpy(staging, data, n);
    write_to_tty(staging, n);
}

/*
 * Read from the serial device and fan the bytes out to every connected
 * control client.
 */
static void serial_pump(struct client *clients, int nclients)
{
    uint8_t buf[4096];

    for (;;) {
        ssize_t r = read(g_tty_fd, buf, sizeof(buf));
        if (r < 0) {
            if (errno == EINTR)
                continue;
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                /* Nothing to read at the moment. The device is
                 * non-blocking, so this is the normal case when the
                 * line is idle. Stop here and let the event loop wait
                 * for the next readable event; spinning on it would
                 * burn the CPU and starve every other client. */
                break;
            }
            break;
        }
        if (r == 0) {
            /* End of file on the serial device. There is nothing more to
             * read from it, so stop pumping instead of spinning. */
            break;
        }

        g_rx_bytes += (unsigned long long)r;
        for (int i = 0; i < nclients; i++) {
            if (clients[i].fd < 0)
                continue;
            ssize_t w = write(clients[i].fd, buf, (size_t)r);
            (void)w;
        }
    }
}

static int open_tty(const char *dev)
{
    int fd = open(dev, O_RDWR | O_NOCTTY | O_NONBLOCK);
    if (fd < 0) {
        log_msg("ERR", "open %s: %s", dev, strerror(errno));
        return -1;
    }
    apply_termios(fd);
    return fd;
}

static int setup_socket(const char *path)
{
    struct sockaddr_un addr;
    int fd;

    fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) {
        log_msg("ERR", "socket: %s", strerror(errno));
        return -1;
    }

    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    strncpy(addr.sun_path, path, sizeof(addr.sun_path) - 1);

    unlink(path);

    if (bind(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        log_msg("ERR", "bind %s: %s", path, strerror(errno));
        close(fd);
        return -1;
    }

    /* Owner root, group management: the management worker (and root) can
     * reach the control socket, the unprivileged web account cannot. */
    if (chown(path, 0, g_mgmt_gid) != 0)
        log_msg("WARN", "chown %s: %s", path, strerror(errno));
    if (chmod(path, 0660) != 0)
        log_msg("WARN", "chmod %s: %s", path, strerror(errno));

    if (listen(fd, MAX_CLIENTS) != 0) {
        log_msg("ERR", "listen: %s", strerror(errno));
        close(fd);
        return -1;
    }

    /* Non-blocking accept: the event loop drains the whole accept queue
     * in one pass, and a blocking accept would stall it waiting for a
     * connection that may never come. */
    if (fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK) != 0)
        log_msg("WARN", "cannot set the socket non-blocking: %s",
                strerror(errno));

    log_msg("INFO", "listening on %s", path);
    return fd;
}

static void usage(const char *argv0)
{
    fprintf(stderr,
        "usage: %s [-c config] [-s socket] [-d dev] [-r]\n"
        "  -c path   configuration file (default %s)\n"
        "  -s path   control socket path (default %s)\n"
        "  -d dev    serial character device (default /dev/ttyS0)\n"
        "  -r        reload configuration and exit\n"
        "  -V        print version and exit\n",
        argv0, DEFAULT_CONFIG_PATH, DEFAULT_SOCKET_PATH);
}

int main(int argc, char **argv)
{
    const char *cfg_path  = getenv("SERIALD_CONFIG")  ?: DEFAULT_CONFIG_PATH;
    const char *sock_path = getenv("SERIALD_SOCKET") ?: DEFAULT_SOCKET_PATH;
    const char *dev_path  = getenv("SERIALD_DEVICE") ?: "/dev/ttyS0";
    const char *log_path  = getenv("SERIALD_LOG")    ?: DEFAULT_LOG_PATH;
    int reload_only = 0;
    int listen_fd;
    struct client clients[MAX_CLIENTS];
    int nclients = 0;

    int opt;
    while ((opt = getopt(argc, argv, "c:s:d:rVh")) != -1) {
        switch (opt) {
        case 'c': cfg_path  = optarg; break;
        case 's': sock_path = optarg; break;
        case 'd': dev_path  = optarg; break;
        case 'r': reload_only = 1; break;
        case 'V': printf("seriald %s (model %s)\n", SERIALD_VERSION, MODEL_ID); return 0;
        case 'h': usage(argv[0]); return 0;
        default:  usage(argv[0]); return 2;
        }
    }

    signal(SIGINT,  on_signal);
    signal(SIGTERM, on_signal);
    signal(SIGPIPE, SIG_IGN);
    detach_from_terminal();

    /* Identify the management account for the control-socket policy. */
    errno = 0;
    struct passwd *pw = getpwnam("mgmt");
    if (pw) {
        g_mgmt_uid = pw->pw_uid;
        g_mgmt_gid = pw->pw_gid;
    } else {
        log_msg("WARN", "no mgmt account in passwd, assuming uid %d",
                (int)g_mgmt_uid);
    }

    if (reload_only) {
        /* Re-read the configuration and re-apply the serial parameters,
         * then exit. The control socket is not touched. */
        load_config(cfg_path);
        return 0;
    }

    load_config(cfg_path);

    g_tty_fd = open_tty(dev_path);

    listen_fd = setup_socket(sock_path);
    if (listen_fd < 0)
        return 1;

    g_log_fd = open(log_path, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (g_log_fd < 0)
        log_msg("WARN", "cannot open %s: %s", log_path, strerror(errno));

    for (int i = 0; i < MAX_CLIENTS; i++) {
        clients[i].fd = -1;
        clients[i].ctrl_state = 0;
        clients[i].data_seen = 0;
    }

    log_msg("INFO", "seriald %s started (model %s)", SERIALD_VERSION, MODEL_ID);

    /*
     * Single-threaded event loop over the control socket and the serial
     * device. Clients are accepted one at a time; the serial pump runs in
     * the same loop so a connected client never starves the wire.
     *
     * Descriptor order is fixed and part of the daemon's observable
     * behaviour: the serial device, the listening socket, and the log
     * file are opened before any client is accepted.
     */
    while (g_running) {
        fd_set rfds;
        int maxfd = listen_fd;
        struct timeval tv = { .tv_sec = 1, .tv_usec = 0 };

        FD_ZERO(&rfds);
        FD_SET(listen_fd, &rfds);
        if (g_tty_fd >= 0) {
            FD_SET(g_tty_fd, &rfds);
            if (g_tty_fd > maxfd)
                maxfd = g_tty_fd;
        }
        for (int i = 0; i < MAX_CLIENTS; i++) {
            if (clients[i].fd >= 0) {
                FD_SET(clients[i].fd, &rfds);
                if (clients[i].fd > maxfd)
                    maxfd = clients[i].fd;
            }
        }

        int rv = select(maxfd + 1, &rfds, NULL, NULL, &tv);
        if (rv < 0) {
            if (errno == EINTR)
                continue;
            break;
        }

        if (g_tty_fd >= 0 && FD_ISSET(g_tty_fd, &rfds))
            serial_pump(clients, nclients);

        if (FD_ISSET(listen_fd, &rfds)) {
            /*
             * Accept every pending connection, not just one. The
             * listening socket is level-triggered, so it stays
             * readable while the accept queue is non-empty; taking a
             * single client per pass would let the queue fill up and
             * leave further connects waiting for a backlog slot.
             */
            for (;;) {
                int cfd = accept(listen_fd, NULL, NULL);
                if (cfd < 0) {
                    if (errno == EINTR)
                        continue;
                    /* EAGAIN: the queue is empty. */
                    break;
                }

                struct ucred cr;
                socklen_t crlen = sizeof(cr);
                uid_t uid = (uid_t)-1;

                if (getsockopt(cfd, SOL_SOCKET, SO_PEERCRED, &cr, &crlen) == 0)
                    uid = cr.uid;

                if (uid != (uid_t)0 && uid != g_mgmt_uid) {
                    log_msg("WARN", "client uid=%d rejected by peer check",
                            (int)uid);
                    close(cfd);
                } else if (nclients < MAX_CLIENTS) {
                    clients[nclients].fd = cfd;
                    clients[nclients].ctrl_state = 0;
                    clients[nclients].data_seen = 0;
                    nclients++;
                } else {
                    log_msg("WARN", "client limit reached, rejecting");
                    close(cfd);
                }
            }
        }

        for (int i = 0; i < nclients; i++) {
            if (clients[i].fd < 0)
                continue;
            if (!FD_ISSET(clients[i].fd, &rfds))
                continue;

            uint8_t buf[4096];
            ssize_t r = read(clients[i].fd, buf, sizeof(buf));
            if (r <= 0) {
                if (r < 0 && errno == EINTR)
                    continue;
                close(clients[i].fd);
                clients[i].fd = -1;
                continue;
            }
            handle_client_input(&clients[i], buf, (size_t)r, cfg_path);
        }

        /* compact the client table */
        int w = 0;
        for (int i = 0; i < nclients; i++) {
            if (clients[i].fd >= 0) {
                clients[w++] = clients[i];
            }
        }
        nclients = w;
    }

    log_msg("INFO", "shutting down");
    if (g_tty_fd >= 0)
        close(g_tty_fd);
    if (g_log_fd >= 0)
        close(g_log_fd);
    close(listen_fd);
    unlink(sock_path);
    return 0;
}
