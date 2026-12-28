"""Run actual association/sizing bodies with registry fixtures, not a GPU oracle."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
VIDEO = ROOT / 'funnel-arm/src/video_core'


def function(text, signature):
    start = text.index(signature)
    opening = text.index('{', start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def execute(program):
    compiler, env, msvc = compiler_command()
    with tempfile.TemporaryDirectory(prefix='lsx4-stencil-link-') as temp:
        temp = Path(temp)
        src, exe = temp / 'test.cpp', temp / 'test.exe'
        src.write_text(program, encoding='utf-8')
        flags = [str(src), '/Fe:' + str(exe)] if msvc else [str(src), '-o', str(exe)]
        build = subprocess.run(compiler + flags, env=env, cwd=temp,
                               capture_output=True, timeout=60)
        if build.returncode:
            raise AssertionError((build.stdout + build.stderr).decode(errors='replace'))
        subprocess.run([str(exe)], check=True, timeout=10)


class StencilAssociationExecution(unittest.TestCase):
    def test_real_registry_bodies(self):
        source = (VIDEO / 'texture_cache/texture_cache.cpp').read_text(encoding='utf-8')
        bodies = '\n'.join(function(source, signature) for signature in (
            'bool TextureCache::AssociateStencil(',
            'void TextureCache::AssociateStencilLocked('))
        execute(r'''
#include <cstdint>
#include <map>
#include <mutex>
#include <stdexcept>
using u64 = std::uint64_t; using ImageId = int;
namespace vk { enum class Format { eUndefined, eS8Uint, eR8Uint, eR8Unorm, eRGBA8, eD32 }; }
namespace Vulkan::LiverpoolToVK { bool IsFormatStencilCompatible(vk::Format f) {
    return f==vk::Format::eS8Uint || f==vk::Format::eR8Uint || f==vk::Format::eR8Unorm;
} }
namespace Libraries::GnmDriver { bool replay=false; bool ExecutorReplayActive() { return replay; } }
namespace ImageFlagBits { constexpr int Registered=1; }
bool False(int f) { return f==0; }
enum class ImageBackingRole { DepthTarget };
struct ImageInfo {
    u64 guest_address=0, guest_size=0, stencil_addr=0, stencil_size=0;
    int size=0; vk::Format pixel_format=vk::Format::eUndefined;
};
struct Image {
    ImageInfo info; u64 image_uid=0, linked_uid=0; ImageId linked=0;
    int flags=1, touches=0;
    void AssociateDepth(ImageId id, u64 uid) { linked=id; linked_uid=uid; }
};
struct Slots {
    std::map<int,Image> data; int next=100, inserts=0;
    bool is_allocated(int i) const { return data.count(i); }
    Image& operator[](int i) { return data.at(i); }
    int insert(int,int,int,int,ImageInfo info,ImageBackingRole) {
        ++inserts; int id=next++; data.emplace(id,Image{info,999}); return id;
    }
};
struct TextureCache {
    std::mutex mutex; Slots slot_images;
    int instance=0,scheduler=0,blit_helper=0,slot_image_views=0, registrations=0;
    template<class F> void ForEachImageInRegion(u64 addr,u64 bytes,F fn) {
        for(auto& [id,img]:slot_images.data)
            if(img.info.guest_address < addr+bytes && img.info.guest_address+img.info.guest_size > addr)
                fn(id,img);
    }
    void RegisterImage(int id) { slot_images[id].flags=1; ++registrations; }
    void TouchImage(Image& image) { ++image.touches; }
    bool AssociateStencil(ImageId,const ImageInfo&);
    void AssociateStencilLocked(ImageId,const ImageInfo&);
};
void check(bool c) { if(!c) throw std::runtime_error("stencil association"); }
''' + bodies + r'''
int main() {
    for(auto format : {vk::Format::eUndefined,vk::Format::eS8Uint,vk::Format::eR8Uint,
                       vk::Format::eR8Unorm,vk::Format::eRGBA8,vk::Format::eD32}) {
        TextureCache c;
        c.slot_images.data.emplace(1,Image{{0x1000,0x100},42});
        c.slot_images.data.emplace(2,Image{{0x4000,0x80,0,0,0,format},43});
        // A compatible image at a merely overlapping, nonidentical base is not selected.
        c.slot_images.data.emplace(3,Image{{0x3ff0,0x90},44});
        ImageInfo info;info.stencil_addr=0x4000;info.stencil_size=0x80;info.size=64;
        check(c.AssociateStencil(1,info));
        bool compatible = format==vk::Format::eUndefined || Vulkan::LiverpoolToVK::IsFormatStencilCompatible(format);
        int id=compatible?2:100;
        check(c.slot_images[id].linked==1 && c.slot_images[id].linked_uid==42);
        check(c.slot_images[id].touches==1);
        check(c.slot_images.inserts==!compatible && c.registrations==!compatible);
        check(c.slot_images[3].linked==0);
        if(!compatible) check(c.slot_images[2].linked==0);
        check(c.AssociateStencil(1,info));
        check(c.slot_images.inserts==!compatible && c.slot_images[id].touches==2);
        // Reused depth IDs must publish the new UID, not the old association generation.
        c.slot_images[1].image_uid=900;
        check(c.AssociateStencil(1,info));check(c.slot_images[id].linked_uid==900);
    }
    TextureCache c; ImageInfo info;info.stencil_addr=0x4000;info.stencil_size=128;
    check(!c.AssociateStencil(1,info));
    c.slot_images.data.emplace(1,Image{{0x1000,128},77});
    c.slot_images[1].flags=0;check(!c.AssociateStencil(1,info));
    c.slot_images[1].flags=1;
    Libraries::GnmDriver::replay=true;check(c.AssociateStencil(1,info));
    check(c.slot_images.inserts==0);Libraries::GnmDriver::replay=false;
    info.stencil_addr=0;check(c.AssociateStencil(1,info));check(c.slot_images.inserts==0);
    info.stencil_addr=0x4000;info.stencil_size=0;
    check(c.AssociateStencil(1,info));check(c.slot_images.inserts==0);
}
''')

    def test_actual_size_tail_and_copy_wiring(self):
        source = (VIDEO / 'texture_cache/image_info.cpp').read_text(encoding='utf-8')
        start = source.index('    stencil_addr = write_buffer ?')
        tail = source[start:source.index('\n}', start)]
        execute(r'''
#include <cstdint>
#include <tuple>
#include <stdexcept>
using u64=std::uint64_t;
struct MipInfo { MipInfo()=default; MipInfo(u64,u64,u64,u64) {} };
struct Buffer {
    u64 bytes=0;
    u64 StencilWriteAddress()const{return 0x4000;} u64 StencilAddress()const{return 0x3000;}
    u64 DepthWriteAddress()const{return 0x2000;} u64 DepthAddress()const{return 0x1000;}
    u64 GetDepthSliceSize()const{return bytes;} u64 Height()const{return 256;}
};
auto ImageSizeLinearAligned(u64 p,u64 h,u64 b,u64 samples) {
    return std::make_tuple(p,h,p*h*(b/8)*samples);
}
struct Fixture {
    struct { bool is_tiled=false; } props;
    struct { u64 height=256; } size;
    struct { u64 layers=1; } resources;
    u64 pitch=128,num_bits=32,num_samples=1,stencil_addr=0,stencil_size=0,guest_address=0,guest_size=0;
    MipInfo mips_layout[1];
    void size_plane(const Buffer& buffer,bool write_buffer) {
''' + tail + r'''
    }
};
int main() {
    for(bool tiled:{false,true}) for(bool write:{false,true}) for(u64 bits:{16,32})
    for(u64 layers:{1,2,6}) for(u64 samples:{1,2,4,8}) {
        Fixture f; f.props.is_tiled=tiled;f.num_bits=bits;f.num_samples=samples;f.resources.layers=layers;
        // Padded tiled surfaces deliberately differ from pitch*height.
        Buffer b; b.bytes=40000*(bits/8)*samples; f.size_plane(b,write);
        u64 expected=(tiled?40000:128*256)*layers*samples;
        if(f.stencil_size!=expected || f.stencil_addr!=(write?0x4000:0x3000))
            throw std::runtime_error("stencil footprint");
    }
}
''')
        source = (VIDEO / 'renderer_vulkan/vk_rasterizer.cpp').read_text(encoding='utf-8')
        copy = function(source, 'void Rasterizer::DepthStencilCopy(')
        self.assertLess(copy.index('AssociateStencil(write_id, write_desc.info)'), copy.index('read_image.Transit'))
        source = (VIDEO / 'texture_cache/texture_cache.cpp').read_text(encoding='utf-8')
        depth = function(source, 'ImageView* TextureCache::FindDepthTarget(')
        self.assertIn('AssociateStencilLocked(image_id, desc.info);', depth)
        self.assertNotIn('texture_cache.AssociateStencil(', depth)


if __name__ == '__main__':
    unittest.main()
