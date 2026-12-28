// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cmath>
#include <cstdint>
#include <algorithm>

namespace Input {

struct VirtualPadMotionState {
    bool active{};
    std::uint64_t last_sample{};
    float pitch{}, yaw{}, pitch_rate{}, yaw_rate{};
    float roll_z{}, roll_w{1.0f};
};

// Diagnostic, explicitly opted-in input mapping for hosts without motion sensors.
// Hold both stick-clicks to roll the virtual pad; L1 reverses the roll direction.
// Hold L2 as well to shake. No game state or mission completion is modified.
// Neutral/unavailable paths leave the caller's original pad report byte-for-byte.
template <class PadData>
bool ApplyVirtualPadMotion(PadData& pad, bool enabled, bool physical_sensors,
                           std::uint64_t sample_microseconds) {
    constexpr std::uint32_t stick_chord = 0x2 | 0x4;
    const auto buttons = static_cast<std::uint32_t>(pad.buttons);
    if (!enabled || physical_sensors || (buttons & stick_chord) != stick_chord) {
        return false;
    }
    constexpr float half_sqrt_two = 0.7071067811865475f;
    const float sign = (buttons & 0x400) != 0 ? -1.0f : 1.0f;
    // Unit quaternion, quarter-turn about the pad's roll axis. Acceleration is
    // in the Orbis report's gravity units; angular velocity is radians/second.
    // Acceleration is the reaction to gravity, not the gravity vector itself.
    pad.orientation = {0.0f, 0.0f, -sign * half_sqrt_two, half_sqrt_two};
    pad.acceleration = {-sign, 0.0f, 0.0f};
    pad.angularVelocity = {0.0f, 0.0f, 0.0f};
    if ((buttons & 0x100) != 0) {
        // Phase depends on a monotonic input timestamp, not guest read count:
        // repeated reads of one sample return identical motion.
        constexpr double period_us = 250000.0;
        constexpr double two_pi = 6.283185307179586;
        const double phase = static_cast<double>(sample_microseconds % 250000) *
                             two_pi / period_us;
        const float shake = static_cast<float>(std::sin(phase));
        pad.acceleration.y = 2.8f * shake;
        pad.angularVelocity.x = 6.0f * shake;
    }
    return true;
}

// Continuous virtual motion from ordinary input. State belongs to one pad and
// callers serialize it. No timers, game memory, camera or mission state involved.
template <class PadData>
bool ApplyVirtualPadAim(PadData& pad, VirtualPadMotionState& state,
                       bool enabled, bool physical_sensors,
                       std::uint64_t sample_microseconds) {
    if (!enabled || physical_sensors) {
        state = {};
        return false;
    }
    const auto buttons = static_cast<std::uint32_t>(pad.buttons);
    const bool held = (buttons & 0x6) == 0x6;
    if (!held && !state.active) return false;
    if (!state.active || sample_microseconds < state.last_sample) {
        state = {true, sample_microseconds};
    }
    // Releasing the controls stops rotation; it does not unplug the emulated
    // sensor or erase gravity. Preserve the pose until explicit recenter/disable.
    float shake_y = 0.0f, shake_x_rate = 0.0f;
    if (held) {
        ApplyVirtualPadMotion(pad, true, false, sample_microseconds);
        state.roll_z = pad.orientation.z;
        state.roll_w = pad.orientation.w;
        shake_y = pad.acceleration.y;
        shake_x_rate = pad.angularVelocity.x;
    }
    const auto axis = [](const unsigned value) {
        const int centered = static_cast<int>(std::min(value, 255u)) - 128;
        if (std::abs(centered) <= 16) return 0.0f;
        return std::clamp(static_cast<float>(centered) / 127.0f, -1.0f, 1.0f);
    };
    const float horizontal = !held ? 0.0f : std::clamp(axis(pad.rightStick.x) +
        ((buttons & 0x20) != 0 ? 1.0f : 0.0f) -
        ((buttons & 0x80) != 0 ? 1.0f : 0.0f), -1.0f, 1.0f);
    const float vertical = !held ? 0.0f : std::clamp(axis(pad.rightStick.y) +
        ((buttons & 0x40) != 0 ? 1.0f : 0.0f) -
        ((buttons & 0x10) != 0 ? 1.0f : 0.0f), -1.0f, 1.0f);
    if (held && (buttons & 0x800) != 0) { // Explicit virtual recenter: R1 + stick chord.
        state.pitch = state.yaw = state.pitch_rate = state.yaw_rate = 0.0f;
        state.last_sample = sample_microseconds;
    }
    if (sample_microseconds > state.last_sample) {
        // A pause/long gap is not accumulated motion. Cap at one 10-Hz sample.
        const float dt = static_cast<float>(std::min<std::uint64_t>(
            sample_microseconds - state.last_sample, 100000)) / 1000000.0f;
        const float pitch = std::clamp(state.pitch - vertical * 0.7f * dt, -1.1f, 1.1f);
        const float yaw = std::clamp(state.yaw - horizontal * 0.7f * dt, -1.1f, 1.1f);
        state.pitch_rate = (pitch - state.pitch) / dt;
        state.yaw_rate = (yaw - state.yaw) / dt;
        state.pitch = pitch;
        state.yaw = yaw;
        state.last_sample = sample_microseconds;
    }
    const float sx = std::sin(state.pitch * 0.5f), cx = std::cos(state.pitch * 0.5f);
    const float sy = std::sin(state.yaw * 0.5f), cy = std::cos(state.yaw * 0.5f);
    const float bz = state.roll_z, bw = state.roll_w;
    // Aim in world axes, then roll the controller in its own axes. The order is
    // essential: base-roll * aim would turn horizontal aiming into vertical aiming.
    // This is the same coordinate convention as shadPS4's emulated world motion.
    // q = yaw * pitch * base-roll.
    pad.orientation = {bw*cy*sx + bz*sy*cx, bw*sy*cx - bz*cy*sx,
                       bz*cy*cx - bw*sy*sx, bw*cy*cx + bz*sy*sx};
    const auto& q = pad.orientation;
    pad.acceleration = {2.0f*(q.x*q.y + q.w*q.z),
                        1.0f - 2.0f*(q.x*q.x + q.z*q.z) + shake_y,
                        2.0f*(q.y*q.z - q.x*q.w)};
    const float roll_sin = 2.0f*bz*bw, roll_cos = 1.0f - 2.0f*bz*bz;
    const float yaw_body_y = std::cos(state.pitch)*state.yaw_rate;
    pad.angularVelocity = {roll_cos*state.pitch_rate + roll_sin*yaw_body_y + shake_x_rate,
                           -roll_sin*state.pitch_rate + roll_cos*yaw_body_y,
                           -std::sin(state.pitch)*state.yaw_rate};
    // Digital virtual triggers represent full presses; genuine nonzero analog
    // values and every physical sensor path retain their existing semantics.
    if (held && (buttons & 0x200) != 0 && pad.analogButtons.r2 == 0) pad.analogButtons.r2 = 255;
    return true;
}

} // namespace Input
