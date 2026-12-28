// PS5 Current-JIT AVX memory forms observed in Sons' FMOD/Unity workers.
// Included only under LSX4_PS5_DESKTOP_PATH; no change to PS4/FEX admission.
bool CanExecutePs5VectorMemory(const LsxDecodedOp& ir) {
    const auto mnemonic = static_cast<X86Mnemonic>(ir.mnemonic);
    if (mnemonic == X86_MNEMONIC_VZEROUPPER) {
        return ir.decoded.encoding == X86_INSTRUCTION_ENCODING_VEX &&
               ir.operand_count == 0;
    }
    if (ir.decoded.encoding != X86_INSTRUCTION_ENCODING_VEX ||
        (ir.decoded.address_width != 32 && ir.decoded.address_width != 64)) {
        return false;
    }
    const auto valid_vector = [](const LsxOperandRecord& operand) {
        return IsXmmOperand(operand) &&
               ((operand.size == 128 && operand.reg.value >= X86_REGISTER_XMM0 &&
                 operand.reg.value <= X86_REGISTER_XMM15) ||
                (operand.size == 256 && operand.reg.value >= X86_REGISTER_YMM0 &&
                 operand.reg.value <= X86_REGISTER_YMM15));
    };
    if (mnemonic == X86_MNEMONIC_VMOVNTPS) {
        return ir.operand_count == 2 &&
               ir.operands[0].type == X86_OPERAND_TYPE_MEMORY &&
               valid_vector(ir.operands[1]) &&
               ir.operands[0].size == ir.operands[1].size;
    }
    const bool double_lanes = mnemonic == X86_MNEMONIC_VGATHERDPD;
    // Integer gather copies exactly the same 32-bit lane bits as DPS.
    const bool dword_lanes = mnemonic == X86_MNEMONIC_VGATHERDPS ||
                             mnemonic == X86_MNEMONIC_VPGATHERDD;
    if ((!dword_lanes && !double_lanes) || ir.operand_count != 3 ||
        !valid_vector(ir.operands[0]) || !valid_vector(ir.operands[2]) ||
        ir.operands[0].size != ir.operands[2].size ||
        ir.operands[1].type != X86_OPERAND_TYPE_MEMORY) {
        return false;
    }
    const auto& memory = ir.operands[1].mem;
    LsxOperandRecord index_operand = ir.operands[0];
    // DPD has 32-bit VSIB indices in XMM even for the 256-bit destination.
    if (double_lanes) index_operand.size = 128;
    index_operand.reg.value = memory.index;
    DecodedGpr base{};
    if (!valid_vector(index_operand) ||
        (memory.base != X86_REGISTER_NONE && !DecodeGprRegister(memory.base, base)) ||
        (memory.scale != 1 && memory.scale != 2 && memory.scale != 4 && memory.scale != 8)) {
        return false;
    }
    std::size_t destination{}, mask{}, index{};
    return TryDecodeXmmRegister(ir.operands[0].reg.value, destination) &&
           TryDecodeXmmRegister(ir.operands[2].reg.value, mask) &&
           TryDecodeXmmRegister(memory.index, index) &&
           destination != mask && destination != index && mask != index;
}

bool ExecutePs5VectorMemory(LsxMachineImage& state, const LsxDecodedOp& ir) {
    if (!CanExecutePs5VectorMemory(ir)) {
        return false;
    }
    if (ir.mnemonic == X86_MNEMONIC_VZEROUPPER) {
        // This is architectural state, not just an AVX/SSE performance hint.
        // PS5 executes in 64-bit mode: preserve XMM0..15 and clear YMM[255:128].
        for (auto& vector : state.ymm) {
            std::fill(vector.begin() + 16, vector.end(), std::uint8_t{});
        }
        return true;
    }
    if (ir.mnemonic == X86_MNEMONIC_VMOVNTPS) {
        const auto bytes = static_cast<std::uint32_t>(ir.operands[0].size / 8u);
        const auto segment = SegmentBase(state, ir.operands[0].mem.segment);
        auto address = ResolveGuestOperandAddress(state, ir.decoded, ir.operands[0]) - segment;
        if (ir.decoded.address_width == 32) {
            address = static_cast<std::uint32_t>(address);
        }
        address += segment;
        if ((address & (bytes - 1u)) != 0) {
            RaiseGuestMemoryFault("unaligned non-temporal store", address, bytes);
        }
        std::size_t source{};
        TryDecodeXmmRegister(ir.operands[1].reg.value, source);
        // Non-temporal is a cache hint, not permission to omit the write or
        // weaken visibility. Use the established checked guest store route.
        CopyBytesToGuest(address, state.ymm[source].data(), bytes);
        return true;
    }

    std::size_t destination{}, mask{}, index{};
    TryDecodeXmmRegister(ir.operands[0].reg.value, destination);
    TryDecodeXmmRegister(ir.operands[2].reg.value, mask);
    TryDecodeXmmRegister(ir.operands[1].mem.index, index);
    const auto bytes = static_cast<std::size_t>(ir.operands[0].size / 8u);
    const auto lane_bytes = ir.mnemonic == X86_MNEMONIC_VGATHERDPD ? 8u : 4u;
    const auto& memory = ir.operands[1].mem;
    std::uint64_t base = 0;
    if (memory.base != X86_REGISTER_NONE) {
        DecodedGpr decoded_base{};
        DecodeGprRegister(memory.base, decoded_base);
        base = ReadGuestGpr64(state, decoded_base.reg);
    }
    if (memory.disp.size != 0) {
        base += static_cast<std::uint64_t>(SignedMemoryDisplacement(ir.operands[1]));
    }
    const auto segment = SegmentBase(state, memory.segment);
    auto& output = state.ymm[destination];
    auto& completion = state.ymm[mask];
    // AVX2 gather is restartable: publish each successful lane and clear its
    // mask before the next possibly faulting read. Never pre-read masked lanes.
    std::fill(output.begin() + bytes, output.end(), std::uint8_t{});
    std::fill(completion.begin() + bytes, completion.end(), std::uint8_t{});
    // Intel's VEX gather pseudocode sign-extends every mask lane before any
    // read. On a fault the remaining lanes must expose that normalized mask.
    for (std::size_t offset = 0; offset < bytes; offset += lane_bytes) {
        const auto enabled = (completion[offset + lane_bytes - 1] & 0x80u) != 0;
        std::fill_n(completion.data() + offset, lane_bytes,
                    enabled ? std::uint8_t{0xff} : std::uint8_t{});
    }
    std::array<std::uint64_t, 8> addresses{};
    std::array<std::size_t, 8> offsets{};
    std::uint32_t count{};
    for (std::size_t offset = 0; offset < bytes; offset += lane_bytes) {
        if ((completion[offset + lane_bytes - 1] & 0x80u) == 0) continue;
        const auto lane = LoadUnaligned<std::int32_t>(
            state.ymm[index].data() + (offset / lane_bytes) * sizeof(std::int32_t));
        auto address = base + static_cast<std::uint64_t>(static_cast<std::int64_t>(lane)) * memory.scale;
        if (ir.decoded.address_width == 32) address = static_cast<std::uint32_t>(address);
        addresses[count] = segment + address;
        offsets[count++] = offset;
    }
    std::array<std::uint8_t, 32> gathered{};
    if (count > 1u && TryReadPs5GatherBytes(addresses.data(), count, lane_bytes, gathered.data())) {
        // The complete set was read under one mapping lease, so no lane can
        // fault here. Publish only those enabled lanes and their completion.
        for (std::uint32_t lane = 0; lane < count; ++lane) {
            std::memcpy(output.data() + offsets[lane], gathered.data() + lane * lane_bytes, lane_bytes);
        }
        std::fill(completion.begin(), completion.end(), std::uint8_t{});
        return true;
    }
    // A cache/permission/range miss changed no architectural lane. Keep the
    // old ordered reads and partial completion, including ignore-bad-access.
    for (std::uint32_t lane = 0; lane < count; ++lane) {
        std::uint64_t value{};
        CopyBytesFromGuest(addresses[lane], &value, lane_bytes);
        std::memcpy(output.data() + offsets[lane], &value, lane_bytes);
        std::fill_n(completion.data() + offsets[lane], lane_bytes, std::uint8_t{});
    }
    return true;
}
