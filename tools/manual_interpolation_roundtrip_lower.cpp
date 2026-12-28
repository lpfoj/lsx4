
#include "shader_recompiler/backend/spirv/manual_interpolation_geometry.h"
#include "shader_recompiler/backend/spirv/manual_interpolation_split.h"
#include <fstream>
#include <iostream>
#include <stdexcept>
using Words = std::vector<std::uint32_t>;
static Words load(const char* path) {
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    const auto size = f.tellg();
    if (size < 20 || size > 1048576 || size % 4) throw std::runtime_error("module size");
    Words words(size_t(size) / 4);
    f.seekg(0); f.read(reinterpret_cast<char*>(words.data()), size);
    if (!f) throw std::runtime_error("module read");
    return words;
}
static void save(const char* path, const Words& words) {
    std::ofstream f(path, std::ios::binary);
    f.write(reinterpret_cast<const char*>(words.data()), words.size() * 4);
    if (!f) throw std::runtime_error("module write");
}
int main(int argc, char** argv) {
    if (argc != 5 && !(argc == 6 && (std::string(argv[5]) == "--split" ||
                                     std::string(argv[5]) == "--positions"))) return 2;
    Shader::Backend::SPIRV::ManualInterpolationGeometry bridge;
    std::string error;
    if (!Shader::Backend::SPIRV::LowerManualInterpolationWithGeometry(
            load(argv[1]), load(argv[2]), 3, {128,128,1024,256,112}, bridge, error,
            argc == 6 && std::string(argv[5]) == "--positions")) {
        std::cerr << error << '\n'; return 1;
    }
    if (argc == 6 && std::string(argv[5]) == "--split" &&
        !Shader::Backend::SPIRV::SplitManualInterpolationInterface(bridge)) {
        std::cerr << "unsupported split consumer; original pair retained\n"; return 1;
    }
    save(argv[3], bridge.pixel); save(argv[4], bridge.geometry);
    std::cout << "lowered fragments=" << bridge.pixel.size()
              << " geometry=" << bridge.geometry.size() << '\n';
}
