// SPDX-License-Identifier: GPL-2.0-or-later
// Included inside the PS5 runtime namespace, after checked-memory/APR helpers.
// Current SDK route is opt-in with scoped_imports; the legacy path is retained.

bool TryAprLifecycleCurrent(const Lsx4::Translation::HleBridgeRequest& request,
    unsigned mode, std::uint64_t& result) {
    const auto address = request.integer_arguments[0];
    constexpr auto Invalid = UINT32_C(0x80020003), Fault = UINT32_C(0x80020101);
    if (!address) {result = mode == 2 ? OrbisError(Invalid) : mode == 3 ? OrbisError(UINT32_C(0x80020001)) : 0; return true;}
    const std::lock_guard lock{g_runtime.mutex};
    if (mode == 7) {result = 0; return true;} // APR auxiliary destructor owns no buffer
    if (mode == 5) {g_runtime.apr_command_buffers.erase(address); result = 0; return true;}
    if (mode == 1) {
        if (address > UINT64_MAX - 32) {result = OrbisError(Fault); return true;}
        const auto first = request.integer_arguments[1] ? request.integer_arguments[1] : address + 24;
        const auto second = request.integer_arguments[2] ? request.integer_arguments[2] : address + 32;
        if (!HasAccessLocked(first, 8, LSX4_PS5_GUEST_WRITE) || !HasAccessLocked(second, 8, LSX4_PS5_GUEST_WRITE)) {
            result = OrbisError(Fault); return true;
        }
        const std::uint64_t zero{};
        std::memcpy(reinterpret_cast<void*>(first), &zero, 8); std::memcpy(reinterpret_cast<void*>(second), &zero, 8);
        result = 0; return true;
    }
    if (!HasAccessLocked(address, 24, LSX4_PS5_GUEST_WRITE) ||
        (mode != 0 && !HasAccessLocked(address, 24, LSX4_PS5_GUEST_READ))) {result = OrbisError(Fault); return true;}
    std::array<std::uint8_t, 24> header{};
    if (mode == 0) {
        std::memcpy(reinterpret_cast<void*>(address), header.data(), 24);
        g_runtime.apr_command_buffers.erase(address); result = 0; return true;
    }
    std::memcpy(header.data(), reinterpret_cast<void*>(address), 24);
    std::uint64_t buffer{}; std::uint32_t size{};
    std::memcpy(&buffer, header.data() + 16, 8); std::memcpy(&size, header.data() + 12, 4);
    if (mode == 2) {
        if (buffer) {result = OrbisError(UINT32_C(0x80020010)); return true;}
        buffer = request.integer_arguments[1]; size = static_cast<std::uint32_t>(request.integer_arguments[2]);
        if (!buffer || (buffer & 3u) || !size || size > 64 * 1024 * 1024u || (size & 3u)) {result = OrbisError(Invalid); return true;}
    } else if (mode == 3 && (!buffer || !size)) {result = OrbisError(UINT32_C(0x80020001)); return true;}
    if (mode == 4) {
        header.fill(0); std::memcpy(reinterpret_cast<void*>(address), header.data(), 24);
        g_runtime.apr_command_buffers.erase(address); result = buffer; return true;
    }
    if (mode != 2 && mode != 3) {result = OrbisError(Invalid); return true;}
    header.fill(0); std::memcpy(header.data() + 12, &size, 4); std::memcpy(header.data() + 16, &buffer, 8);
    std::memcpy(reinterpret_cast<void*>(address), header.data(), 24);
    g_runtime.apr_command_buffers[address] = {.buffer = buffer, .size = size};
    result = 0; return true;
}

// Caller holds runtime.mutex. Admission, record bytes, and context are one
// transaction: a capacity/access failure must not advance gather/scatter state.
bool AppendAprCompactRecordLocked(std::uint64_t buffer, AprCommandBufferState& state,
    const Lsx4::Ps5Desktop::AprCompactRecord& record) {
    if (record.guest_size < 4 || record.guest_size > record.payload.size() ||
        state.write_offset > state.size || record.guest_size > state.size - state.write_offset ||
        state.buffer > UINT64_MAX - state.write_offset ||
        !HasAccessLocked(state.buffer + state.write_offset, record.guest_size, LSX4_PS5_GUEST_WRITE) ||
        !HasAccessLocked(buffer, 24, LSX4_PS5_GUEST_WRITE) ||
        !HasAccessLocked(buffer, 24, LSX4_PS5_GUEST_READ) || state.command_count >= INT32_MAX ||
        state.write_offset > UINT32_MAX - record.guest_size) return false;
    state.compact.records.emplace(state.write_offset, record);
    std::memset(reinterpret_cast<void*>(state.buffer + state.write_offset), 0, record.guest_size);
    std::memcpy(reinterpret_cast<void*>(state.buffer + state.write_offset), &record.guest_opcode, 4);
    state.write_offset += record.guest_size; ++state.command_count;
    const std::array<std::uint32_t, 2> visible{static_cast<std::uint32_t>(state.write_offset), static_cast<std::uint32_t>(state.command_count)};
    std::memcpy(reinterpret_cast<void*>(buffer + 4), visible.data(), sizeof(visible));
    return true;
}

bool TryAppendAprCompactRead(const Lsx4::Translation::HleBridgeRequest& request,
    unsigned mode, std::uint64_t& result) {
    using namespace Lsx4::Ps5Desktop;
    if (!g_runtime.scoped_imports.load(std::memory_order_acquire)) {
        result = OrbisError(UINT32_C(0x8002004e)); return true;
    }
    const auto buffer = request.integer_arguments[0];
    std::uint64_t file_offset{};
    if (mode == 0 && (request.guest_stack > UINT64_MAX - 8 ||
        !TryReadGuestBytes(request.guest_stack + 8, &file_offset, sizeof(file_offset)))) {
        result = OrbisError(UINT32_C(0x80020101)); return true;
    }
    const std::lock_guard lock{g_runtime.mutex};
    const auto found = g_runtime.apr_command_buffers.find(buffer);
    if (!buffer || mode > 4) {result = OrbisError(UINT32_C(0x80020003)); return true;}
    if (found == g_runtime.apr_command_buffers.end()) {result = OrbisError(UINT32_C(0x80020101)); return true;}
    auto& state = found->second;
    AprCompactRecord record{};
    if (mode == 4) {
        const std::uint32_t type = 7; std::memcpy(record.payload.data(), &type, 4);
        record.guest_size = 4;
        if (!AppendAprCompactRecordLocked(buffer, state, record)) {result = OrbisError(UINT32_C(0x80020101)); return true;}
        state.compact.read_context_valid = false;
        state.compact.file_id = 0; state.compact.next_destination = state.compact.next_file_offset = 0;
        std::uint32_t flags{}; std::memcpy(&flags, reinterpret_cast<const void*>(buffer), 4);
        flags &= ~UINT32_C(0x10000); std::memcpy(reinterpret_cast<void*>(buffer), &flags, 4);
        result = 0; return true;
    }
    if (mode != 0 && !state.compact.read_context_valid) {result = OrbisError(UINT32_C(0x80020003)); return true;}
    const auto file_id = mode == 0 ? static_cast<std::uint32_t>(request.integer_arguments[3]) : state.compact.file_id;
    const auto destination = mode == 0 ? request.integer_arguments[4]
        : mode == 1 ? state.compact.next_destination : request.integer_arguments[3];
    const auto size = request.integer_arguments[mode == 0 ? 5 : mode == 1 ? 3 : 4];
    if (mode != 0) file_offset = mode == 1 ? request.integer_arguments[4]
        : mode == 2 ? state.compact.next_file_offset : request.integer_arguments[5];
    if (!AprReadRangeValid(destination, size) || !AprFileOffsetValid(file_offset)) {
        result = OrbisError(UINT32_C(0x80020003)); return true;
    }
    if (!g_runtime.apr_files.contains(file_id)) {result = OrbisError(UINT32_C(0x80020002)); return true;}
    const std::uint32_t type = 1; std::memcpy(record.payload.data(), &type, 4);
    std::memcpy(record.payload.data() + 4, &file_id, 4);
    std::memcpy(record.payload.data() + 8, &destination, 8);
    std::memcpy(record.payload.data() + 16, &size, 8);
    std::memcpy(record.payload.data() + 24, &file_offset, 8);
    record.guest_size = AprCompactReadSize(mode, file_offset);
    record.guest_opcode = 0x17u + mode;
    // Destination may be mapped by an earlier AMM action, so access is checked
    // at ordered execution rather than prematurely at command construction.
    if (!AppendAprCompactRecordLocked(buffer, state, record)) {result = OrbisError(UINT32_C(0x80020101)); return true;}
    state.compact.read_context_valid = true; state.compact.file_id = file_id;
    state.compact.next_destination = destination + size;
    state.compact.next_file_offset = file_offset + size;
    std::uint32_t flags{}; std::memcpy(&flags, reinterpret_cast<const void*>(buffer), 4);
    flags |= UINT32_C(0x10000); std::memcpy(reinterpret_cast<void*>(buffer), &flags, 4);
    result = 0; return true;
}

std::shared_ptr<Lsx4::Ps5Desktop::AmprCommandEngine> GetAprEngine() {
    const std::lock_guard lock{g_runtime.mutex};
    if (g_runtime.shutdown_requested.load(std::memory_order_acquire)) return {};
    if (!g_runtime.apr_engine) {
        g_runtime.apr_engine = std::make_shared<Lsx4::Ps5Desktop::AmprCommandEngine>(
            [](std::uint64_t address, std::uint64_t& value) {
                return TryReadGuestBytes(address, &value, sizeof(value));
            });
    }
    return g_runtime.apr_engine;
}

void ShutdownAprEngine() {
    std::shared_ptr<Lsx4::Ps5Desktop::AmprCommandEngine> engine;
    {
        const std::lock_guard lock{g_runtime.mutex};
        engine = std::move(g_runtime.apr_engine);
    }
    if (engine) engine->Stop(); // memory callbacks acquire runtime.mutex
}

bool TryAppendAprSynchronization(const Lsx4::Translation::HleBridgeRequest& request,
    const std::uint32_t type, std::uint64_t& result) {
    if (!g_runtime.scoped_imports.load(std::memory_order_acquire)) {
        result = OrbisError(UINT32_C(0x8002004e)); return true;
    }
    const auto buffer = request.integer_arguments[0];
    const auto source = type == 4 ? request.integer_arguments[1]
        : static_cast<std::uint64_t>(static_cast<std::uint8_t>(request.integer_arguments[1]));
    const auto value = request.integer_arguments[type == 4 ? 2 : 3];
    const auto compare = static_cast<std::uint8_t>(request.integer_arguments[type == 4 ? 3 : 4]);
    if (buffer == 0 || (type == 4 && (source == 0 || (source & 7u) != 0 || compare > 6)) ||
        (type == 5 && (value > UINT32_MAX || compare > 6)) || (type == 6 && source >= 128)) {
        result = OrbisError(UINT32_C(0x80020003)); return true;
    }
    if (type != 4) {
        if (static_cast<std::uint8_t>(request.integer_arguments[2]) != 1 ||
            (type == 6 && (compare != 0 || static_cast<std::uint32_t>(request.integer_arguments[5]) != 0)) ||
            (type == 5 && static_cast<std::uint8_t>(request.integer_arguments[5]) != 0)) {
            result = OrbisError(UINT32_C(0x8002004e)); return true;
        }
        if (type == 5) {
            std::uint64_t flush{};
            if (request.guest_stack > UINT64_MAX - 16u ||
                !TryReadGuestBytes(request.guest_stack + 16u, &flush, sizeof(flush))) {
                result = OrbisError(UINT32_C(0x80020101)); return true;
            }
            if (static_cast<std::uint8_t>(flush) != 0) {
                result = OrbisError(UINT32_C(0x8002004e)); return true;
            }
        }
    }
    std::array<std::uint8_t, 0x20> record{};
    std::memcpy(record.data(), &type, sizeof(type)); record[4] = compare;
    std::memcpy(record.data() + 8, &source, sizeof(source));
    std::memcpy(record.data() + 16, &value, sizeof(value));
    result = TryAppendAprRecord(buffer, record.data(), record.size())
        ? 0 : OrbisError(UINT32_C(0x80020101)); return true;
}

bool TryAppendAmmCurrent(const Lsx4::Translation::HleBridgeRequest& request,
    std::uint32_t type, bool gpu_mask, std::uint64_t& result) {
    if (!g_runtime.scoped_imports.load(std::memory_order_acquire)) {
        result = OrbisError(UINT32_C(0x8002004e)); return true;
    }
    const auto buffer = request.integer_arguments[0], address = request.integer_arguments[1];
    const auto direct = type == 9 ? request.integer_arguments[2] : 0;
    const auto size = request.integer_arguments[type == 9 ? 3 : 2];
    const auto memory_type = static_cast<std::int32_t>(request.integer_arguments[type == 9 ? 4 : 3]);
    const auto protection = static_cast<std::uint32_t>(request.integer_arguments[type == 9 ? 5 : 4]);
    std::uint64_t mask{};
    if (gpu_mask) {
        if (type == 9) {
            if (request.guest_stack > UINT64_MAX - 8 || !TryReadGuestBytes(request.guest_stack + 8, &mask, 8)) {
                result = OrbisError(UINT32_C(0x80020101)); return true;
            }
        } else mask = request.integer_arguments[5];
        // Nondefault GPU mask ownership is not equivalent to mask zero.
        if (static_cast<std::uint8_t>(mask)) {result = OrbisError(UINT32_C(0x8002004e)); return true;}
    }
    if (!buffer || !address || !size || ((address | size | direct) & 0x3fff) || address > UINT64_MAX - size) {
        result = OrbisError(UINT32_C(0x80020003)); return true;
    }
    std::array<std::uint8_t, 48> record{};
    std::memcpy(record.data(), &type, 4); std::memcpy(record.data() + 4, &protection, 4);
    std::memcpy(record.data() + 8, &address, 8); std::memcpy(record.data() + 16, &size, 8);
    if (type == 9) {std::memcpy(record.data() + 24, &direct, 8); std::memcpy(record.data() + 32, &memory_type, 4);}
    else std::memcpy(record.data() + 24, &memory_type, 4);
    result = TryAppendAprRecord(buffer, record.data(), type == 9 ? 48 : 32)
        ? 0 : OrbisError(UINT32_C(0x80020010)); return true;
}

bool TrySubmitAprCurrent(const Lsx4::Translation::HleBridgeRequest& request,
    std::uint64_t& result, std::uint32_t domain = 0, std::uint32_t expected_bytes = 0) {
    using Engine = Lsx4::Ps5Desktop::AmprCommandEngine;
    const auto buffer = request.integer_arguments[0];
    const auto priority = static_cast<std::uint32_t>(request.integer_arguments[1]);
    const auto result_address = request.integer_arguments[2];
    const auto identifier_address = request.integer_arguments[3];
    std::vector<std::uint8_t> records;
    std::unordered_map<std::uint64_t, Lsx4::Ps5Desktop::AprCompactRecord> compact_records;
    {
        const std::lock_guard lock{g_runtime.mutex};
        const auto found = g_runtime.apr_command_buffers.find(buffer);
        if (buffer == 0 || priority > 6 || found == g_runtime.apr_command_buffers.end() ||
            found->second.write_offset == 0 || found->second.write_offset > found->second.size ||
            found->second.write_offset > UINT32_MAX) {
            result = OrbisError(Engine::InvalidArgument); return true;
        }
        const auto& state = found->second;
        if (domain > 1 || (expected_bytes && expected_bytes != state.write_offset)) {
            result = OrbisError(Engine::InvalidArgument); return true;
        }
        if ((result_address && !HasAccessLocked(result_address, 8, LSX4_PS5_GUEST_WRITE)) ||
            (identifier_address && !HasAccessLocked(identifier_address, 4, LSX4_PS5_GUEST_WRITE)) ||
            !HasAccessLocked(state.buffer, state.write_offset, LSX4_PS5_GUEST_READ)) {
            result = OrbisError(Engine::MemoryFault); return true;
        }
        records.resize(static_cast<std::size_t>(state.write_offset));
        std::memcpy(records.data(), reinterpret_cast<const void*>(state.buffer), records.size());
        compact_records = state.compact.records;
    }
    std::vector<Engine::Command> commands;
    for (std::size_t offset = 0; offset < records.size();) {
        if (records.size() - offset < 4) {result = OrbisError(Engine::MemoryFault); return true;}
        std::uint32_t type{}; std::memcpy(&type, records.data() + offset, 4);
        const auto compact = compact_records.find(offset);
        const bool stored = compact != compact_records.end();
        const std::size_t size = stored ? compact->second.guest_size : type == 1 || type == 2 || type == 9 ? 0x30 : 0x20;
        std::uint32_t stored_type{};
        if (stored) std::memcpy(&stored_type, compact->second.payload.data(), 4);
        const auto guest_type = type;
        if (stored) type = stored_type;
        if (type < 1 || type > 10 || (type == 7 && !stored) ||
            (stored && compact->second.guest_opcode != guest_type) || size > records.size() - offset) {
            result = OrbisError(Engine::InvalidArgument); return true;
        }
        if (type == 7) {offset += size; continue;}
        const auto* record = stored ? compact->second.payload.data() : records.data() + offset;
        Engine::Command command{}; command.offset = static_cast<std::uint32_t>(offset);
        std::uint64_t source{}, value{};
        std::memcpy(&source, record + 8, 8); std::memcpy(&value, record + 16, 8);
        if (type == 1) {
            std::uint32_t file_id{}; std::memcpy(&file_id, record + 4, 4);
            std::uint64_t file_offset{}; std::memcpy(&file_offset, record + 24, 8);
            std::filesystem::path path;
            {
                const std::lock_guard lock{g_runtime.mutex};
                const auto found = g_runtime.apr_files.find(file_id);
                if (found == g_runtime.apr_files.end()) {result = OrbisError(UINT32_C(0x80020002)); return true;}
                path = found->second;
                if (source > UINT64_MAX - value || file_offset > static_cast<std::uint64_t>(std::numeric_limits<off_t>::max())) {
                    result = OrbisError(Engine::MemoryFault); return true;
                }
            }
            auto stream = std::shared_ptr<std::FILE>(std::fopen(path.string().c_str(), "rb"), std::fclose);
            if (!stream) {result = OrbisError(UINT32_C(0x80020002)); return true;}
            command.action = [stream, source, value, file_offset]() -> std::uint32_t {
                if (::fseeko(stream.get(), static_cast<off_t>(file_offset), SEEK_SET) != 0) return UINT32_C(0x80020005);
                std::array<std::uint8_t, 64 * 1024> bytes{};
                for (std::uint64_t copied = 0; copied < value;) {
                    if (g_runtime.shutdown_requested.load(std::memory_order_acquire)) return Engine::Cancelled;
                    const auto count = static_cast<std::size_t>(std::min<std::uint64_t>(bytes.size(), value - copied));
                    const auto actual = std::fread(bytes.data(), 1, count, stream.get());
                    if (actual && !TryWriteGuestBytes(source + copied, bytes.data(), actual)) return Engine::MemoryFault;
                    if (actual != count) return UINT32_C(0x80020005);
                    copied += actual;
                }
                return 0;
            };
        } else if (type == 2) {
            AprCompletionEvent event{}; event.event_queue = source; event.ident = value;
            std::memcpy(&event.user_data, record + 24, 8);
            std::memcpy(&event.completion_token, record + 32, 8);
            command.action = [event]() -> std::uint32_t {
                std::array<std::uint8_t, 0x20> data{};
                const std::int16_t filter = -16; const std::uint16_t flags = 0x20;
                std::memcpy(data.data(), &event.ident, 8); std::memcpy(data.data()+8, &filter, 2);
                std::memcpy(data.data()+10, &flags, 2);
                std::memcpy(data.data()+16, &event.completion_token, 8);
                std::memcpy(data.data()+24, &event.user_data, 8);
                {
                    const std::lock_guard lock{g_runtime.mutex};
                    const auto queue = g_runtime.guest_event_queues.find(event.event_queue);
                    if (queue == g_runtime.guest_event_queues.end()) return Engine::InvalidArgument;
                    queue->second.push_back(data);
                }
                g_runtime.guest_event_queue_condition.notify_all(); return 0;
            };
        } else if (type == 3) {
            command.action = [source, value]() -> std::uint32_t {
                return source != 0 && (source & 7u) == 0 && TryWriteGuestBytes(source, &value, sizeof(value))
                    ? 0 : Engine::MemoryFault;
            };
        } else if (type >= 8) {
            std::uint32_t protection{}; std::int32_t memory_type{}; std::uint64_t direct{};
            std::memcpy(&protection, record + 4, 4);
            std::memcpy(&memory_type, record + (type == 9 ? 32 : 24), 4);
            if (type == 9) std::memcpy(&direct, record + 24, 8);
            if (!source || !value || ((source | value | direct) & 0x3fff) || source > UINT64_MAX - value) {
                result = OrbisError(Engine::InvalidArgument); return true;
            }
            command.action = [type, source, value, direct, protection, memory_type] {
                return ExecuteAmmCurrent(type, source, value, direct, protection, memory_type);
            };
        } else {
            command.kind = type == 4 ? Engine::Command::Kind::WaitAddress
                : type == 5 ? Engine::Command::Kind::WaitCounter : Engine::Command::Kind::WriteCounter;
            command.source = source; command.value = value; command.compare = record[4];
            if ((type == 4 && (source == 0 || (source & 7u) != 0)) ||
                (type == 5 && (source >= 256 || value > UINT32_MAX)) ||
                (type == 6 && source >= 128) || (type != 6 && command.compare > 6)) {
                result = OrbisError(Engine::InvalidArgument); return true;
            }
        }
        commands.push_back(std::move(command)); offset += size;
    }
    auto engine = GetAprEngine();
    if (!engine) {result = OrbisError(Engine::Cancelled); return true;}
    bool admission_fault = false;
    auto completion = engine->Submit(priority, std::move(commands),
        [result_address](std::uint32_t error, std::uint32_t offset) {
            const std::array<std::uint32_t, 2> data{error, offset};
            return result_address == 0 || TryWriteGuestBytes(result_address, data.data(), sizeof(data));
        }, [&](const std::shared_ptr<Engine::Completion>& accepted) {
            const std::lock_guard lock{g_runtime.mutex};
            if (g_runtime.shutdown_requested.load(std::memory_order_acquire)) return false;
            if ((identifier_address && !HasAccessLocked(identifier_address, 4, LSX4_PS5_GUEST_WRITE)) ||
                (result_address && !HasAccessLocked(result_address, 8, LSX4_PS5_GUEST_WRITE))) {
                admission_fault = true; return false;
            }
            if (identifier_address != 0) {
                std::uint32_t identifier{};
                do {identifier = g_runtime.next_apr_submission_id++;}
                while (!identifier || g_runtime.apr_async_submissions.contains(identifier) || g_runtime.apr_submissions.contains(identifier));
                g_runtime.apr_async_submissions.emplace(identifier, accepted);
                std::memcpy(reinterpret_cast<void*>(identifier_address), &identifier, sizeof(identifier));
            }
            return true;
        }, domain);
    if (!completion) {result = OrbisError(admission_fault ? Engine::MemoryFault : Engine::Cancelled); return true;}
    result = 0; return true;
}

bool TrySubmitAmmCurrent(const Lsx4::Translation::HleBridgeRequest& request,
    unsigned outputs, std::uint64_t& result) {
    if (!g_runtime.scoped_imports.load(std::memory_order_acquire)) {result = OrbisError(UINT32_C(0x8002004e)); return true;}
    const auto bytes = static_cast<std::uint32_t>(request.integer_arguments[1]);
    Lsx4::Translation::HleBridgeRequest translated{};
    {
        const std::lock_guard lock{g_runtime.mutex};
        const auto found = std::find_if(g_runtime.apr_command_buffers.begin(), g_runtime.apr_command_buffers.end(),
            [&](const auto& entry) {return entry.second.buffer == request.integer_arguments[0];});
        if (found == g_runtime.apr_command_buffers.end() || !bytes) {result = OrbisError(UINT32_C(0x80020003)); return true;}
        translated.integer_arguments[0] = found->first;
    }
    translated.integer_arguments[1] = static_cast<std::uint32_t>(request.integer_arguments[2]);
    translated.integer_arguments[2] = outputs == 2 ? request.integer_arguments[3] : 0;
    translated.integer_arguments[3] = outputs == 2 ? request.integer_arguments[4] : outputs == 1 ? request.integer_arguments[3] : 0;
    if (outputs == 1 && !translated.integer_arguments[3]) {result = OrbisError(UINT32_C(0x80020003)); return true;}
    return TrySubmitAprCurrent(translated, result, 1, bytes);
}

bool TryWaitAprCurrent(std::uint32_t identifier, std::uint64_t& result) {
    std::shared_ptr<Lsx4::Ps5Desktop::AmprCommandEngine::Completion> completion;
    {
        const std::lock_guard lock{g_runtime.mutex};
        const auto found = g_runtime.apr_async_submissions.find(identifier);
        if (found == g_runtime.apr_async_submissions.end()) {
            result = OrbisError(UINT32_C(0x80020002)); return true;
        }
        completion = found->second;
        g_runtime.apr_async_submissions.erase(found); // one waiter claims this ID
    }
    const auto error = Lsx4::Ps5Desktop::AmprCommandEngine::Wait(completion, g_runtime.shutdown_requested);
    result = error == 0 ? 0 : OrbisError(error); return true;
}
