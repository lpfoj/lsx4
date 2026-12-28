"""Validate actual buffer-bounds SPIR-V, not a hand-written replacement shader."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command
from tests.test_android_ps5_terminal_exit_execution import method

ROOT = Path(__file__).resolve().parents[1]
BOUNDS = ROOT / 'funnel-arm/src/shader_recompiler/backend/spirv/emit_spirv_bounds.h'
SHADER_TOOLS = Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/shader-tools/windows-x86_64')

PREAMBLE = r'''
#include <array>
#include <cstdint>
#include <fstream>
#include <string>
#include <tuple>
#include <sirit/sirit.h>
using u32=std::uint32_t;
namespace Shader::Backend::SPIRV{
using Id=Sirit::Id;
struct EmitContext: Sirit::Module {
 struct Profile{u32 supported_spirv;}profile;
 std::array<Id,5>U1{},U32{},F32{};Id U64,U16,U8,u64_zero_value,u16_zero_value,u8_zero_value,u32_zero_value,f32_zero_value,last_label;
 EmitContext(u32 version):Sirit::Module(version),profile{version}{
  AddCapability(spv::Capability::Shader);SetMemoryModel(spv::AddressingModel::Logical,spv::MemoryModel::GLSL450);
  U1[1]=TypeBool();U32[1]=TypeInt(32,false);F32[1]=TypeFloat(32);
  for(u32 n=2;n<=4;++n){U1[n]=TypeVector(U1[1],n);U32[n]=TypeVector(U32[1],n);F32[n]=TypeVector(F32[1],n);}
  u32_zero_value=Constant(U32[1],0u);f32_zero_value=Constant(F32[1],0.0f);
 }
 Id ConstU32(u32 n){return Constant(U32[1],n);}
 Id AddLabel(Id id){last_label=id;return Sirit::Module::AddLabel(id);}
};}
'''

MAIN = r'''
using namespace Shader::Backend::SPIRV;
template<unsigned N,bool Floating>void generate(const std::string&dir,u32 version){
 EmitContext ctx(version);auto main=ctx.OpFunction(ctx.TypeVoid(),spv::FunctionControlMask::MaskNone,ctx.TypeFunction(ctx.TypeVoid()));
 ctx.AddEntryPoint(spv::ExecutionModel::GLCompute,main,"main");ctx.AddExecutionMode(main,spv::ExecutionMode::LocalSize,1u,1u,1u);
 ctx.AddLabel(ctx.OpLabel());
 auto [type,zero]=ResolveTypeAndZero<32,N,Floating>(ctx);
 (void)LoadAccessBoundsCheck<32,N,Floating>(ctx,ctx.ConstU32(7),ctx.ConstU32(8),zero);
 (void)AccessBoundsCheck<32,N,Floating>(ctx,ctx.ConstU32(7),ctx.ConstU32(8),[&]{return zero;});
 ctx.OpReturn();ctx.OpFunctionEnd();auto words=ctx.Assemble();
 std::string name=dir+"/"+std::to_string(version)+"-"+std::to_string(N)+"-"+std::to_string(Floating)+".spv";
 std::ofstream out(name,std::ios::binary);out.write(reinterpret_cast<const char*>(words.data()),words.size()*4);
}
int main(int argc,char**argv){if(argc!=2)return 2;for(u32 version:{0x10300u,0x10500u}){
 generate<1,false>(argv[1],version);generate<2,false>(argv[1],version);generate<3,false>(argv[1],version);generate<4,false>(argv[1],version);
 generate<1,true>(argv[1],version);generate<2,true>(argv[1],version);generate<3,true>(argv[1],version);generate<4,true>(argv[1],version);
}return 0;}
'''


class BufferBoundsSpirv(unittest.TestCase):
    def test_actual_span_check_matches_wide_arithmetic_without_wrap(self):
        source = BOUNDS.read_text(encoding='utf-8')
        span = 'template <u32 num_components>\n' + method(source, 'static Id BufferSpanInBounds(')
        code = r'''
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>
using u32=std::uint32_t;using Id=std::uint64_t;
struct EmitContext{
 std::array<Id,2>U1{0,1},U32{0,2};unsigned adds=0,compares=0,ands=0;
 Id ConstU32(u32 n){return Id(n)+1;}
 Id OpIAdd(Id,Id a,Id b){++adds;return ConstU32(u32(a-1)+u32(b-1));}
 Id OpUGreaterThanEqual(Id,Id a,Id b){++compares;return ConstU32(a>=b);}
 Id OpULessThan(Id,Id a,Id b){++compares;return ConstU32(a<b);}
 Id OpLogicalAnd(Id,Id a,Id b){++ands;return ConstU32((a-1)&&(b-1));}
};
SPAN
void require(bool b){if(!b)throw std::runtime_error("range oracle mismatch");}
template<unsigned N>void check(u32 i,u32 size){EmitContext ctx;
 bool result=BufferSpanInBounds<N>(ctx,ctx.ConstU32(i),ctx.ConstU32(size))==2;
 require(result==(std::uint64_t(i)+N<=size));
 if constexpr(N==1)require(ctx.adds==0&&ctx.ands==0&&ctx.compares==1);
}
int main(){try{
 std::array<u32,13>edge{0,1,2,3,4,7,8,0x7ffffffeu,0x7fffffffu,0xfffffffcu,0xfffffffdu,0xfffffffeu,0xffffffffu};
 for(u32 i:edge)for(u32 s:edge){check<1>(i,s);check<2>(i,s);check<3>(i,s);check<4>(i,s);}
 u32 r=0x195ea49u;for(unsigned n=0;n<100000;++n){r=r*1664525u+1013904223u;u32 i=r;r=r*1664525u+1013904223u;
  check<1>(i,r);check<2>(i,r);check<3>(i,r);check<4>(i,r);
 }
 // Exact old vector check incorrectly admitted this wrapped four-word span.
 require(u32(0xffffffffu+3u)<8u);check<4>(0xffffffffu,8u);
 std::cout<<"PASS400676 vector/scalar range cases; scalar path unchanged; wrap negative control\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what();return 1;}}
'''.replace('SPAN', span)
        with tempfile.TemporaryDirectory(prefix='lsx4-buffer-span-') as raw:
            work = Path(raw)
            cpp, exe = work / 'test.cpp', work / ('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(code, encoding='utf-8')
            compiler, env, msvc = compiler_command()
            args = compiler + [str(cpp)]
            args += ['/Fe:' + str(exe), '/Fo:' + str(work / 'test.obj')] if msvc else ['-o', str(exe)]
            result = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_real_scalar_and_vector_modules_validate_on_legacy_and_modern(self):
        source = BOUNDS.read_text(encoding='utf-8')
        namespace = source[source.index('namespace Shader::Backend::SPIRV {'):]
        code = PREAMBLE + namespace + MAIN
        with tempfile.TemporaryDirectory(prefix='lsx4-buffer-bounds-') as raw:
            work = Path(raw)
            cpp, exe = work / 'test.cpp', work / ('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(code, encoding='utf-8')
            compiler, env, msvc = compiler_command()
            if msvc:
                compiler = [part.replace('/std:c++20', '/std:c++latest') for part in compiler]
            sirit = ROOT / 'externals/sirit'
            includes = [sirit / 'include', sirit / 'src', sirit / 'externals/SPIRV-Headers/include']
            sources = list((sirit / 'src').glob('*.cpp')) + list((sirit / 'src/instructions').glob('*.cpp'))
            args = compiler + [('/I' if msvc else '-I') + str(path) for path in includes]
            args += [str(cpp), *map(str, sources)]
            args += ['/Fe:' + str(exe)] if msvc else ['-o', str(exe)]
            result = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([str(exe), str(work)], check=True, timeout=20)
            modules = sorted(work.glob('*.spv'))
            self.assertEqual(len(modules), 16)
            for module in modules:
                target = 'vulkan1.1' if int(module.stem.split('-')[0]) == 0x10300 else 'vulkan1.2'
                result = subprocess.run([str(SHADER_TOOLS / 'spirv-val.exe'), '--target-env', target,
                                         str(module)], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, module.name + ': ' + result.stdout + result.stderr)
            print('PASS actual bounds lowering: 16 integer/float scalar/vector modules, Vulkan1.1/1.2')


if __name__ == '__main__':
    unittest.main()
