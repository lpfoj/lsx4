"""Execute production ImageInfo and detiler math against frozen AMD AddrLib fixtures.

Fixtures cover macro/micro mip boundaries, NPOT normalization, and Megaton's
actual Thin3D descriptor. No GPU or external AddrLib checkout is needed to run.
"""
import importlib.util
import json
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "funnel-arm/src/video_core"


def without_includes(source):
    return re.sub(r"^#include[^\n]*\n", "", source, flags=re.M)


def execution_source():
    data = json.loads((ROOT / "tests/fixtures/texture_mip_layout.json").read_text())
    text = r'''
#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <stdexcept>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <vector>
using u32=uint32_t;using u64=uint64_t;using s32=int32_t;using uint=uint32_t;
#define ASSERT(x) assert(x)
#define ASSERT_MSG(x,...) assert(x)
#define UNREACHABLE_MSG(...) throw std::runtime_error("unsupported layout")
namespace magic_enum {template<class T> std::string_view enum_name(T){return "unused";}}
'''
    text += without_includes((SOURCE / "amdgpu/tiling.h").read_text())
    text += without_includes((SOURCE / "amdgpu/tiling.cpp").read_text())
    sizes = without_includes((SOURCE / "texture_cache/tile.h").read_text())

    text += re.sub(r"constexpr (std::(?:pair|tuple)<)", r"inline \1", sizes)
    header = (SOURCE / "texture_cache/image_info.h").read_text()
    text += header[header.index("struct ImageProperties {"):header.index("\nstruct ImageInfo {")]
    text += r'''
struct ImageInfo {
 ImageProperties props{};u64 type{};
 struct {u32 levels=1,layers=1;} resources;
 struct {u32 width=1,height=1,depth=1;} size;
 u32 num_bits=32,num_samples=1,pitch=1;
 AmdGpu::TileMode tile_mode=AmdGpu::TileMode::DisplayLinearAligned;
 AmdGpu::ArrayMode array_mode=AmdGpu::ArrayMode::ArrayLinearAligned;
 struct MipInfo {u32 size,pitch,height,offset;};
 std::array<MipInfo,16> mips_layout{};u32 micro_tiled_mips{};
 u64 guest_address=0;u32 guest_size=0;bool alt_tile=false;
 void UpdateSize();
};
using namespace VideoCore;
'''
    implementation = (SOURCE / "texture_cache/image_info.cpp").read_text()
    text += implementation[implementation.index("void ImageInfo::UpdateSize() {"):
                           implementation.index("\ns32 ImageInfo::MipOf(")]
    shader = (SOURCE / "host_shaders/tiling.comp").read_text()
    prefix = shader[shader.index("#define BYTES_PER_PIXEL"):shader.index("struct MipInfo {")]
    body = shader[shader.index("uint32_t ComputePixelIndexWithinMicroTile"):
                  shader.index("\nvoid main() {")]
    body = body.replace("inout uint texel", "uint& texel").replace("out uint tiled_index", "uint& tiled_index")
    macros = set(re.findall(r"^#define\s+(\w+)", prefix + body, re.M))
    macros |= set().union(*(set(c) - {"tile"} for c in data["configs"]))
    macros.add("HAS_MICRO_TILED_MIPS")
    text += r'''
static uint bitfieldExtract(uint v,uint b,uint n){return(v>>b)&((1u<<n)-1);}
template<class A,class B>static auto max(A a,B b){using C=std::common_type_t<A,B>;return std::max(C(a),C(b));}
struct ShaderMip{uint size,pitch,height,offset;};
struct ShaderCase{unsigned tile,bpp;uint(*address)(const ImageInfo&,uint);};
'''
    rows = []
    for config in data["configs"]:
        name = f'tile_{config["tile"]}_bpp_{config["BITS_PER_PIXEL"]}'
        text += "".join("#undef " + m + "\n" for m in sorted(macros))
        text += "".join(f"#define {k} {v}\n" for k, v in config.items() if k != "tile")
        text += "#define HAS_MICRO_TILED_MIPS 1\nnamespace " + name + " {\n" + prefix
        text += r'''
struct {uint bank_swizzle,num_slices,num_mips;ShaderMip mips[16];uint micro_tiled_mips;} info;
'''+body+r'''
uint address(const ImageInfo& image,uint index){
 info={};info.num_slices=image.size.depth;info.num_mips=image.resources.levels;
 info.micro_tiled_mips=image.micro_tiled_mips;
 for(uint m=0;m<info.num_mips;m++){
  const auto& src=image.mips_layout[m];info.mips[m]={src.size,src.pitch,src.height,src.offset};
 }
 uint result=0;assert(GetTiledIndex(index,result));return result*BYTES_PER_PIXEL;
}
}
'''
        rows.append("{" + f'{config["tile"]},{config["BITS_PER_PIXEL"]},&{name}::address' + "}")
    text += "".join("#undef " + m + "\n" for m in sorted(macros))
    text += "static const ShaderCase shaders[]={" + ",".join(rows) + "};\n"
    text += r'''
struct MipFixture{u32 pitch,height,depth,size,micro,checked;u64 hash;};
struct Fixture{u32 tile,bpp,pow2,width,height,depth,pitch,levels;std::array<MipFixture,7> mips;};
static const Fixture fixtures[]={
'''
    for fixture in data["fixtures"]:
        values = [fixture["tile"], fixture["bpp"], fixture["pow2"], *fixture["size"],
                  fixture["pitch"], len(fixture["levels"])]
        mips = []
        for mip in fixture["levels"]:
            values_mip = [*mip["extent"], mip["size"], int(mip["micro"]), mip["checked"]]
            mips.append("{" + ",".join(map(str, values_mip)) + "," + mip["hash"] + "ULL}")
        text += "{" + ",".join(map(str, values)) + ",{{" + ",".join(mips) + "}}},\n"
    text += r'''
};
int main(){u64 addresses=0;
 for(const auto& f:fixtures){
  ImageInfo image;image.tile_mode=AmdGpu::TileMode(f.tile);image.array_mode=AmdGpu::GetArrayMode(image.tile_mode);
  image.num_bits=f.bpp;image.size={f.width,f.height,f.depth};image.pitch=f.pitch;
  image.resources.levels=f.levels;image.props.is_volume=1;image.props.is_pow2=f.pow2;
  image.micro_tiled_mips=~0u;image.UpdateSize();
  u32 expectedOffset=0,expectedMask=0;
  const auto fn=std::find_if(std::begin(shaders),std::end(shaders),[&](auto s){return s.tile==f.tile&&s.bpp==f.bpp;});
  assert(fn!=std::end(shaders));
  for(u32 mip=0;mip<f.levels;mip++){
   const auto& ref=f.mips[mip];const auto& actual=image.mips_layout[mip];
   assert(actual.pitch==ref.pitch&&actual.height==ref.height&&actual.size==ref.size&&actual.offset==expectedOffset);
   if(ref.micro)expectedMask|=1u<<mip;
   u64 count=u64(ref.pitch)*ref.height*ref.depth;assert(count*f.bpp/8==ref.size);
   u64 hash=14695981039346656037ULL;std::vector<bool> seen(ref.checked==count?size_t(count):0);
   for(u64 n=0;n<ref.checked;n++){
    u64 index=ref.checked==count?n:n*(count-1)/(ref.checked-1);
    const auto offset=fn->address(image,u32(actual.offset/(f.bpp/8)+index));
    assert(offset>=actual.offset && u64(offset)+f.bpp/8<=u64(actual.offset)+actual.size);
    u64 relative=offset-actual.offset;assert(relative%(f.bpp/8)==0);
    if(!seen.empty()){assert(!seen[relative/(f.bpp/8)]);seen[relative/(f.bpp/8)]=true;}
    for(u32 byte=0;byte<8;byte++){hash^=(relative>>(8*byte))&255;hash*=1099511628211ULL;}
   }
   assert(hash==ref.hash);addresses+=ref.checked;expectedOffset+=ref.size;
  }
  assert(image.guest_size==expectedOffset && image.micro_tiled_mips==expectedMask);
  assert(image.size.width==f.width && image.size.height==f.height && image.size.depth==f.depth);
 }
 // Compressed base1D footprints and native1080 base dimensions remain unchanged.
 for(u32 bits:{64u,128u}){
  ImageInfo bc;bc.tile_mode=AmdGpu::TileMode::Thin1DThin;bc.array_mode=AmdGpu::ArrayMode::Array1DTiledThin1;
  bc.size={32,16,1};bc.pitch=32;bc.num_bits=bits;bc.resources.levels=3;bc.props.is_block=1;
  bc.micro_tiled_mips=~0u;bc.UpdateSize();assert(bc.micro_tiled_mips==0&&bc.guest_size==3*8*8*(bits/8));
  for(u32 m=0;m<3;m++)assert(bc.mips_layout[m].pitch==32&&bc.mips_layout[m].height==32);
 }
 ImageInfo hd;hd.tile_mode=AmdGpu::TileMode::Thin2DThin;hd.array_mode=AmdGpu::ArrayMode::Array2DTiledThin1;
 hd.size={1920,1080,1};hd.pitch=1920;hd.UpdateSize();
 assert(hd.micro_tiled_mips==0&&hd.size.width==1920&&hd.size.height==1080&&hd.guest_size==8355840);
 ImageInfo unknown;unknown.tile_mode=AmdGpu::TileMode::Thick3DThick;unknown.array_mode=AmdGpu::ArrayMode::Array3DTiledThick;
 bool rejected=false;try{unknown.UpdateSize();}catch(const std::runtime_error&){rejected=true;}assert(rejected);
 printf("PASS: six AMD-reference chains/36 mips, %llu offsets, full live Thin3D; BC/native1080 preserved; unknown mode rejected\n",addresses);
}
'''
    return text


class TextureMipLayoutExecution(unittest.TestCase):
    def test_cpu_sizes_and_shader_addresses_match_reference(self):
        spec = importlib.util.spec_from_file_location("host_compiler", ROOT / "tests/test_ps4_shader_mbcnt_execution.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        command, environment, msvc = module.compiler_command()
        with tempfile.TemporaryDirectory(prefix="lsx4-mip-layout-") as directory:
            source = pathlib.Path(directory) / "mip_layout.cpp"
            executable = pathlib.Path(directory) / ("mip_layout.exe" if msvc else "mip_layout")
            source.write_text(execution_source())
            args = command + [str(source)]
            args += [f"/Fe:{executable}", f"/Fo:{executable.with_suffix('.obj')}"] if msvc else ["-o", str(executable)]
            build = subprocess.run(args, cwd=directory, env=environment, capture_output=True, text=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(executable)], cwd=directory, capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("PASS:", run.stdout)


if __name__ == "__main__":
    unittest.main()
