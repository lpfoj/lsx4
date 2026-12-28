"""Execute real mip sizing and copy-plan construction against Vulkan byte spans."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_texture_mip_layout_execution import execution_source
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class LinearBcUpload(unittest.TestCase):
    def test_actual_linear_bc_array_and_volume_copies_stay_inside_each_mip(self):
        existing = execution_source()
        prefix = existing.replace('int main(){u64 addresses=0;', 'void validateFrozenMips(){u64 addresses=0;', 1)
        cache = (ROOT / 'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text(encoding='utf-8')
        start = cache.index('    const u32 num_layers = image.info.resources.layers;', cache.index('bool TextureCache::RefreshImage('))
        end = cache.index('    if (image_copies.empty())', start)
        plan = cache[start:end]
        code = prefix + r'''
#include <vulkan/vulkan_core.h>
#include <iostream>
using u8=std::uint8_t;
namespace vk {using BufferImageCopy=VkBufferImageCopy;namespace ImageAspectFlagBits{constexpr unsigned eStencil=VK_IMAGE_ASPECT_STENCIL_BIT;}}
namespace boost::container{template<class T,unsigned N>using small_vector=std::vector<T>;}
u64 XXH3_64bits(const void*,size_t){return 0;}
std::vector<vk::BufferImageCopy>copies(ImageInfo&info){
 struct Image{ImageInfo&info;unsigned aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT;std::array<u64,16>mip_hashes{};}image{info};
 struct{bool mip_hash=false;}hash_plan;
 PLAN
 return image_copies;
}
void require(bool b,const char*m){if(!b)throw std::runtime_error(m);}
int main(){try{unsigned checked=0;validateFrozenMips();
 for(u32 bits:{64u,128u})for(u32 width:{1u,7u,32u,64u})for(u32 height:{1u,3u,4u,7u,16u,32u,64u})
 for(u32 slices:{2u,1u,6u})for(bool volume:{false,true})for(u32 levels=1;levels<=std::min<u32>(4u,std::bit_width(std::max({width,height,volume?slices:1u})));++levels){
  ImageInfo info;info.size={width,height,volume?slices:1u};info.pitch=width;info.resources.layers=volume?1u:slices;
  info.resources.levels=levels;info.props.is_block=true;info.props.is_volume=volume;info.num_bits=bits;
  info.tile_mode=AmdGpu::TileMode::DisplayLinearAligned;info.array_mode=AmdGpu::ArrayMode::ArrayLinearAligned;info.UpdateSize();
  auto regions=copies(info);require(regions.size()==levels,"copy plan changed");u64 expected_size=0;
  for(u32 m=0;m<levels;++m){auto c=regions[m];
  u64 row_blocks=c.bufferRowLength/4,image_block_rows=c.bufferImageHeight/4;
  u64 copied_x=(c.imageExtent.width+3)/4,copied_y=(c.imageExtent.height+3)/4;
  u64 actual_slices=u64(c.imageSubresource.layerCount)*c.imageExtent.depth;
  u64 read_end=c.bufferOffset+((actual_slices-1)*row_blocks*image_block_rows+(copied_y-1)*row_blocks+copied_x)*(bits/8);
  require(read_end<=u64(info.mips_layout[m].offset)+info.mips_layout[m].size,"linear BC copy reads beyond its allocated mip");
  u32 mw=std::max(width>>m,1u),mh=std::max(height>>m,1u);
  require(c.imageExtent.width==mw&&c.imageExtent.height==mh,"logical image dimensions changed");
  auto [blocks_w,blocks_h,bytes]=VideoCore::ImageSizeLinearAligned((mw+3)/4,(mh+3)/4,bits,1);
  expected_size+=bytes*(volume?std::max(slices>>m,1u):slices);
  require(c.bufferRowLength==blocks_w*4&&c.bufferImageHeight==blocks_h*4,"copy stride differs from actual guest memory");
  ++checked;}
  require(info.guest_size==expected_size,"guest allocation size changed");
 }
 std::cout<<"PASS"<<checked<<" real linear BC array/volume footprints and source sizes\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what();return 1;}}
'''.replace('PLAN', plan)
        with tempfile.TemporaryDirectory(prefix='lsx4-linear-bc-') as raw:
            work = Path(raw)
            cpp, exe = work / 'test.cpp', work / ('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(code, encoding='utf-8')
            compiler, env, msvc = compiler_command()
            includes = [ROOT / 'externals/vulkan-headers/include']
            args = compiler + [('/I' if msvc else '-I') + str(path) for path in includes] + [str(cpp)]
            args += ['/Fe:' + str(exe), '/Fo:' + str(work / 'test.obj')] if msvc else ['-o', str(exe)]
            result = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()
