"""Run actual ASR wrappers against real Vulkan-Hpp with selected loader callbacks."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class ArmAsrDispatchExecution(unittest.TestCase):
    def test_physical_queries_never_escape_the_selected_loader(self):
        source = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/host_passes/arm_asr_pass.cpp').read_text()
        begin = source.index('#ifdef __ANDROID__')
        wrappers = source[begin:source.index('#endif', begin)]
        wrappers = wrappers.replace('#ifdef __ANDROID__', '')
        self.assertNotIn('dlsym', wrappers)
        self.assertNotIn('dlopen', wrappers)
        cmake = (ROOT/'CMakeLists.txt').read_text()
        for name in ('EnumerateDeviceExtensionProperties', 'GetPhysicalDeviceMemoryProperties',
                     'GetPhysicalDeviceProperties2', 'GetPhysicalDeviceFeatures2'):
            self.assertIn('vk'+name+'=lsx4ArmAsr'+name, cmake)
        code = r'''
#include <cassert>
#define VULKAN_HPP_DISPATCH_LOADER_DYNAMIC 1
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.hpp>
VULKAN_HPP_DEFAULT_DISPATCH_LOADER_DYNAMIC_STORAGE
''' + wrappers + r'''
VkPhysicalDevice expected;
int enumerations{}, memory{}, properties{}, features{};
VKAPI_ATTR VkResult VKAPI_CALL Enumerate(VkPhysicalDevice p,const char* layer,
    uint32_t* count,VkExtensionProperties* out){
 assert(p==expected);assert(!layer);++enumerations;
 if(out) out[0].specVersion=37;*count=1;return VK_SUCCESS;
}
VKAPI_ATTR void VKAPI_CALL Memory(VkPhysicalDevice p,VkPhysicalDeviceMemoryProperties* out){
 assert(p==expected);++memory;out->memoryTypeCount=7;
}
VKAPI_ATTR void VKAPI_CALL Properties(VkPhysicalDevice p,VkPhysicalDeviceProperties2* out){
 assert(p==expected);++properties;out->properties.vendorID=17;
}
VKAPI_ATTR void VKAPI_CALL Features(VkPhysicalDevice p,VkPhysicalDeviceFeatures2* out){
 assert(p==expected);++features;out->features.shaderInt16=VK_TRUE;
}
void Exercise(){
 assert(ArmAsrPhysicalDispatchAvailable());
 uint32_t count=0;VkExtensionProperties ext{};
 assert(lsx4ArmAsrEnumerateDeviceExtensionProperties(expected,nullptr,&count,nullptr)==VK_SUCCESS);
 assert(count==1);
 assert(lsx4ArmAsrEnumerateDeviceExtensionProperties(expected,nullptr,&count,&ext)==VK_SUCCESS);
 assert(ext.specVersion==37);
 VkPhysicalDeviceMemoryProperties m{};lsx4ArmAsrGetPhysicalDeviceMemoryProperties(expected,&m);
 assert(m.memoryTypeCount==7);
 VkPhysicalDeviceProperties2 p{};p.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2;
 lsx4ArmAsrGetPhysicalDeviceProperties2(expected,&p);assert(p.properties.vendorID==17);
 VkPhysicalDeviceFeatures2 f{};f.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2;
 lsx4ArmAsrGetPhysicalDeviceFeatures2(expected,&f);assert(f.features.shaderInt16);
}
int main(){
 auto& d=VULKAN_HPP_DEFAULT_DISPATCHER;
 assert(!ArmAsrPhysicalDispatchAvailable());
 uint32_t n=0;
 assert(lsx4ArmAsrEnumerateDeviceExtensionProperties(nullptr,nullptr,&n,nullptr)==VK_ERROR_INITIALIZATION_FAILED);
 d.vkEnumerateDeviceExtensionProperties=&Enumerate;
 d.vkGetPhysicalDeviceMemoryProperties=&Memory;
 d.vkGetPhysicalDeviceProperties2=&Properties;
 d.vkGetPhysicalDeviceFeatures2=&Features;
 expected=reinterpret_cast<VkPhysicalDevice>(17);Exercise();
 d.vkGetPhysicalDeviceProperties2=nullptr;d.vkGetPhysicalDeviceFeatures2=nullptr;
 d.vkGetPhysicalDeviceProperties2KHR=&Properties;
 d.vkGetPhysicalDeviceFeatures2KHR=&Features;
 expected=reinterpret_cast<VkPhysicalDevice>(71);Exercise();
 d.vkGetPhysicalDeviceMemoryProperties=nullptr;assert(!ArmAsrPhysicalDispatchAvailable());
 d.vkGetPhysicalDeviceMemoryProperties=&Memory;
 d.vkGetPhysicalDeviceProperties2KHR=nullptr;assert(!ArmAsrPhysicalDispatchAvailable());
 d.vkGetPhysicalDeviceProperties2KHR=&Properties;
 d.vkGetPhysicalDeviceFeatures2KHR=nullptr;assert(!ArmAsrPhysicalDispatchAvailable());
 d.vkGetPhysicalDeviceFeatures2KHR=&Features;
 d.vkEnumerateDeviceExtensionProperties=nullptr;assert(!ArmAsrPhysicalDispatchAvailable());
 assert(enumerations==4&&memory==2&&properties==2&&features==2);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-asr-dispatch-') as temp:
            folder=Path(temp); cpp=folder/'test.cpp';exe=folder/'test.exe'
            cpp.write_text(code)
            include=str(ROOT/'externals/vulkan-headers/include')
            args=[f'/I{include}',str(cpp),f'/Fe:{exe}'] if msvc else ['-I',include,str(cpp),'-o',str(exe)]
            result=subprocess.run(compiler+args,cwd=folder,env=env,capture_output=True,text=True)
            self.assertEqual(0,result.returncode,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True)
            self.assertEqual(0,result.returncode,result.stdout+result.stderr)


if __name__=='__main__':unittest.main()
