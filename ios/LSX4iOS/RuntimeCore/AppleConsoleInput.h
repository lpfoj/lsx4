// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <stdint.h>

#define LSX4_APPLE_PAD_BUTTON_MASK 0x11ffffu
#ifdef __cplusplus
extern "C" {
#endif


int executor_lsx4_apple_set_pad_button(uint32_t mask, int pressed);
#ifdef __cplusplus
}
#endif
