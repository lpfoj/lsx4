// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <set>
#include <span>
#include <sstream>
#include <string>

namespace Lsx4::Ps5Desktop {


class AgcCommandCapture {
    std::ofstream events;
    std::set<std::string> draws;
    unsigned summaries{}, lines{};
    void Line(const std::string& value) {
        if (!events.is_open() || !events || lines >= 512u || value.size() > 4096u) return;
        ++lines;
        events << value << '\n';
        events.flush();
    }
public:
    AgcCommandCapture(const std::filesystem::path& root, std::uint64_t owner) {
        std::error_code error;
        if (!owner || root.empty() || !std::filesystem::is_regular_file(root / "diag-ps5-render-capture", error)) return;
        const auto parent = root / "ps5-command-captures";
        std::filesystem::create_directories(parent, error);
        if (error) return;
        const auto folder = parent / std::to_string(owner);
        if (!std::filesystem::create_directory(folder, error) || error) return;
        events.open(folder / "events.log");
    }
    bool Enabled() const { return events.is_open() && bool(events) && lines < 512u; }
    void Summary(std::uint32_t queue, std::uint32_t dwords, std::uint32_t count,
                 std::span<const std::uint32_t> opcodes, std::span<const std::uint32_t> nops) {
        if (!Enabled() || summaries >= 128u || opcodes.size() > 256u || nops.size() > 64u) return;
        std::ostringstream line;
        line << "submit=" << ++summaries << " queue=" << queue << " dwords=" << dwords
             << " draws=" << count << " ops=" << std::hex;
        for (unsigned i = 0; i < opcodes.size(); ++i) if (opcodes[i]) line << i << ':' << opcodes[i] << ',';
        line << " nop=";
        for (unsigned i = 0; i < nops.size(); ++i) if (nops[i]) line << i << ':' << nops[i] << ',';
        Line(line.str());
    }
    void Draw(const std::string& state) {
        if (!Enabled() || state.size() > 2048u || draws.size() >= 256u || !draws.insert(state).second) return;
        Line("draw " + state);
    }
};
}
