/* Exercise two ordinary CAN updates delivered one or two frames at a time. */
#include <assert.h>
#include <fcntl.h>
#include <linux/can.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int carot_can_main(void);
static unsigned consumed, replies, claims, releases;
static const double expected[] = {-0.02, 0.06};

int claim_mmio(const char *name, size_t length)
{
    assert(length == strlen("spi@60040000") && strcmp(name, "spi@60040000") == 0);
    ++claims;
    return 0;
}

int release_mmio(const char *name, size_t length)
{
    assert(length == strlen(name) && claims == 1);
    ++releases;
    return 0;
}

int __wrap_openat(int dirfd, const char *name, int flags, ...)
{
    assert(dirfd == -2 && strcmp(name, "spi") == 0);
    (void)flags;
    return 7;
}

ssize_t __wrap_read(int fd, void *buf, size_t bytes)
{
    assert(fd == 7 && bytes >= 2 * sizeof(struct can_frame));
    struct can_frame *frames = buf;
    size_t count = consumed == 0 ? 1 : 2;
    for (size_t i = 0; i < count; ++i, ++consumed) {
        const unsigned word = consumed % 8;
        frames[i] = (struct can_frame){.len = 8};
        if (consumed >= 16) {
            double end = NAN;
            memcpy(frames[i].data, &end, 8);
        } else if (word >= 6) {
            uint64_t size = word == 6 ? 100 : 64;
            memcpy(frames[i].data, &size, 8);
        } else {
            double offset = 0;
            if (word == 2) offset = consumed < 8 ? 20 : 60;
            if (word == 5) offset = consumed < 8 ? 60 : 100;
            memcpy(frames[i].data, &offset, 8);
        }
    }
    return (ssize_t)count;
}

ssize_t __wrap_write(int fd, const void *buf, size_t bytes)
{
    const struct can_frame *frame = buf;
    double result;
    assert(fd == 7 && bytes == sizeof(*frame) && frame->can_id == 'R' && frame->len == 8);
    memcpy(&result, frame->data, sizeof(result));
    assert(replies < 2 && fabs(result - expected[replies]) < 1e-12);
    ++replies;
    return 1;
}

int main(void)
{
    assert(carot_can_main() == 0);
    assert(replies == 2 && claims == 1 && releases == 1);
    puts("CAN frame batching, steering replies, and MMIO lifecycle passed");
    return 0;
}
