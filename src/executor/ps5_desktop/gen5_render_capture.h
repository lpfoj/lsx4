// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <span>
#include <sstream>
#include <string>
#include <vector>

namespace Lsx4::Ps5Desktop {




class Gen5RenderCapture {
    std::filesystem::path folder;
    std::ofstream events;
    std::map<std::string, std::uint32_t> keys;
    std::set<std::string> repeat_keys, files;
    std::uint32_t current{};
    std::size_t total{}, lines{};
    static constexpr std::size_t Budget = 64u * 1024u * 1024u;
    bool Valid(std::uint32_t id) const { return events.is_open() && events && id && id == current; }
    bool Store(std::uint32_t id, const std::string& tag, std::span<const std::uint8_t> data) {
        if (!Valid(id) || tag.empty() || tag.size() > 64u ||
            tag.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != std::string::npos ||
            data.size() > Budget - total) return false;
        const auto name = std::to_string(id) + "-" + tag + ".bin";
        if (!files.insert(name).second) return false;
        total += data.size();
        std::ofstream output(folder / name, std::ios::binary);
        output.write(reinterpret_cast<const char*>(data.data()), data.size());
        return bool(output);
    }
public:
    struct ImageShape {
        std::uint32_t width{}, height{}, format{};
    };



    static std::string DrawKey(std::uint64_t vs, std::uint64_t ps,
                               std::uint32_t width, std::uint32_t height,
                               std::uint32_t format, std::uint32_t vertices,
                               bool indexed, std::span<const ImageShape> images) {
        std::ostringstream key;
        key << "vs=" << vs << " ps=" << ps << " extent=" << width << 'x' << height
            << " vkformat=" << format << " vertices=" << vertices << " indexed=" << indexed;
        for (std::size_t i=0; i<std::min<std::size_t>(images.size(), 4u); ++i)
            key << " image" << i << '=' << images[i].width << 'x' << images[i].height
                << ':' << images[i].format;
        return key.str();
    }
    Gen5RenderCapture(const std::filesystem::path& root, std::uint64_t owner) {
        std::error_code error;
        if (!owner || root.empty() || !std::filesystem::is_regular_file(root / "diag-ps5-render-capture", error)) return;
        const auto parent = root / "ps5-render-captures";
        std::filesystem::create_directories(parent, error);
        if (error) return;
        folder = parent / std::to_string(owner);
        if (!std::filesystem::create_directory(folder, error) || error) return;
        events.open(folder / "events.log");



        std::ifstream repeats(root / "diag-ps5-render-capture-repeat");
        char line[514]{};
        for (unsigned i=0; i<8u && repeats.getline(line, sizeof(line)); ++i) {
            std::string key(line);
            if (!key.empty() && key.back()=='\r') key.pop_back();
            if (!key.empty() && key.size()<=512u) repeat_keys.insert(std::move(key));
        }
    }
    std::uint32_t Begin(const std::string& key) {
        if (!events.is_open() || !events || current >= 64u || key.size() > 512u) return 0;
        auto [it, fresh]=keys.try_emplace(key, 1u);
        if (!fresh) {
            if (!repeat_keys.contains(key) || it->second>=32u) return 0;
            const auto occurrence=++it->second;
            if ((occurrence & (occurrence-1u))!=0u) return 0;
        }
        ++current;
        Note(current, "draw " + key);
        if (repeat_keys.contains(key)) Note(current, "occurrence=" + std::to_string(it->second));
        return current;
    }
    void Note(std::uint32_t id, const std::string& value) {
        if (!Valid(id) || lines >= 4096u || value.size() > 4096u) return;
        ++lines;
        events << id << ' ' << value << '\n';
        events.flush();
    }
    bool Buffer(std::uint32_t id, const std::string& tag, std::span<const std::uint8_t> data) {
        return Store(id, tag, data.first(std::min<std::size_t>(data.size(), 128u)));
    }
    bool Shader(std::uint32_t id, const std::string& tag, std::span<const std::uint32_t> words) {


        if (words.size() < 5u || words.size() > 262144u || words[0] != 0x07230203u) return false;
        return Store(id, tag, {reinterpret_cast<const std::uint8_t*>(words.data()), words.size_bytes()});
    }
    bool Image(std::uint32_t id, const std::string& tag, std::span<const std::uint8_t> data,
               std::uint32_t width, std::uint32_t height, std::uint32_t bytes, std::uint32_t format) {
        if (!Valid(id) || !width || !height || !bytes || bytes > 16u ||
            std::uint64_t(width) * bytes > data.size() ||
            height > data.size() / (std::uint64_t(width) * bytes)) return false;
        const auto w = std::min(width, 160u), h = std::min(height, 90u);
        std::vector<std::uint8_t> sample(std::size_t(w) * h * bytes);
        for (std::uint32_t y = 0; y < h; ++y) {
            const auto source_y = std::uint64_t(y) * height / h;
            for (std::uint32_t x = 0; x < w; ++x) {
                const auto source_x = std::uint64_t(x) * width / w;
                std::memcpy(sample.data() + (std::size_t(y) * w + x) * bytes,
                    data.data() + (source_y * width + source_x) * bytes, bytes);
            }
        }
        if (!Store(id, tag, sample)) return false;
        Note(id, "image " + tag + " source=" + std::to_string(width) + "x" + std::to_string(height) +
             " sample=" + std::to_string(w) + "x" + std::to_string(h) + " bytes=" + std::to_string(bytes) +
             " vkformat=" + std::to_string(format));
        return true;
    }
};
}
