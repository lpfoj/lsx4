
#include <vulkan/vulkan.h>
#include <cstdio>
#include <cstring>
#include <vector>

static void Probe(unsigned api) {
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName="LSX4 diagnostic capability query";
    app.apiVersion=api;
    VkInstanceCreateInfo create{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    create.pApplicationInfo=&app;
    VkInstance instance{};
    auto result=vkCreateInstance(&create,nullptr,&instance);
    std::printf("instance requested=%u.%u result=%d\n",VK_API_VERSION_MAJOR(api),VK_API_VERSION_MINOR(api),int(result));
    if(result!=VK_SUCCESS)return;
    unsigned count{};
    result=vkEnumeratePhysicalDevices(instance,&count,nullptr);
    if(result!=VK_SUCCESS||!count){std::printf("devices result=%d count=%u\n",int(result),count);vkDestroyInstance(instance,nullptr);return;}
    std::vector<VkPhysicalDevice> devices(count);
    if(vkEnumeratePhysicalDevices(instance,&count,devices.data())!=VK_SUCCESS){vkDestroyInstance(instance,nullptr);return;}
    auto get2=reinterpret_cast<PFN_vkGetPhysicalDeviceFeatures2>(vkGetInstanceProcAddr(instance,"vkGetPhysicalDeviceFeatures2"));
    for(auto device:devices){
        VkPhysicalDeviceProperties properties{};vkGetPhysicalDeviceProperties(device,&properties);
        unsigned n{};result=vkEnumerateDeviceExtensionProperties(device,nullptr,&n,nullptr);
        std::vector<VkExtensionProperties> extensions(n);
        if(result==VK_SUCCESS)result=vkEnumerateDeviceExtensionProperties(device,nullptr,&n,extensions.data());
        if(result!=VK_SUCCESS){std::printf("extensions result=%d\n",int(result));continue;}
        auto has=[&](const char* name){for(const auto& e:extensions)if(!std::strcmp(e.extensionName,name))return true;return false;};
        const bool feedback=has(VK_EXT_ATTACHMENT_FEEDBACK_LOOP_LAYOUT_EXTENSION_NAME);
        VkPhysicalDeviceAttachmentFeedbackLoopLayoutFeaturesEXT layout{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ATTACHMENT_FEEDBACK_LOOP_LAYOUT_FEATURES_EXT};
        VkPhysicalDeviceFeatures2 features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2};
        if(feedback)features.pNext=&layout;
        if(get2)get2(device,&features);
        std::printf("device=%s api=%u.%u driver=%u features2=%u feedback_extension=%u feedback_feature=%u image_format_list=%u feedback_dynamic=%u\n",
            properties.deviceName,VK_API_VERSION_MAJOR(properties.apiVersion),VK_API_VERSION_MINOR(properties.apiVersion),
            properties.driverVersion,unsigned(get2!=nullptr),unsigned(feedback),unsigned(layout.attachmentFeedbackLoopLayout),
            unsigned(has(VK_KHR_IMAGE_FORMAT_LIST_EXTENSION_NAME)),unsigned(has("VK_EXT_attachment_feedback_loop_dynamic_state")));
    }
    vkDestroyInstance(instance,nullptr);
}
int main(){Probe(VK_API_VERSION_1_1);Probe(VK_API_VERSION_1_3);}
