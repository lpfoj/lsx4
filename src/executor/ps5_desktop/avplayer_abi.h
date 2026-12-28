// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "avplayer_guest_io.h"

namespace Lsx4::Ps5Desktop::AvPlayer {


struct InitDataEx {
    std::uint64_t size;
    MemoryCallbacks memory;
    FileCallbacks file;
    EventCallbacks event;
    std::uint64_t language;
    std::uint32_t debug;
    std::uint8_t auto_start, reserved[3];
    std::uint8_t threads[9 * 48];
    std::int32_t framebuffers;
    std::uint8_t tail[4];
};
struct SourceDetails {
    std::uint64_t path;
    std::uint32_t length, padding;
    std::uint8_t reserved[64];
    std::uint32_t type;
    std::uint8_t tail[44];
};
struct PostInitData {
    std::uint32_t demux_bytes, reserved;
    std::uint32_t video_type;
    std::uint8_t video_params[36];
    std::uint32_t audio_type;
    std::uint8_t audio_params[36];
    std::uint32_t http_context, ssl_context;
    std::uint8_t tail[56];
};
struct AudioDetails {
    std::uint16_t channels;
    std::uint16_t reserved;
    std::uint32_t sample_rate, bytes;
    char language[4];
};
struct VideoDetails {
    std::uint32_t width, height;
    float aspect;
    char language[4];
};
struct VideoDetailsEx {
    VideoDetails base;
    std::uint32_t reserved, crop_left, crop_right, crop_top, crop_bottom, pitch;
    std::uint8_t luma_depth, chroma_depth, full_range, reserved2[5];
    double framerate;
    std::uint32_t primaries, transfer;
    std::uint8_t reserved3[16];
};
union Details { AudioDetails audio; VideoDetails video; std::uint8_t bytes[16]; };
union DetailsEx { AudioDetails audio; VideoDetailsEx video; std::uint8_t bytes[80]; };
struct FrameInfo { std::uint64_t data, reserved, timestamp; Details details; };
struct FrameInfoEx { std::uint64_t data, reserved, timestamp; DetailsEx details; };
struct StreamInfo { std::uint32_t type, reserved; Details details; std::uint64_t duration; };
struct StreamInfoEx {
    std::uint64_t size;
    std::uint32_t type, reserved;
    DetailsEx details;
    std::uint64_t duration;
};
static_assert(sizeof(InitDataEx) == 560 && offsetof(InitDataEx, framebuffers) == 552);
static_assert(sizeof(SourceDetails) == 128 && offsetof(SourceDetails, type) == 80);
static_assert(sizeof(PostInitData) == 152 && offsetof(PostInitData, video_type) == 8);
static_assert(sizeof(VideoDetailsEx) == 80 && offsetof(VideoDetailsEx, framerate) == 48);
static_assert(sizeof(FrameInfo) == 40 && sizeof(FrameInfoEx) == 104);
static_assert(sizeof(StreamInfo) == 32 && sizeof(StreamInfoEx) == 104);
}
