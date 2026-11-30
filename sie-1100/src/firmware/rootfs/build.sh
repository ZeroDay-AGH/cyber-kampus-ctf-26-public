#!/bin/bash
# Build the AArch64 root filesystem for the Challenge-3 appliance.
#
# Cross-compiles the guest tooling and lays out the root filesystem. The
# result is an ext4 image that the disk stage wraps into the partitioned
# disk image.
#
# All downloads and build trees live under build/firmware so nothing is written
# outside the project.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/../paths.sh"
# Where the guest's own headers and libraries are staged, so that pieces
# built for the guest can find each other (Python needs zstd's header and
# library, for instance).
SYSROOT="$FIRMWARE_OUT/sysroot"
IMAGE="$HERE/.."
OUT="$FIRMWARE_OUT"
WORK="$OUT/work"
ROOTFS="$OUT/rootfs"

CROSS=${CROSS:-aarch64-linux-gnu-}
CC="${CROSS}gcc"

BUSYBOX_VER=1.37.0
SOCAT_VER=1.7.4.4
CURL_VER=8.11.1
PYTHON_VER=3.11.2
BINUTILS_VER=2.43.1
ZSTD_VER=1.5.7
ZLIB_VER=1.3.1
LIBPCAP_VER=1.10.4
TCPDUMP_VER=4.99.5

# Pinned source URLs.
BUSYBOX_URL="https://busybox.net/downloads/busybox-${BUSYBOX_VER}.tar.bz2"
SOCAT_URL="https://ftp.debian.org/debian/pool/main/s/socat/socat_${SOCAT_VER}.orig.tar.gz"
CURL_URL="https://curl.se/download/curl-${CURL_VER}.tar.xz"
PYTHON_URL="https://www.python.org/ftp/python/${PYTHON_VER}/Python-${PYTHON_VER}.tar.xz"
BINUTILS_URL="https://ftp.gnu.org/gnu/binutils/binutils-${BINUTILS_VER}.tar.xz"
ZSTD_URL="https://github.com/facebook/zstd/releases/download/v${ZSTD_VER}/zstd-${ZSTD_VER}.tar.gz"
ZLIB_URL="https://zlib.net/fossils/zlib-${ZLIB_VER}.tar.gz"
LIBPCAP_URL="https://www.tcpdump.org/release/libpcap-${LIBPCAP_VER}.tar.gz"
TCPDUMP_URL="https://www.tcpdump.org/release/tcpdump-${TCPDUMP_VER}.tar.gz"

# Cross-compilation settings.
export ARCH=arm64
export CROSS_COMPILE="${CROSS}"
export CC="${CROSS}gcc"
export CXX="${CROSS}g++"
export AR="${CROSS}ar"
export RANLIB="${CROSS}ranlib"
export STRIP="${CROSS}strip"
export LD="${CROSS}ld"
export NM="${CROSS}nm"
export OBJCOPY="${CROSS}objcopy"
export OBJDUMP="${CROSS}objdump"

# A static-ish rootfs: no shared library surprises, and BusyBox provides
# the shell and coreutils.
export CFLAGS="-O2 -pipe -Wno-error"
export CXXFLAGS="-O2 -pipe"
export LDFLAGS="-static"

JOBS=$(nproc)

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

fetch() {
    # fetch <url> <dest>
    local url="$1" dest="$2"
    if [ ! -s "$dest" ]; then
        log "fetching $(basename "$dest")"
        if [ "${ALLOW_INSECURE_DOWNLOADS:-0}" = "1" ]; then
            log "WARNING: TLS certificate validation disabled for this download"
            curl --http1.1 -kfsSL -o "$dest.part" "$url" || die "download failed: $url"
        else
            curl -fsSL -o "$dest.part" "$url" || die "download failed: $url"
        fi
        mv "$dest.part" "$dest"
    fi
}

extract() {
    # extract <archive> <dir>
    local archive="$1" dir="$2"
    if [ ! -d "$dir" ]; then
        log "extracting $(basename "$archive")"
        mkdir -p "$dir"
        case "$archive" in
            *.tar.bz2) tar -xjf "$archive" -C "$dir" --strip-components=1 ;;
            *.tar.xz)  tar -xJf "$archive" -C "$dir" --strip-components=1 ;;
            *.tar.gz)  tar -xzf "$archive" -C "$dir" --strip-components=1 ;;
            *) die "unknown archive type: $archive" ;;
        esac
    fi
}

# ---------------------------------------------------------------------------
# BusyBox
# ---------------------------------------------------------------------------
build_busybox() {
    fetch "$BUSYBOX_URL" "$WORK/busybox-${BUSYBOX_VER}.tar.bz2"
    extract "$WORK/busybox-${BUSYBOX_VER}.tar.bz2" "$WORK/busybox"

    # BusyBox is rebuilt when it has not been built yet, or when this
    # build script is newer than the binary it produced. Without the
    # second condition a configuration change here is silently ignored
    # and the option never reaches the image.
    local rebuild=0
    if [ ! -x "$WORK/busybox/busybox" ]; then
        rebuild=1
    elif [ "$HERE/build.sh" -nt "$WORK/busybox/busybox" ]; then
        log "build script changed since the last busybox build"
        rebuild=1
    fi

    if [ "$rebuild" = "1" ]; then
        log "configuring busybox"
        ( cd "$WORK/busybox"
          make distclean >/dev/null 2>&1 || true
          make ARCH=arm64 CROSS_COMPILE="${CROSS}" allnoconfig \
              CONFIG_EXTRA_CFLAGS="-Wno-error" >/dev/null

          # The release tarball has no scripts/config, so write the
          # settings straight into the generated .config.
          #
          # allnoconfig leaves most options out entirely, so an option that
          # is not already present has to be added rather than skipped.
          set_config() {
              local key="$1" val="$2"
              if grep -q "^${key}=" .config; then
                  sed -i "s|^${key}=.*|${key}=${val}|" .config
              elif grep -q "^# ${key} is not set" .config; then
                  sed -i "s|^# ${key} is not set|${key}=${val}|" .config
              else
                  echo "${key}=${val}" >> .config
              fi
          }

          set_config CONFIG_PREFIX                '"/usr"'
          set_config CONFIG_INSTALL_NO_USR        'y'
          set_config CONFIG_BUSYBOX_EXEC_PATH     '"/bin/busybox"'
          set_config CONFIG_FEATURE_SH_STANDALONE 'y'
          set_config CONFIG_FEATURE_PREFER_APPLETS 'n'
          set_config CONFIG_FEATURE_SUID           'y'
          set_config CONFIG_STATIC                'y'
          set_config CONFIG_DESKTOP               'n'
          # Long options are enabled for applets that offer them.
          # Note: BusyBox's setpriv applet does NOT implement
          # --reuid/--regid/--groups (those are util-linux options), so
          # it cannot be used to drop privileges. The appliance ships
          # its own helper for that; see services/seriald/src/setuidgid.c.
          set_config CONFIG_LONG_OPTS             'y'
          set_config CONFIG_FEATURE_VERBOSE       'y'
          set_config CONFIG_SH_IS_ASH              'y'
          set_config CONFIG_ASH                   'y'
          set_config CONFIG_INIT                  'y'
          set_config CONFIG_FEATURE_USE_INITTAB   'y'
          set_config CONFIG_SWITCH_ROOT           'y'
          set_config CONFIG_GETTY                 'y'
          set_config CONFIG_LOGIN                 'y'
          set_config CONFIG_FEATURE_SHADOWPASSWD  'y'
          set_config CONFIG_FEATURE_SECURETTY     'y'
          # The cross toolchain's glibc no longer ships <crypt.h>, so
          # use BusyBox's own password hashing for the login applet.
          set_config CONFIG_USE_BB_CRYPT          'y'
          set_config CONFIG_USE_BB_CRYPT_SHA      'y'
          set_config CONFIG_SETPRIV               'y'
          set_config CONFIG_HOSTNAME              'y'
          set_config CONFIG_ECHO                  'y'
          set_config CONFIG_INSTALL               'y'
          set_config CONFIG_ID                    'y'
          set_config CONFIG_WHOAMI                'y'
          set_config CONFIG_MOUNT                 'y'
          set_config CONFIG_UMOUNT                'y'
          set_config CONFIG_MDEV                  'y'
          set_config CONFIG_MODPROBE              'y'
          set_config CONFIG_SYSLOGD               'y'
          set_config CONFIG_KLOGD                 'y'
          set_config CONFIG_FSCK_MINIX            'y'
          set_config CONFIG_IFCONFIG              'y'
          # ifconfig without the status feature cannot show an
          # interface, only set one. The appliance reports its own
          # interface state in the technician diagnostics, so the
          # status display is needed.
          set_config CONFIG_FEATURE_IFCONFIG_STATUS 'y'
          # The ip applet is what the management interface is
          # configured with: ip addr and ip route.
          set_config CONFIG_IP                     'y'
          set_config CONFIG_FEATURE_IP_ADDRESS     'y'
          set_config CONFIG_IPADDR                 'y'
          set_config CONFIG_IPROUTE                'y'
          set_config CONFIG_ROUTE                  'y'
          set_config CONFIG_PING                  'y'
          set_config CONFIG_NETSTAT               'y'
          set_config CONFIG_NC                    'y'
          set_config CONFIG_NC_EXTRA              'y'
          set_config CONFIG_TELNETD               'y'
          set_config CONFIG_HTTPD                 'y'
          set_config CONFIG_UDHCPC                'y'
          # CONFIG_FEATURE_SH_NOFORK would make the shell run builtins
          # such as "[" and "echo" by exec'ing them as separate applets.
          # That needs the applet symlinks to be present and registered,
          # and a shell whose builtins are simply not available is not
          # worth the saving. The shell forks instead.
          set_config CONFIG_FEATURE_SH_NOFORK     'n'

          # The shell arithmetic expansion and the handful of applets the
          # init scripts use.
          set_config CONFIG_FEATURE_SH_MATH       'y'
          set_config CONFIG_MKDIR                 'y'
          set_config CONFIG_RM                    'y'
          # The ash builtins. Without these the shell has no "echo" o
          # "test" of its own and tries to exec them as applets instead.
          set_config CONFIG_ASH_ECHO              'y'
          set_config CONFIG_ASH_TEST              'y'
          set_config CONFIG_ASH_PRINTF            'y'
          set_config CONFIG_ASH_BUILTIN_ECHO      'y'
          set_config CONFIG_ASH_BUILTIN_TEST      'y'
          set_config CONFIG_ASH_BUILTIN_PRINTF    'y'
          set_config CONFIG_ASH_BUILTIN_TEST      'y'
          set_config CONFIG_ASH_BUILTIN_READ      'y'
          set_config CONFIG_ASH_BUILTIN_READ      'y'
          set_config CONFIG_ASH_BUILTIN_CD        'y'
          set_config CONFIG_ASH_BUILTIN_DOT       'y'
          set_config CONFIG_ASH_BUILTIN_TYPE      'y'
          set_config CONFIG_ASH_BUILTIN_UMASK     'y'
          set_config CONFIG_ASH_BUILTIN_ALIAS     'y'
          set_config CONFIG_ASH_BUILTIN_TR        'y'
          # CONFIG_TEST registers "test"; CONFIG_TEST1 registers "[";
          # CONFIG_TEST2 registers "[[". The shell scripts use "[" a lot.
          set_config CONFIG_TEST1                 'y'
          set_config CONFIG_TEST2                 'y'
          set_config CONFIG_LS                    'y'
          set_config CONFIG_CAT                   'y'
          set_config CONFIG_DMESG                 'y'
          set_config CONFIG_PS                    'y'
          set_config CONFIG_KILL                  'y'
          set_config CONFIG_SLEEP                 'y'
          set_config CONFIG_MKNOD                 'y'
          set_config CONFIG_CHMOD                 'y'
          set_config CONFIG_CHOWN                 'y'
          set_config CONFIG_CP                    'y'
          set_config CONFIG_MV                    'y'
          set_config CONFIG_SED                   'y'
          set_config CONFIG_GREP                  'y'
          set_config CONFIG_FIND                  'y'
          set_config CONFIG_WC                    'y'
          set_config CONFIG_HEAD                  'y'
          set_config CONFIG_TAIL                  'y'
          set_config CONFIG_CUT                   'y'
          set_config CONFIG_SORT                  'y'
          set_config CONFIG_UNIQ                  'y'
          set_config CONFIG_DATE                  'y'
          set_config CONFIG_LN                    'y'
          set_config CONFIG_READLINK              'y'
          set_config CONFIG_REALPATH              'y'
          set_config CONFIG_MD5SUM                'y'
          set_config CONFIG_SHA256SUM             'y'
          set_config CONFIG_BASE64                'y'
          set_config CONFIG_XXD                   'y'
          set_config CONFIG_HEXDUMP               'y'
          set_config CONFIG_OD                    'y'
          set_config CONFIG_PRINTF                'y'
          set_config CONFIG_TEST                  'y'
          set_config CONFIG_EXPR                  'y'
          set_config CONFIG_TRUE                  'y'
          set_config CONFIG_FALSE                 'y'
          set_config CONFIG_SEQ                   'y'
          set_config CONFIG_TEE                   'y'
          set_config CONFIG_ENV                   'y'
          set_config CONFIG_SYNC                  'y'

          # oldconfig asks questions for any option that was added without
          # its dependencies. Answering with newlines accepts the default
          # for each one.
          #
          # The answers come from a file rather than a pipe: `yes` in a
          # pipeline takes SIGPIPE when oldconfig stops reading, and that
          # kills the whole build.
          printf '\n%.0s' $(seq 1 200) > "$WORK/busybox/.oldconfig-answers"
          make ARCH=arm64 CROSS_COMPILE="${CROSS}" oldconfig \
              < "$WORK/busybox/.oldconfig-answers" >/dev/null

          make ARCH=arm64 CROSS_COMPILE="${CROSS}" -j"$JOBS"
        )
    fi
    log "installing busybox"
    ( cd "$WORK/busybox"
      make ARCH=arm64 CROSS_COMPILE="${CROSS}" CONFIG_PREFIX="$ROOTFS" install
    )
}

# ---------------------------------------------------------------------------
# socat
# ---------------------------------------------------------------------------
build_socat() {
    fetch "$SOCAT_URL" "$WORK/socat-${SOCAT_VER}.orig.tar.gz"
    extract "$WORK/socat-${SOCAT_VER}.orig.tar.gz" "$WORK/socat"

    # socat's configure works out which C types are equivalent by compiling
    # and *running* small test programs, which cannot work while cross
    # compiling. Patch it so the test programs are run through qemu-user,
    # which makes the answers correct for the target ABI.
    if ! grep -q 'SOCIAT_RUNNER' "$WORK/socat/configure" 2>/dev/null; then
        log "patching socat for cross-compilation"
        python3 "$HERE/patch-socat.py" "$WORK/socat/configure"
    fi

    if [ ! -x "$WORK/socat/socat" ]; then
        log "configuring socat"
        ( cd "$WORK/socat"
          SOCIAT_RUNNER="$HERE/qemu-run.sh" \
          ./configure --host="${CROSS%-}" --prefix=/usr \
                      --disable-readline \
                      --without-ssl \
                      CFLAGS="-O2 -Wno-error" \
                      CXXFLAGS="-O2 -Wno-error" \
                      >/dev/null
          make -j"$JOBS"
        )
    fi
    log "installing socat"
    ( cd "$WORK/socat"
      make DESTDIR="$ROOTFS" install
    )
}

# ---------------------------------------------------------------------------
# curl
# ---------------------------------------------------------------------------
build_curl() {
    fetch "$CURL_URL" "$WORK/curl-${CURL_VER}.tar.xz"
    extract "$WORK/curl-${CURL_VER}.tar.xz" "$WORK/curl"

    if [ ! -x "$WORK/curl/curl" ]; then
        log "configuring curl"
        ( cd "$WORK/curl"
          ./configure --host="${CROSS%-}" --prefix=/usr \
                      --disable-shared --enable-static \
                      --without-ssl --without-zlib --without-brotli \
                      --without-zstd --without-libidn2 --without-libpsl \
                      --without-librtmp --without-nghttp2 --without-ngtcp2 \
                      --without-quiche --without-hyper --without-libssh2 \
                      --without-gssapi --without-libgsasl --without-ldap \
                      CFLAGS="-O2 -Wno-error" \
                      >/dev/null
          make -j"$JOBS"
        )
    fi
    log "installing curl"
    ( cd "$WORK/curl"
      make DESTDIR="$ROOTFS" install
    )
}

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# zstd
# ---------------------------------------------------------------------------
#
# Python 3.14 ships a bundled _zstd extension module that needs zstd's
# header and library. Building zstd for the guest also gives the appliance
# a working zstd binary.
build_zstd() {
    fetch "$ZSTD_URL" "$WORK/zstd-${ZSTD_VER}.tar.gz"
    extract "$WORK/zstd-${ZSTD_VER}.tar.gz" "$WORK/zstd"

    if [ ! -f "$SYSROOT/usr/lib/libzstd.a" ]; then
        # zstd 1.5.x has no configure script. Its Makefile takes the
        # cross-compiler from CC; the library and the program live in
        # separate subdirectories.
        #
        # Only the static library is built. The shared one fails to link
        # because zstd's Makefile picks up the host's static libc paths,
        # and Python only needs the archive to link against anyway.
        log "building zstd"
        ( cd "$WORK/zstd/lib"
          make -j"$JOBS" \
              CC="${CROSS}gcc" \
              AR="${CROSS}ar" \
              RANLIB="${CROSS}ranlib" \
              CPPFLAGS="-O3 -DXXH_NAMESPACE=ZSTD_" \
              HAVE_LZMA=0 HAVE_ZLIB=0 HAVE_LZ4=0 \
              libzstd.a
        )
        ( cd "$WORK/zstd/programs"
          make -j"$JOBS" \
              CC="${CROSS}gcc" \
              AR="${CROSS}ar" \
              RANLIB="${CROSS}ranlib" \
              CPPFLAGS="-O3 -DZSTD_LEGACY_SUPPORT=0 -DXXH_NAMESPACE=ZSTD_" \
              CFLAGS="-O3 -static" \
              HAVE_LZMA=0 HAVE_ZLIB=0 HAVE_LZ4=0 \
              zstd
        )
    fi

    log "installing zstd"
    mkdir -p "$SYSROOT/usr/lib" "$SYSROOT/usr/include" "$ROOTFS/usr/bin"
    cp "$WORK/zstd/lib/libzstd.a" "$SYSROOT/usr/lib/"
    # The public headers: zstd.h, zdict.h and zstd_errors.h. Python's
    # bundled _zstd module includes zstd.h and zdict.h.
    cp "$WORK/zstd/lib/"*.h "$SYSROOT/usr/include/"
    cp "$WORK/zstd/programs/zstd" "$ROOTFS/usr/bin/zstd"
}

# ---------------------------------------------------------------------------
# zlib
# ---------------------------------------------------------------------------
#
# The management worker uses zlib for the CRC32 over the configuration
# payload, so the guest Python runtime needs the zlib extension module.
# CPython 3.14 does not bundle zlib any more: the extension is built
# against an external zlib, and the one on the build host is x86-64, so
# zlib has to be cross-compiled for the guest like zstd is.
#
# Only the static library is built. Python's extension module links it
# in, so no shared object has to be installed in the guest.
build_zlib() {
    fetch "$ZLIB_URL" "$WORK/zlib-${ZLIB_VER}.tar.gz"
    extract "$WORK/zlib-${ZLIB_VER}.tar.gz" "$WORK/zlib"

    if [ ! -f "$SYSROOT/usr/lib/libz.a" ]; then
        log "building zlib"
        # zlib's configure does not take trailing VAR=value arguments the
        # way autoconf does; the settings have to be in the environment.
        ( cd "$WORK/zlib"
          CHOST="${CROSS%-}" CC="${CROSS}gcc" \
          AR="${CROSS}ar" RANLIB="${CROSS}ranlib" \
          CFLAGS="-O2 -Wno-error" \
          ./configure --prefix=/usr --static >/dev/null
          make -j"$JOBS" libz.a
        )
    fi

    log "installing zlib"
    mkdir -p "$SYSROOT/usr/lib" "$SYSROOT/usr/include"
    cp "$WORK/zlib/libz.a" "$SYSROOT/usr/lib/"
    cp "$WORK/zlib/zlib.h" "$WORK/zlib/zconf.h" "$SYSROOT/usr/include/"
}

# ---------------------------------------------------------------------------
# Python
# ---------------------------------------------------------------------------

# Find a Python interpreter whose major.minor matches the guest version.
#
# CPython's cross-compile needs a build-time interpreter of the same
# major.minor as the one being cross-built; configure refuses anything
# else. PYTHON_VER is the guest version (3.11.2), so the host needs a
# python3.11.
#
# Candidates are tried in order:
#   1. $BUILD_PYTHON, if the caller set it
#   2. python3.11 (the versioned name)
#   3. python3, if it already matches
#
# When none matches, the error explains what is missing instead of
# letting configure fail with a confusing version message.
find_build_python() {
    local want="${PYTHON_VER%.*}"   # 3.11.2 -> 3.11
    local candidate

    if [ -n "${BUILD_PYTHON:-}" ]; then
        if python_matches "$BUILD_PYTHON" "$want"; then
            echo "$BUILD_PYTHON"
            return 0
        fi
        log "WARN: BUILD_PYTHON=$BUILD_PYTHON is not Python $want"
    fi

    for candidate in "python$want" python3; do
        path=$(command -v "$candidate" 2>/dev/null) || continue
        if python_matches "$path" "$want"; then
            echo "$path"
            return 0
        fi
    done

    die "no Python $want interpreter found on the build host."
    die "CPython must be cross-compiled with a build-time interpreter of the"
    die "same major.minor version as the guest. Install python$want"
    die "(e.g. 'apt install python$want python$want-dev') or point"
    die "BUILD_PYTHON at a suitable interpreter."
}

# True when the interpreter at $1 reports major.minor $2.
python_matches() {
    local path="$1" want="$2" got
    [ -x "$path" ] || command -v "$path" >/dev/null 2>&1 || return 1
    got=$("$path" -c 'import sys; print("%d.%d" % sys.version_info[:2])' \
          2>/dev/null) || return 1
    [ "$got" = "$want" ]
}

build_python() {
    local python_src="$WORK/python-${PYTHON_VER}"
    fetch "$PYTHON_URL" "$WORK/Python-${PYTHON_VER}.tar.xz"
    extract "$WORK/Python-${PYTHON_VER}.tar.xz" "$python_src"

    if [ ! -f "$python_src/python" ] || [ ! -x "$python_src/python" ]; then
        log "configuring python"
        # Python's cross-compilation needs a build-time interpreter of the
        # same major.minor version as the interpreter being cross-built.
        # The guest version is PYTHON_VER (3.11), so the build has to find
        # a Python 3.11 on the build host - "python3" is not enough,
        # because on a newer distribution that is Python 3.12 or 3.13 and
        # configure rejects it with "has incompatible version".
        #
        # It also probes a number of libc functions and device files by
        # compiling and *running* a test program, which cannot work while
        # cross-compiling. CONFIG_SITE supplies those answers; they are
        # properties of the target's glibc, not of the compiler.
        BUILD_PY=$(find_build_python)
        ( cd "$python_src"
          # --with-pkg-config=no stops configure from picking up the HOST's
          # libraries through pkg-config, which is what makes it try to build
          # zlib, bzip2 and lzma modules against the host's x86-64 libraries.
          #
          # The *_CFLAGS and *_LIBS variables are the documented overrides
          # for the third-party dependencies, so the ones that ARE built fo
          # the target (zlib, zstd) are found in the guest sysroot instead.
          #
          # bzip2 and lzma are simply not present in the guest and nothing
          # on the appliance uses them.
          BZIP2_CFLAGS=""  BZIP2_LIBS="" \
          LIBLZMA_CFLAGS="" LIBLZMA_LIBS="" \
          ZLIB_CFLAGS="-I$SYSROOT/usr/include" \
          ZLIB_LIBS="-L$SYSROOT/usr/lib -lz" \
          LIBZSTD_CFLAGS="-I$SYSROOT/usr/include" \
          LIBZSTD_LIBS="-L$SYSROOT/usr/lib -lzstd" \
          ./configure --host="${CROSS%-}" --build="$(./config.guess)" \
                      --with-build-python="$BUILD_PY" \
                      --with-pkg-config=no \
                      --prefix=/usr --enable-shared \
                      --without-ensurepip \
                      CONFIG_SITE="$HERE/python-config.site" \
                      CFLAGS="-O2 -Wno-error -I$PWD/Include" \
                      CPPFLAGS="-I$SYSROOT/usr/include" \
                      LDFLAGS="-L$SYSROOT/usr/lib -Wl,-rpath=/usr/lib" \
                      >/dev/null
          make -j"$JOBS" \
              HOSTCC="gcc -Wno-error" \
              CROSS_COMPILE="${CROSS}" \
              CFLAGS="-O2 -Wno-error -I$PWD/Include -I$SYSROOT/usr/include" \
              CPPFLAGS="-I$SYSROOT/usr/include" \
              LDFLAGS="-L$SYSROOT/usr/lib -Wl,-rpath=/usr/lib"
          make DESTDIR="$ROOTFS" install
        )
    fi
}

# ---------------------------------------------------------------------------
# tcpdump (with libpcap)
# ---------------------------------------------------------------------------
#
# The diagnostics packet capture wraps the system sniffer, so the sniffer
# has to be in the image. tcpdump runs as the unprivileged management
# account; the binary carries file capabilities (cap_net_raw +
# cap_net_admin), the way a responsibly packaged appliance would grant it.
#
# Capabilities rather than the setuid bit: a setuid-root sniffer is a
# general-purpose root escalation for anyone who can execute it. A file
# capability grants exactly the two privileges the capture needs and
# nothing else, so the binary cannot be used to open a shell as root.
build_libpcap() {
    fetch "$LIBPCAP_URL" "$WORK/libpcap-${LIBPCAP_VER}.tar.gz"
    extract "$WORK/libpcap-${LIBPCAP_VER}.tar.gz" "$WORK/libpcap"

    if [ ! -f "$WORK/libpcap/libpcap.a" ]; then
        log "configuring libpcap"
        ( cd "$WORK/libpcap"
          ./configure --host="${CROSS%-}" --prefix=/usr \
                      --disable-shared --enable-static \
                      --disable-rdma --disable-dbus \
                      --without-libnl \
                      CFLAGS="-O2 -Wno-error" \
                      >/dev/null
          make -j"$JOBS"
        )
    fi
}

build_tcpdump() {
    fetch "$TCPDUMP_URL" "$WORK/tcpdump-${TCPDUMP_VER}.tar.gz"
    extract "$WORK/tcpdump-${TCPDUMP_VER}.tar.gz" "$WORK/tcpdump"

    if [ ! -x "$WORK/tcpdump/tcpdump" ]; then
        log "configuring tcpdump"
        ( cd "$WORK/tcpdump"
          ./configure --host="${CROSS%-}" --prefix=/usr \
                      --without-crypto \
                      CFLAGS="-O2 -Wno-error -I$WORK/libpcap" \
                      LDFLAGS="-static -L$WORK/libpcap" \
                      >/dev/null
          make -j"$JOBS"
        )
    fi
    log "installing tcpdump"
    # The capability is set on the built binary, which lives outside the
    # rootfs tree. The disk stage then writes it into the packed image.
    #
    # It cannot be set on the copy in the rootfs tree instead: this
    # stage runs under fakeroot, fakeroot cannot read the
    # security.capability namespace back, and "mke2fs -d" would then
    # fail on the attribute it cannot resolve. See
    # firmware/disk/build.sh, set_capability_in_image.
    set_capture_caps "$WORK/tcpdump/tcpdump"
    install -D -m 0755 "$WORK/tcpdump/tcpdump" "$ROOTFS/usr/sbin/tcpdump"
}

# Set the file capabilities on the capture helper.
#
# This is a build step: the capability is set on the file in the rootfs
# tree, and the disk stage carries it into the image.
#
# Setting a capability needs CAP_SETFCAP. The build may run as root (the
# builder container does) or as an ordinary user with fakeroot, so both
# cases are handled:
#
#   * As root, setcap works directly.
#   * Otherwise the capability is set from inside a user namespace where
#     the build user maps to root. That namespace has CAP_SETFCAP over
#     its own files, and the attribute it writes is a real one.
#
# Fakeroot's LD_PRELOAD has to be dropped for the nested command: it
# intercepts the capability calls and would only fake them, and it
# stops unshare from creating the namespace at all.
#
# If neither works the build fails here rather than silently producing
# an image whose capture diagnostic cannot open a raw socket.
set_capture_caps() {
    local binary="$1"
    local caps="cap_net_raw,cap_net_admin=eip"

    command -v setcap >/dev/null 2>&1 \
        || die "setcap not found: install libcap2-bin to build the capture helper"

    if env -u LD_PRELOAD setcap "$caps" "$binary" 2>/dev/null; then
        log "capture helper: file capabilities set (net_raw, net_admin)"
        return 0
    fi

    if env -u LD_PRELOAD unshare -U -r --map-root-user \
            setcap "$caps" "$binary" 2>/dev/null; then
        log "capture helper: file capabilities set (net_raw, net_admin)"
        return 0
    fi

    die "could not set file capabilities on $binary"
    die "Setting a capability needs CAP_SETFCAP: run the build as root, or"
    die "allow unprivileged user namespaces on the build host."
}

# ---------------------------------------------------------------------------
# C library
# ---------------------------------------------------------------------------
#
# Everything in the image except BusyBox is linked against the target's
# glibc, so the loader and the shared libraries have to be in the root
# filesystem. Without them the kernel reports ENOENT for every binary,
# which the shell shows as "not found".
build_libc() {
    local SYSROOT_LIB=/usr/aarch64-linux-gnu/lib

    log "installing the C library"
    mkdir -p "$ROOTFS/lib" "$ROOTFS/lib64" "$ROOTFS/usr/lib"

    # The dynamic loader. It is looked up at the path the binaries record,
    # and also at the conventional /lib64 location.
    install -m 0755 "$SYSROOT_LIB/ld-linux-aarch64.so.1" "$ROOTFS/lib/ld-linux-aarch64.so.1"
    ln -sf /lib/ld-linux-aarch64.so.1 "$ROOTFS/lib64/ld-linux-aarch64.so.1"

    # The shared libraries the image's binaries need. The list is fixed
    # rather than exhaustive so that the image does not carry the whole
    # of glibc.
    local libs="libc.so.6 libm.so.6 libdl.so.2 libpthread.so.0 librt.so.1 \
                libresolv.so.2 libutil.so.1 ld-linux-aarch64.so.1 \
                libgcc_s.so.1 libstdc++.so.6"

    local lib
    for lib in $libs; do
        if [ -e "$SYSROOT_LIB/$lib" ]; then
            cp -L "$SYSROOT_LIB/$lib" "$ROOTFS/lib/$lib"
        fi
    done
}

# ---------------------------------------------------------------------------
# Root filesystem layout
# ---------------------------------------------------------------------------
make_rootfs() {
    log "creating root filesystem layout"

    mkdir -p "$ROOTFS"/{bin,sbin,usr/bin,usr/sbin,usr/lib,lib,lib64,etc,proc,sys,dev,tmp,var,run,root,home,mnt,media,opt,data}
    mkdir -p "$ROOTFS/var/log"
    chmod 1777 "$ROOTFS/tmp"

    # The rootfs is not wiped between builds, so anything an earlier
    # build installed can still be here. Netcat used to come from Nmap's
    # ncat; it is now BusyBox's applet under /bin, so the old copies
    # would otherwise survive as a dangling symlink that shadows it.
    rm -f "$ROOTFS/usr/bin/nc" "$ROOTFS/usr/bin/ncat" "$ROOTFS/usr/bin/netcat"

    # Device nodes. The kernel mounts devtmpfs over this, but having them
    # in the image makes the rootfs usable stand-alone too.
    mkdir -p "$ROOTFS/dev"
    for node in "null c 1 3" "zero c 1 5" "full c 1 7" "tty c 5 0" \
                "console c 5 1" "random c 1 8" "urandom c 1 9" \
                "ptmx c 5 2"; do
        set -- $node
        mknod -m 0666 "$ROOTFS/dev/$1" c "$2" "$3" "$4" 2>/dev/null || true
    done

    # /etc content from the overlay.
    log "applying overlay"
    cp -a "$HERE/overlay/." "$ROOTFS/"
    # cp -a keeps the modes of the build context. A checkout on a filesystem
    # without Unix modes (e.g. Windows via WSL) makes every file 0777, which
    # would leave /etc, /etc/passwd, /etc/shadow, /usr ... world-writable.
    # Give the overlay the modes the vendor tree intends instead.
    ( cd "$HERE/overlay" && find . -type d ) | while IFS= read -r d; do
        chmod 0755 "$ROOTFS/$d"
    done
    ( cd "$HERE/overlay" && find . -type f ) | while IFS= read -r f; do
        chmod 0644 "$ROOTFS/$f"
    done
    chmod 0600 "$ROOTFS/etc/shadow"
    chmod 0755 "$ROOTFS/usr/share/udhcpc/default.script"

    # PID 1 is BusyBox init, driven by /etc/inittab. BusyBox install
    # already placed the real binary at /bin/busybox.
    ln -sf /bin/busybox "$ROOTFS/init"
    chmod 0755 "$ROOTFS/etc/init.d/rcS"

    # Home directories with their owners. The management account is the
    # landing spot for the worker (and for interactive use by the vendor's
    # support tooling); root's home stays private.
    mkdir -p "$ROOTFS/home/mgmt" "$ROOTFS/var/empty" "$ROOTFS/root"
    chown 1000:1000 "$ROOTFS/home/mgmt"
    chmod 0755 "$ROOTFS/home/mgmt"
    chown 0:0 "$ROOTFS/root"
    chmod 0700 "$ROOTFS/root"

    # The single flag, root-readable only. The image carries the CTF's
    # local-testing flag; the hosted deployment replaces it from the sealed
    # activation partition, the way the vendor's per-site provisioning does.
    # A player who runs the handout image locally sees a flag in the right
    # format that is never accepted. There is no intermediate flag.
    printf 'zeroday{local_flag_for_testing}\n' > "$ROOTFS/root/flag.txt"
    chown 0:0 "$ROOTFS/root/flag.txt"
    chmod 0400 "$ROOTFS/root/flag.txt"

    # The appliance's own daemon. It lives outside firmware/, in the
    # challenge's services directory.
    #
    # The shipped copy is stripped: the unit goes out to the field
    # without the vendor's debug info, so the participant has to work
    # the binary out rather than read the source. The unstripped build
    # stays on the organizer's side, under build/services/seriald/.
    log "installing seriald"
    install -D -m 0755 "$BUILD_DIR/services/seriald/seriald" \
        "$ROOTFS/usr/sbin/seriald"
    if command -v "$CROSS"strip >/dev/null 2>&1; then
        "$CROSS"strip --strip-debug "$ROOTFS/usr/sbin/seriald"
    elif command -v strip >/dev/null 2>&1; then
        strip --strip-debug "$ROOTFS/usr/sbin/seriald"
    else
        log "WARN: no strip available; the daemon ships with its debug info"
    fi

    # Privilege-drop helper used by the init script. The initramfs
    # BusyBox has no setpriv/su that can drop to another account, so
    # the appliance ships its own.
    log "installing setuidgid"
    install -D -m 0755 "$BUILD_DIR/services/seriald/setuidgid" \
        "$ROOTFS/usr/sbin/setuidgid"

    # The Python appliance services: the HTTP gateway and the management
    # worker, plus the console's static assets. They live outside firmware/,
    # in the challenge's services directory, and are copied into the
    # image here - the same way seriald is.
    log "installing the appliance services"
    # Clear the directory first: a stale .pyc from an earlier build
    # would otherwise survive in the image.
    rm -rf "$ROOTFS/opt/appliance"
    install -D -m 0755 "$IMAGE/../services/appliance/src/gateway.py" \
        "$ROOTFS/opt/appliance/gateway.py"
    install -D -m 0755 "$IMAGE/../services/appliance/src/management.py" \
        "$ROOTFS/opt/appliance/management.py"
    install -D -m 0644 "$IMAGE/../services/appliance/src/static/index.html" \
        "$ROOTFS/opt/appliance/static/index.html"
    install -D -m 0644 "$IMAGE/../services/appliance/src/static/app.css" \
        "$ROOTFS/opt/appliance/static/app.css"
    install -D -m 0644 "$IMAGE/../services/appliance/src/static/app.js" \
        "$ROOTFS/opt/appliance/static/app.js"

    # Nothing in the image may be world-writable except the sticky
    # scratch directories (/tmp). Fails closed if something new shows up.
    find "$ROOTFS" -xdev ! -type l -perm -0002 ! -perm -1000 \
        -exec chmod o-w {} +
    if find "$ROOTFS" -xdev ! -type l -perm -0002 ! -perm -1000 | grep -q .; then
        die "world-writable files left in the root filesystem"
    fi
}

main() {
    mkdir -p "$OUT" "$WORK" "$ROOTFS" "$SYSROOT"

    build_busybox
    build_socat
    build_curl
    build_zstd
    build_zlib
    build_python
    build_libpcap
    build_tcpdump
    build_libc
    make_rootfs

    log "root filesystem assembled at $ROOTFS"
}

main "$@"
