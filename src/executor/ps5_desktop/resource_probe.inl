// Default-OFF descriptor-only diagnostics. No guest reads, admission or writes.
void CaptureFailedGen5Resources(
    const std::uint64_t shader_address,
    const Lsx4::Ps5Desktop::Gen5ComputeProgramInfo& program,
    const char* const route) {
#ifdef __ANDROID__
    static const bool enabled = access(
        "/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-resource-capture",
        F_OK) == 0;
    if (!enabled) return;
    static std::atomic<std::uint32_t> captures{};
    const auto capture = captures.fetch_add(1u, std::memory_order_relaxed);
    if (capture >= 32u) return;
    __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-RESOURCE",
        "failed capture=%u shader=0x%llx route=%s buffers=%zu images=%zu addresses=%zu",
        capture, static_cast<unsigned long long>(shader_address), route,
        program.buffers.size(), program.images.size(), program.addresses.size());
    for (std::size_t i = 0; i < std::min<std::size_t>(program.buffers.size(), 64u); ++i) {
        const auto& buffer = program.buffers[i];
        __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-RESOURCE",
            "buffer shader=0x%llx i=%zu addr=0x%llx bytes=0x%llx ud=%u words=%u "
            "rw=%u/%u/%u descriptor=%08x,%08x,%08x,%08x,%08x,%08x,%08x,%08x",
            static_cast<unsigned long long>(shader_address), i,
            static_cast<unsigned long long>(buffer.guest_address),
            static_cast<unsigned long long>(buffer.byte_count), buffer.user_data_dword,
            buffer.descriptor_dword_count, buffer.read ? 1u : 0u,
            buffer.written ? 1u : 0u, buffer.atomic ? 1u : 0u,
            buffer.descriptor[0], buffer.descriptor[1], buffer.descriptor[2],
            buffer.descriptor[3], buffer.descriptor[4], buffer.descriptor[5],
            buffer.descriptor[6], buffer.descriptor[7]);
    }
#else
    (void)shader_address;
    (void)program;
    (void)route;
#endif
}
