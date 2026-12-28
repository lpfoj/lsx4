"""Execute direct-GPU zero-source admission and original mixed staging repack."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_immutable_zero_upload_execution as zero

ROOT = Path(__file__).resolve().parents[1]


class GpuInputZeroSource(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def source(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        admission = support.block(text, '    if (prepare_linear_uploads && presenter.gpu_input_zero_source &&')
        pack = support.block(text, '    if (prepare_linear_uploads || omit_adopted_color_staging || compare_color_source)')
        upload = support.block(text, '            if (native.upload_prepared)')
        return zero.PREAMBLE + r'''
#include <vector>
#include <array>
#include <cstring>
constexpr unsigned VK_IMAGE_ASPECT_COLOR_BIT=1,ANDROID_LOG_INFO=4;
template<class... T>void __android_log_print(T...){}
struct Native {
 bool direct_color_binding=true,queued_pin=true,retained_hit=true,retained_sampled=true,
 upload_prepared=true,image=true,memory=true,view=true;
 bool color_input_copy{},direct_depth_binding{},mutable_depth_feedback{},depth_sample_pin{},
 buffer_input_pin{},linear_upload_pin{},fresh_cpu_upload{};
 struct{bool buffer{};}linear_upload_buffer;
 unsigned aspect_mask=1;size_t linear_size=4096,staging_offset{};
 Gen5ImmutableZeroUpload::Pin zero_upload_pin;
};
struct Guest{bool read=true,written{},atomic{};};
struct Fixture {
 struct{bool gpu_input_zero_source=true,graphics_zero_upload_source_diagnostic=true;
 std::unique_ptr<Gen5ImmutableZeroUpload>graphics_zero_upload_source;
 uint64_t graphics_zero_upload_source_hits{},graphics_zero_upload_source_bytes{};}presenter;
 bool prepare_linear_uploads=true,omit_adopted_color_staging=false,compare_color_source=false;
 struct{std::vector<Guest>images=std::vector<Guest>(2);}pixel_program;
 std::vector<Native>images=std::vector<Native>(2);
 std::array<Native,8>color_images{};Native&target=color_images[0];
 unsigned primary_slot=0,color_count=2,color_mask=3;
 std::array<bool,2>depth_clear_planes{true,true};
 std::array<std::vector<uint8_t>,2>depth_guest_snapshots;
 std::array<size_t,2>depth_linear_sizes{512,128},depth_offsets{};
 size_t staging_size{};
 struct{void*map{};}staging;
 bool has_color_copy_source(unsigned)const{return false;}
 void Prepare(){
''' + admission + pack + r'''
 }
 bool Upload(Native&native){
''' + upload + r'''
 return false;}
};
'''

    def test_actual_direct_binding_omits_only_unused_slice_and_keeps_defined_observer(self):
        self.execute(self.source()+r'''
int main(){Fixture f;f.images[1].direct_color_binding=false;f.images[1].linear_size=33;
 f.color_images[0].linear_size=256;f.color_images[1].linear_size=257;f.Prepare();
 auto&n=f.images[0];assert(n.zero_upload_pin&&n.staging_offset==SIZE_MAX);
 assert(n.queued_pin&&n.retained_hit&&n.retained_sampled&&n.image&&n.memory&&n.view);
 assert(!f.images[1].zero_upload_pin&&f.images[1].staging_offset==0);
 assert(f.target.staging_offset==256&&f.color_images[1].staging_offset==512);
 assert(f.depth_offsets[0]==1024&&f.depth_offsets[1]==1536&&f.staging_size==1664);
 std::vector<uint8_t>bytes(f.staging_size+32,0xA7);f.staging.map=bytes.data();
 assert(f.Upload(n)&&std::all_of(bytes.begin(),bytes.end(),[](auto b){return b==0xA7;}));
 const auto pin=n.zero_upload_pin;assert(pin->Bytes()[0]==0&&pin->Bytes()[4095]==0);
 const auto before=allocations;fail_new=true;no_alloc=true;
 for(unsigned i=0;i<32;++i){n.zero_upload_pin.reset();f.Prepare();
  assert(n.zero_upload_pin.get()==pin.get()&&f.Upload(n));}
 assert(allocations==before&&fail_new);no_alloc=false;fail_new=false;
 assert(f.presenter.graphics_zero_upload_source_hits==33);
}
''')

    def test_refusals_keep_original_staging_and_full_zero_initialization(self):
        self.execute(self.source()+r'''
int main(){for(unsigned cause=0;cause<22;++cause){Fixture f;f.images.resize(1);
 auto&n=f.images[0];auto&g=f.pixel_program.images[0];
 switch(cause){case 0:f.presenter.gpu_input_zero_source=false;break;
 case 1:f.presenter.graphics_zero_upload_source_diagnostic=false;break;
 case 2:n.direct_color_binding=false;break;case 3:n.queued_pin=false;break;
 case 4:n.retained_hit=false;break;case 5:n.retained_sampled=false;break;
 case 6:n.upload_prepared=false;break;case 7:n.image=false;break;
 case 8:n.memory=false;break;case 9:n.view=false;break;case 10:g.read=false;break;
 case 11:g.written=true;break;case 12:g.atomic=true;break;case 13:n.aspect_mask=2;break;
 case 14:n.color_input_copy=true;break;case 15:n.direct_depth_binding=true;break;
 case 16:n.mutable_depth_feedback=true;break;case 17:n.depth_sample_pin=true;break;
 case 18:n.buffer_input_pin=true;break;case 19:n.fresh_cpu_upload=true;break;
 case 20:fail_new=true;break;case 21:n.linear_size=Gen5ImmutableZeroUpload::MaxBytes+1;break;}
 f.Prepare();assert(!n.zero_upload_pin&&n.staging_offset==0&&!fail_new);
 std::vector<uint8_t>bytes(f.staging_size,0xA7);f.staging.map=bytes.data();
 if(n.upload_prepared){assert(f.Upload(n));
 assert(std::all_of(bytes.begin(),bytes.begin()+n.linear_size,[](auto b){return b==0;}));}
 assert(!f.presenter.graphics_zero_upload_source_hits);
}
}
''')

    def test_production_scope_and_gpu_dependency_unchanged(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('presenter.gpu_input_zero_source = presenter.reference_combat_flow &&\n'
                      '            Ps5TitleScopedDiagnosticEnabled("diag-ps5-gpu-input-zero-source-scoped");', text)
        self.assertIn('g_pipeline_cache_title == "PPSA28997"', text)
        self.assertIn('if (native.queued_pin && !RecordGen5QueuedSampledDependency(', text)
        self.assertIn('if(native.retained_sampled && native.retained_hit)continue;', text)
        admission = text.index('    if (prepare_linear_uploads && presenter.gpu_input_zero_source &&')
        pack = text.index('    if (prepare_linear_uploads || omit_adopted_color_staging || compare_color_source)')
        self.assertLess(admission, pack)
        self.assertIn('!presenter.render_capture && !presenter.gpu_validation_scope.Selects(', text)


if __name__ == '__main__':
    unittest.main()
