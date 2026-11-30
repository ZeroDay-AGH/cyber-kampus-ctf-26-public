#ifndef KESTREL_DIAG_PROTOCOL_H
#define KESTREL_DIAG_PROTOCOL_H

#include <stdint.h>

/* Kestrel Diagnostic uplink frame (KD/1). ASCII downlink stays K3DIAG/1. */

#define KD_SYNC0            0x4Bu /* 'K' */
#define KD_SYNC1            0x44u /* 'D' */
#define KD_VERSION          0x01u

#define KD_CMD_STATUS       0x01u
#define KD_CMD_READ         0x02u
#define KD_CMD_WRITE_OPEN   0x10u
#define KD_CMD_WRITE_DATA   0x11u
#define KD_CMD_WRITE_COMMIT 0x12u
#define KD_CMD_WRITE_ABORT  0x13u
#define KD_CMD_REBOOT       0x20u

#define KD_HEADER_SIZE      6u   /* sync(2) + ver + cmd + len(2) */
#define KD_CRC_SIZE         2u
#define KD_MAX_BODY         256u
#define KD_MAX_FRAME        (KD_HEADER_SIZE + KD_MAX_BODY + KD_CRC_SIZE)

#endif
