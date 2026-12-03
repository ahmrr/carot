#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "app/syscall.h"

#define SECURE_DEVICE "spi@60040000"
#define WORDS_PER_UPDATE 8

typedef union {
    uint64_t integer;
    double number;
} can_word;

typedef struct {
    uint32_t id;
    uint8_t len, pad, reserved, len8_dlc;
    can_word data;
} can_frame;

_Static_assert(sizeof(can_frame) == 16, "Keystone CAN frame ABI");

static double calculate_steer(const can_word words[WORDS_PER_UPDATE])
{
    double width = words[6].integer;
    double y = words[7].integer / 4;
    double left = words[0].number * y * y + words[1].number * y + words[2].number;
    double right = words[3].number * y * y + words[4].number * y + words[5].number;
    double steer = 0.1 * ((left + right) / 2.0 - width / 2.0) / (width / 2.0);
    return fmax(-1.0, fmin(steer, 1.0));
}

/* read() and write() take a byte capacity and return a count of frames. */
static int process_can(int fd)
{
    can_word words[WORDS_PER_UPDATE];
    unsigned used = 0;
    for (;;) {
        can_frame frames[2];
        ssize_t received = read(fd, frames, sizeof(frames));
        if (received < 0 || received > 2)
            return 1;
        for (ssize_t i = 0; i < received; ++i) {
            if (frames[i].len != sizeof(can_word))
                return 1;
            if (isnan(frames[i].data.number))
                return 0;
            words[used++] = frames[i].data;
            if (used == WORDS_PER_UPDATE) {
                if (words[6].integer == 0)
                    return 1;
                can_frame reply = {.id = 'R', .len = 8, .len8_dlc = 8};
                reply.data.number = calculate_steer(words);
                if (write(fd, &reply, sizeof(reply)) != 1)
                    return 1;
                used = 0;
            }
        }
    }
}

int main(void)
{
    if (claim_mmio(SECURE_DEVICE, strlen(SECURE_DEVICE)) < 0)
        return 1;
    int fd = openat(-2, "spi", 0, 0);
    int result = fd < 0 ? 1 : process_can(fd);
    if (release_mmio(SECURE_DEVICE, strlen(SECURE_DEVICE)) < 0)
        return 1;
    return result;
}
