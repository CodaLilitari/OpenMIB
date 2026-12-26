#include "openmib.h"
#include <stdio.h>
#include <string.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "line %d: %s\n", __LINE__, #test); return 1; } } while (0)

int main(void) {
    uint8_t bytes[] = {13, 21, 34, 55, 89, 144, 233};
    uint8_t out[9], expected[9];
    for (size_t pos = 0; pos <= sizeof bytes + 1; ++pos) {
        for (size_t count = 0; count <= sizeof bytes + 1; ++count) {
            om_stream s = {bytes, sizeof bytes, pos};
            int accept = pos + count <= sizeof bytes;
            memset(out, 0x55, sizeof out);
            memset(expected, 0x55, sizeof expected);
            if (accept) memcpy(expected + 1, bytes + pos, count);
            CHECK(om_read_bytes(&s, out + 1, count) == accept);
            CHECK(s.position == pos + (accept ? count : 0));
            CHECK(!memcmp(out, expected, sizeof out));
        }
    }
    om_stream s = {bytes, sizeof bytes, 1};
    CHECK(!om_read_bytes(NULL, out, 1));
    CHECK(!om_read_bytes(&s, NULL, 1));
    CHECK(!om_read_bytes(&s, out, SIZE_MAX));
    CHECK(s.position == 1);
    CHECK(om_read_bytes(&s, bytes + 2, 5));
    CHECK(s.position == 6 && bytes[2] == 21 && bytes[6] == 144);
    om_stream empty = {NULL, 0, 0};
    CHECK(om_read_bytes(&empty, NULL, 0));
    CHECK(!om_read_bytes(&empty, out, 1));
    return 0;
}
