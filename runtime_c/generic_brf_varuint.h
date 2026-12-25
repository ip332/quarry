#ifndef QUARRY_GENERIC_BRF_VARUINT_H
#define QUARRY_GENERIC_BRF_VARUINT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// BRF counts and lengths use unsigned LEB128 and must fit the host offset type.
static inline bool read_varuint(const uint8_t* p, size_t n, size_t* cursor, size_t* out) {
    size_t value = 0U;
    unsigned shift = 0U;
    while (*cursor < n && shift < sizeof(size_t) * 8U) {
        const uint8_t byte = p[(*cursor)++];
        if (shift >= sizeof(size_t) * 8U - 7U && (byte & 0x7fU) > (SIZE_MAX >> shift))
            return false;
        value |= ((size_t)(byte & 0x7fU)) << shift;
        if ((byte & 0x80U) == 0U) {
            // BRF specifies a single byte for zero.
            if (value == 0U && shift != 0U)
                return false;
            *out = value;
            return true;
        }
        shift += 7U;
    }
    return false;
}

#endif
