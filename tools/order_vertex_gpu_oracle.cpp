

#include <vulkan/vulkan.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <unistd.h>
#include <vector>

static void check(VkResult value, const char* name) {
    if (value != VK_SUCCESS) { std::fprintf(stderr, "%s: %d\n", name, value); std::exit(2); }
}
#define CHECK(x) check((x), #x)
static std::vector<uint8_t> load(const char* path) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    auto size = file.tellg();
    if (size <= 0 || size > 4*1024*1024) std::exit(3);
    std::vector<uint8_t> data(static_cast<size_t>(size));
    file.seekg(0); file.read(reinterpret_cast<char*>(data.data()), size);
    if (!file) std::exit(3);
    return data;
}
int main(int argc, char** argv) {
    std::string process_stat;
    std::getline(std::ifstream("/proc/self/stat"), process_stat);
    std::printf("oraclePid=%d stat=%s\n", int(getpid()), process_stat.c_str());
    if (argc < 3 || argc > 5) return 3;
    const bool geometry_mode = argc >= 4;
    const bool indexed_mode = argc == 5;
#ifdef ORDER_CA23_ORACLE

#ifdef ORDER_CHARACTER_CAPTURE_ORACLE
    constexpr unsigned expected_vertices=1077, expected_inputs=9, binding_base=20, output_slot=9;
#else
    constexpr unsigned expected_vertices=9213, expected_inputs=9, binding_base=20, output_slot=9;
#endif
    constexpr unsigned attributes=3;
#else
    if (indexed_mode) return 3;
    constexpr unsigned expected_vertices=1875, expected_inputs=13, binding_base=21, output_slot=13;
    constexpr unsigned attributes=4;
#endif
    const unsigned geometry_slot=output_slot+1;
    const unsigned buffer_count = output_slot + 1 + unsigned(geometry_mode);
    const auto geometry_shader = geometry_mode ? load(argv[3]) : std::vector<uint8_t>{};
    auto shader = load(argv[1]), fixture = load(argv[2]);
    if (shader.size()%4 || shader.size()<20 || fixture.size()<144 ||
        std::memcmp(fixture.data(), "ORDERVS1", 8)) return 3;
    size_t at = 8;
    auto word = [&]() {
        if (at + 4 > fixture.size()) std::exit(3);
        uint32_t value; std::memcpy(&value, fixture.data()+at, 4); at += 4; return value;
    };
    const auto vertices = word(), input_count = word();
    if (vertices != expected_vertices || input_count != expected_inputs) return 3;
    const auto index_data=indexed_mode?load(argv[4]):std::vector<uint8_t>{};
#ifdef ORDER_CHARACTER_CAPTURE_ORACLE
    if(indexed_mode && index_data.size()!=6510) return 3;
#else
    if(indexed_mode && index_data.size()!=7440) return 3;
#endif
    const unsigned draw_vertices=indexed_mode?unsigned(index_data.size()/2):vertices;
    std::vector<unsigned> indices(draw_vertices);
    std::vector<bool> visited(vertices,false);
    for(unsigned i=0;i<draw_vertices;++i){
        uint16_t index{};
        if(indexed_mode)std::memcpy(&index,index_data.data()+i*2,2);
        indices[i]=indexed_mode?index:i;
        if(indices[i]>=vertices)return 3;
        visited[indices[i]]=true;
    }
    std::array<uint8_t, 128> push{};
    std::memcpy(push.data(), fixture.data()+at, push.size()); at += push.size();
    std::array<std::vector<uint8_t>, 15> inputs;
    for (unsigned i=0; i<input_count; ++i) {
        const auto size = word();
        if (!size || size>1024*1024 || at+size>fixture.size()) return 3;
        inputs[i].assign(fixture.begin()+at, fixture.begin()+at+size); at += size;
    }
    if (at + vertices*4*sizeof(float) != fixture.size()) return 3;
    std::vector<float> expected(vertices*4);
    std::memcpy(expected.data(), fixture.data()+at, expected.size()*sizeof(float));
    inputs[output_slot].assign(vertices*32*4, 0xa5);
#ifdef ORDER_CHARACTER_OPERAND_ORACLE
    if (geometry_mode) return 3;
    inputs[output_slot].assign((65536+1077*128)*4, 0xa5);
#endif
    if (geometry_mode) inputs[geometry_slot].assign(draw_vertices*64*4, 0xa5);
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName="Saved VS numerical oracle"; app.apiVersion=VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO}; ici.pApplicationInfo=&app;
    VkInstance instance{}; CHECK(vkCreateInstance(&ici,nullptr,&instance));
    uint32_t count{}; CHECK(vkEnumeratePhysicalDevices(instance,&count,nullptr));
    if (count!=1) return 4;
    VkPhysicalDevice physical{}; CHECK(vkEnumeratePhysicalDevices(instance,&count,&physical));
    VkPhysicalDeviceProperties properties{}; vkGetPhysicalDeviceProperties(physical,&properties);
    if (properties.apiVersion<VK_API_VERSION_1_3) return 4;
    auto get_features = reinterpret_cast<PFN_vkGetPhysicalDeviceFeatures2>(vkGetInstanceProcAddr(instance,"vkGetPhysicalDeviceFeatures2"));
    if (!get_features) return 4;
    VkPhysicalDeviceVulkan12Features f12{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES};
    VkPhysicalDeviceVulkan11Features f11{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES}; f11.pNext=&f12;
    VkPhysicalDeviceFeatures2 features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2}; features.pNext=&f11;
    get_features(physical,&features);
    if (!features.features.vertexPipelineStoresAndAtomics || !features.features.shaderInt64 ||
        !features.features.shaderInt16 || !f11.storageBuffer16BitAccess || !f11.shaderDrawParameters ||
        !f12.shaderInt8 || !f12.storageBuffer8BitAccess || properties.limits.maxPerStageDescriptorStorageBuffers<14 ||
        properties.limits.maxPushConstantsSize<128) return 4;
    if (geometry_mode && (!features.features.geometryShader ||
        properties.limits.maxGeometryInputComponents<20 ||
        properties.limits.maxGeometryOutputComponents<56 ||
        properties.limits.maxGeometryTotalOutputComponents<168 ||
        properties.limits.maxGeometryOutputVertices<3 ||
        geometry_shader.size()<20 || geometry_shader.size()%4)) return 4;
    std::printf("device=%s api=%u driver=%u vertices=%u\n",properties.deviceName,properties.apiVersion,properties.driverVersion,vertices);
    vkGetPhysicalDeviceQueueFamilyProperties(physical,&count,nullptr);
    std::vector<VkQueueFamilyProperties> queues(count); vkGetPhysicalDeviceQueueFamilyProperties(physical,&count,queues.data());
    uint32_t family=0; while(family<count && !(queues[family].queueFlags&VK_QUEUE_GRAPHICS_BIT)) ++family;
    if(family==count) return 4;
    float priority=.1f;
    VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex=family; qci.queueCount=1; qci.pQueuePriorities=&priority;
    VkPhysicalDeviceFeatures enabled{};
    enabled.vertexPipelineStoresAndAtomics=enabled.shaderInt64=enabled.shaderInt16=VK_TRUE;
    enabled.geometryShader=geometry_mode;
    f11={VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES};
    f12={VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES};
    f11.pNext=&f12; f11.storageBuffer16BitAccess=f11.shaderDrawParameters=VK_TRUE;
    f12.shaderInt8=f12.storageBuffer8BitAccess=VK_TRUE;
    VkDeviceCreateInfo dci{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO}; dci.pNext=&f11;
    dci.queueCreateInfoCount=1; dci.pQueueCreateInfos=&qci; dci.pEnabledFeatures=&enabled;
#ifdef ORDER_PUSH_DESCRIPTOR_ORACLE
    CHECK(vkEnumerateDeviceExtensionProperties(physical,nullptr,&count,nullptr));
    std::vector<VkExtensionProperties> extensions(count);
    CHECK(vkEnumerateDeviceExtensionProperties(physical,nullptr,&count,extensions.data()));
    if(std::none_of(extensions.begin(),extensions.end(),[](const auto& x){
        return std::strcmp(x.extensionName,VK_KHR_PUSH_DESCRIPTOR_EXTENSION_NAME)==0;
    })) return 4;
    const char* push_extension=VK_KHR_PUSH_DESCRIPTOR_EXTENSION_NAME;
    dci.enabledExtensionCount=1;dci.ppEnabledExtensionNames=&push_extension;
#endif
    VkDevice device{}; CHECK(vkCreateDevice(physical,&dci,nullptr,&device));
#ifdef ORDER_PUSH_DESCRIPTOR_ORACLE
    const auto push_descriptors=reinterpret_cast<PFN_vkCmdPushDescriptorSetKHR>(
        vkGetDeviceProcAddr(device,"vkCmdPushDescriptorSetKHR"));
    if(!push_descriptors)return 4;
    VkPhysicalDevicePushDescriptorPropertiesKHR push_properties{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PUSH_DESCRIPTOR_PROPERTIES_KHR};
    VkPhysicalDeviceProperties2 properties2{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2};properties2.pNext=&push_properties;
    vkGetPhysicalDeviceProperties2(physical,&properties2);
    if(buffer_count>push_properties.maxPushDescriptors)return 4;
#endif
    VkQueue queue{}; vkGetDeviceQueue(device,family,0,&queue);
    VkPhysicalDeviceMemoryProperties memory{}; vkGetPhysicalDeviceMemoryProperties(physical,&memory);
    std::array<VkBuffer,15> buffers{};
    std::array<VkDeviceMemory,15> allocations{};
    std::array<void*,15> mapped{};
    std::array<VkDescriptorSetLayoutBinding,15> bindings{};
    std::array<VkDescriptorBufferInfo,15> infos{};
    for(unsigned i=0;i<buffer_count;++i) {
        VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO}; bci.size=inputs[i].size(); bci.usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
#ifdef ORDER_PUSH_TRANSITION_ORACLE
        if(i==1)bci.size+=256;
#endif
        CHECK(vkCreateBuffer(device,&bci,nullptr,&buffers[i]));
        VkMemoryRequirements req{}; vkGetBufferMemoryRequirements(device,buffers[i],&req);
        uint32_t type=0; const auto flags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        while(type<memory.memoryTypeCount && (!(req.memoryTypeBits&(1u<<type)) || (memory.memoryTypes[type].propertyFlags&flags)!=flags)) ++type;
        if(type==memory.memoryTypeCount) return 4;
        VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO}; mai.allocationSize=req.size; mai.memoryTypeIndex=type;
        CHECK(vkAllocateMemory(device,&mai,nullptr,&allocations[i])); CHECK(vkBindBufferMemory(device,buffers[i],allocations[i],0));
        CHECK(vkMapMemory(device,allocations[i],0,VK_WHOLE_SIZE,0,&mapped[i])); std::memcpy(mapped[i],inputs[i].data(),inputs[i].size());
        bindings[i]={binding_base+i,VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,1,
            i==geometry_slot?VK_SHADER_STAGE_GEOMETRY_BIT:VK_SHADER_STAGE_VERTEX_BIT,nullptr};
        infos[i]={buffers[i],0,inputs[i].size()};
    }
#ifdef ORDER_PUSH_TRANSITION_ORACLE
    std::memcpy(static_cast<uint8_t*>(mapped[1])+256,inputs[1].data(),inputs[1].size());
    infos[1].offset=256;
#endif
#ifdef ORDER_CHARACTER_ALIAS_ORACLE



    if (geometry_mode || indexed_mode) return 3;
    constexpr std::array<unsigned,6> alias_slots{0,1,2,3,4,7};
    constexpr std::array<VkDeviceSize,6> alias_offsets{
        84473528,84473476,84473520,84473500,84473512,84473492};
    const VkDeviceSize alias_size=84473528+inputs[0].size();
    VkBuffer alias_buffer{}; VkDeviceMemory alias_memory{}; void* alias_map{};
    VkBufferCreateInfo alias_bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    alias_bci.size=alias_size; alias_bci.usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
    CHECK(vkCreateBuffer(device,&alias_bci,nullptr,&alias_buffer));
    VkMemoryRequirements alias_req{};vkGetBufferMemoryRequirements(device,alias_buffer,&alias_req);
    uint32_t alias_type=0;
    constexpr auto alias_flags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    while(alias_type<memory.memoryTypeCount && (!(alias_req.memoryTypeBits&(1u<<alias_type)) ||
          (memory.memoryTypes[alias_type].propertyFlags&alias_flags)!=alias_flags))++alias_type;
    if(alias_type==memory.memoryTypeCount)return 4;
    VkMemoryAllocateInfo alias_mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
    alias_mai.allocationSize=alias_req.size;alias_mai.memoryTypeIndex=alias_type;
    CHECK(vkAllocateMemory(device,&alias_mai,nullptr,&alias_memory));
    CHECK(vkBindBufferMemory(device,alias_buffer,alias_memory,0));
    CHECK(vkMapMemory(device,alias_memory,0,VK_WHOLE_SIZE,0,&alias_map));
    for(unsigned k=0;k<alias_slots.size();++k){
        const unsigned slot=alias_slots[k];
        for(unsigned j=0;j<k;++j){
            const auto begin=std::max(alias_offsets[k],alias_offsets[j]);
            const auto end=std::min(alias_offsets[k]+inputs[slot].size(),
                                   alias_offsets[j]+inputs[alias_slots[j]].size());
            if(begin<end && std::memcmp(inputs[slot].data()+begin-alias_offsets[k],
                inputs[alias_slots[j]].data()+begin-alias_offsets[j],end-begin)) return 3;
        }
        std::memcpy(static_cast<uint8_t*>(alias_map)+alias_offsets[k],inputs[slot].data(),inputs[slot].size());
        const auto aligned=alias_offsets[k]&~VkDeviceSize(63);
        const auto compensation=alias_offsets[k]-aligned;
        push[84+slot]=uint8_t(compensation);
        infos[slot]={alias_buffer,aligned,inputs[slot].size()+compensation};
    }
    std::printf("sharedMeshViews=6 exactRetainedOffsets=1 allocationBytes=%llu\n",
                static_cast<unsigned long long>(alias_size));
#endif

    if(indexed_mode){
        VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        bci.size=index_data.size();bci.usage=VK_BUFFER_USAGE_INDEX_BUFFER_BIT;
        CHECK(vkCreateBuffer(device,&bci,nullptr,&buffers[14]));
        VkMemoryRequirements req{};vkGetBufferMemoryRequirements(device,buffers[14],&req);
        uint32_t type=0;const auto flags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        while(type<memory.memoryTypeCount && (!(req.memoryTypeBits&(1u<<type)) || (memory.memoryTypes[type].propertyFlags&flags)!=flags))++type;
        if(type==memory.memoryTypeCount)return 4;
        VkMemoryAllocateInfo mai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};mai.allocationSize=req.size;mai.memoryTypeIndex=type;
        CHECK(vkAllocateMemory(device,&mai,nullptr,&allocations[14]));CHECK(vkBindBufferMemory(device,buffers[14],allocations[14],0));
        CHECK(vkMapMemory(device,allocations[14],0,VK_WHOLE_SIZE,0,&mapped[14]));
        std::memcpy(mapped[14],index_data.data(),index_data.size());
    }
    VkDescriptorSetLayoutCreateInfo slci{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO}; slci.bindingCount=buffer_count; slci.pBindings=bindings.data();
#ifdef ORDER_PUSH_DESCRIPTOR_ORACLE
    slci.flags=VK_DESCRIPTOR_SET_LAYOUT_CREATE_PUSH_DESCRIPTOR_BIT_KHR;
#endif
    VkDescriptorSetLayout set_layout{}; CHECK(vkCreateDescriptorSetLayout(device,&slci,nullptr,&set_layout));
    VkDescriptorPoolSize pool_size{VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,buffer_count};
    VkDescriptorPoolCreateInfo dpci{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO}; dpci.maxSets=1; dpci.poolSizeCount=1; dpci.pPoolSizes=&pool_size;
#ifdef ORDER_CHARACTER_OPERAND_ORACLE
    ++pool_size.descriptorCount; ++dpci.maxSets;
#endif
    VkDescriptorPool descriptor_pool{}; CHECK(vkCreateDescriptorPool(device,&dpci,nullptr,&descriptor_pool));
    VkDescriptorSetAllocateInfo dsai{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO}; dsai.descriptorPool=descriptor_pool; dsai.descriptorSetCount=1; dsai.pSetLayouts=&set_layout;
    VkDescriptorSet set{};
#ifndef ORDER_PUSH_DESCRIPTOR_ORACLE
    CHECK(vkAllocateDescriptorSets(device,&dsai,&set));
#endif
    std::array<VkWriteDescriptorSet,15> writes{};
    for(unsigned i=0;i<buffer_count;++i){writes[i]={VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET}; writes[i].dstSet=set; writes[i].dstBinding=binding_base+i; writes[i].descriptorCount=1; writes[i].descriptorType=VK_DESCRIPTOR_TYPE_STORAGE_BUFFER; writes[i].pBufferInfo=&infos[i];}
#ifndef ORDER_PUSH_DESCRIPTOR_ORACLE
    vkUpdateDescriptorSets(device,buffer_count,writes.data(),0,nullptr);
#endif
    VkPushConstantRange push_range{VK_SHADER_STAGE_VERTEX_BIT,0,128};
    VkPipelineLayoutCreateInfo plci{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO}; plci.setLayoutCount=1; plci.pSetLayouts=&set_layout; plci.pushConstantRangeCount=1; plci.pPushConstantRanges=&push_range;
#ifdef ORDER_CHARACTER_OPERAND_ORACLE
    const VkDescriptorSetLayoutBinding operand_binding{0,VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,1,VK_SHADER_STAGE_VERTEX_BIT,nullptr};
    slci.flags=0;slci.bindingCount=1;slci.pBindings=&operand_binding;
    VkDescriptorSetLayout operand_layout{};CHECK(vkCreateDescriptorSetLayout(device,&slci,nullptr,&operand_layout));
    dsai.pSetLayouts=&operand_layout;
    VkDescriptorSet operand_set{};CHECK(vkAllocateDescriptorSets(device,&dsai,&operand_set));
    VkWriteDescriptorSet operand_write{VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
    operand_write.dstSet=operand_set;operand_write.dstBinding=0;operand_write.descriptorCount=1;
    operand_write.descriptorType=VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;operand_write.pBufferInfo=&infos[output_slot];
    vkUpdateDescriptorSets(device,1,&operand_write,0,nullptr);
    const std::array operand_layouts{set_layout,operand_layout};
    plci.setLayoutCount=2;plci.pSetLayouts=operand_layouts.data();
#endif
    VkPipelineLayout layout{}; CHECK(vkCreatePipelineLayout(device,&plci,nullptr,&layout));
    VkSubpassDescription subpass{}; subpass.pipelineBindPoint=VK_PIPELINE_BIND_POINT_GRAPHICS;
    VkRenderPassCreateInfo rpci{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO}; rpci.subpassCount=1; rpci.pSubpasses=&subpass;
    VkRenderPass pass{}; CHECK(vkCreateRenderPass(device,&rpci,nullptr,&pass));
    VkFramebufferCreateInfo fbci{VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO}; fbci.renderPass=pass; fbci.width=fbci.height=fbci.layers=1;
    VkFramebuffer framebuffer{}; CHECK(vkCreateFramebuffer(device,&fbci,nullptr,&framebuffer));
    VkShaderModuleCreateInfo smci{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO}; smci.codeSize=shader.size(); smci.pCode=reinterpret_cast<const uint32_t*>(shader.data());
    VkShaderModule module{}; CHECK(vkCreateShaderModule(device,&smci,nullptr,&module));
    VkPipelineShaderStageCreateInfo stage{VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO}; stage.stage=VK_SHADER_STAGE_VERTEX_BIT; stage.module=module; stage.pName="main";
    VkShaderModule geometry_module{};
    std::array<VkPipelineShaderStageCreateInfo,2> stages{stage,stage};
    if (geometry_mode) {
        smci.codeSize=geometry_shader.size(); smci.pCode=reinterpret_cast<const uint32_t*>(geometry_shader.data());
        CHECK(vkCreateShaderModule(device,&smci,nullptr,&geometry_module));
        stages[1].stage=VK_SHADER_STAGE_GEOMETRY_BIT; stages[1].module=geometry_module;
    }
    VkPipelineVertexInputStateCreateInfo vi{VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo ia{VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO}; ia.topology=VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
    VkPipelineRasterizationStateCreateInfo raster{VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO}; raster.rasterizerDiscardEnable=VK_TRUE; raster.lineWidth=1;
    VkGraphicsPipelineCreateInfo gpci{VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO}; gpci.stageCount=geometry_mode?2:1; gpci.pStages=stages.data(); gpci.pVertexInputState=&vi; gpci.pInputAssemblyState=&ia; gpci.pRasterizationState=&raster; gpci.layout=layout; gpci.renderPass=pass;
    VkPipeline pipeline{}; CHECK(vkCreateGraphicsPipelines(device,VK_NULL_HANDLE,1,&gpci,nullptr,&pipeline));
    VkCommandPoolCreateInfo cpci{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO}; cpci.queueFamilyIndex=family;
    VkCommandPool pool{}; CHECK(vkCreateCommandPool(device,&cpci,nullptr,&pool));
    VkCommandBufferAllocateInfo cbai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO}; cbai.commandPool=pool; cbai.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY; cbai.commandBufferCount=1;
    VkCommandBuffer command{}; CHECK(vkAllocateCommandBuffers(device,&cbai,&command));
    VkCommandBufferBeginInfo cbbi{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO}; CHECK(vkBeginCommandBuffer(command,&cbbi));
    VkRenderPassBeginInfo rpbi{VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO}; rpbi.renderPass=pass; rpbi.framebuffer=framebuffer; rpbi.renderArea.extent={1,1};
#ifdef ORDER_PUSH_DESCRIPTOR_ORACLE


#ifdef ORDER_PUSH_TRANSITION_ORACLE
    infos[1].offset=0;
#endif
    push_descriptors(command,VK_PIPELINE_BIND_POINT_GRAPHICS,layout,0,buffer_count,writes.data());
#endif
    vkCmdBeginRenderPass(command,&rpbi,VK_SUBPASS_CONTENTS_INLINE);
    vkCmdBindPipeline(command,VK_PIPELINE_BIND_POINT_GRAPHICS,pipeline);
#ifndef ORDER_PUSH_DESCRIPTOR_ORACLE
    vkCmdBindDescriptorSets(command,VK_PIPELINE_BIND_POINT_GRAPHICS,layout,0,1,&set,0,nullptr);
#endif
#ifdef ORDER_CHARACTER_OPERAND_ORACLE
    vkCmdBindDescriptorSets(command,VK_PIPELINE_BIND_POINT_GRAPHICS,layout,1,1,&operand_set,0,nullptr);
#endif
    vkCmdPushConstants(command,layout,VK_SHADER_STAGE_VERTEX_BIT,0,128,push.data());
    if(indexed_mode){
        vkCmdBindIndexBuffer(command,buffers[14],0,VK_INDEX_TYPE_UINT16);
        vkCmdDrawIndexed(command,draw_vertices,1,0,0,0);
    }else vkCmdDraw(command,vertices,1,0,0);
    vkCmdEndRenderPass(command);
#ifdef ORDER_PUSH_TRANSITION_ORACLE


    VkMemoryBarrier transition{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
    transition.srcAccessMask=transition.dstAccessMask=VK_ACCESS_SHADER_WRITE_BIT;
    vkCmdPipelineBarrier(command,VK_PIPELINE_STAGE_VERTEX_SHADER_BIT,
        VK_PIPELINE_STAGE_VERTEX_SHADER_BIT,0,1,&transition,0,nullptr,0,nullptr);
    infos[1].offset=256;
    push_descriptors(command,VK_PIPELINE_BIND_POINT_GRAPHICS,layout,0,buffer_count,writes.data());
    vkCmdBeginRenderPass(command,&rpbi,VK_SUBPASS_CONTENTS_INLINE);
    vkCmdDraw(command,vertices,1,0,0);
    vkCmdEndRenderPass(command);
    std::puts("pushTransition=offset0-to256 samePipelineNoRebind=1");
#endif
    VkBufferMemoryBarrier barrier{VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER}; barrier.srcAccessMask=VK_ACCESS_SHADER_WRITE_BIT; barrier.dstAccessMask=VK_ACCESS_HOST_READ_BIT; barrier.srcQueueFamilyIndex=barrier.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED; barrier.buffer=buffers[output_slot]; barrier.size=VK_WHOLE_SIZE;
    vkCmdPipelineBarrier(command,VK_PIPELINE_STAGE_VERTEX_SHADER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,0,nullptr,1,&barrier,0,nullptr);
    if (geometry_mode) {
        barrier.buffer=buffers[geometry_slot];
        vkCmdPipelineBarrier(command,VK_PIPELINE_STAGE_GEOMETRY_SHADER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,0,nullptr,1,&barrier,0,nullptr);
    }
    CHECK(vkEndCommandBuffer(command));
    VkFenceCreateInfo fci{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO}; VkFence fence{}; CHECK(vkCreateFence(device,&fci,nullptr,&fence));
    VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO}; submit.commandBufferCount=1; submit.pCommandBuffers=&command;
    CHECK(vkQueueSubmit(queue,1,&submit,fence)); CHECK(vkWaitForFences(device,1,&fence,VK_TRUE,5000000000ULL));
    const auto* got=static_cast<const float*>(mapped[output_slot]);
    unsigned mismatches=0, checked=0; float worst=0;
#ifndef ORDER_CHARACTER_PURE_VS_ORACLE
    for(unsigned i=0;i<vertices;++i) if(visited[i]) for(unsigned c=0;c<4;++c) {
        ++checked;
#ifdef ORDER_CHARACTER_OPERAND_ORACLE
        float actual=got[65536+i*128+10+c];
#else
        float actual=got[i*32+c];
#endif
        float reference=expected[i*4+c], error=std::abs(actual-reference);
        worst=std::max(worst,error);
        if(!std::isfinite(actual) || error>2e-5f) {
            if(mismatches++<12) std::printf("mismatch vertex=%u component=%u expected=%.9g actual=%.9g\n",i,c,reference,actual);
        }
    }
    std::printf("components=%u mismatches=%u maxAbsError=%.9g savedVS=%s\n",checked,mismatches,worst,mismatches?"FAIL":"PASS");

#ifdef ORDER_CHARACTER_OPERAND_ORACLE
    const bool negative_control=std::abs(got[65536+10]-(expected[0]+1.0f))>2e-5f;
#else
    const bool negative_control=std::abs(got[0]-(expected[0]+1.0f))>2e-5f;
#endif
    std::printf("negativeControl=%s exactSceneProof=0\n",negative_control?"DETECTED":"MISSED");
#ifdef ORDER_CHARACTER_OPERAND_ORACLE
    const auto* bits=static_cast<const uint32_t*>(mapped[output_slot]);
    unsigned ids=0, guard_mismatch=0;
    for(unsigned i=0;i<65536;++i)guard_mismatch+=bits[i]!=0xa5a5a5a5u;
    for(unsigned i=0;i<vertices;++i){
        ids+=bits[65536+i*128]==i;
        for(unsigned slot=106;slot<128;++slot)guard_mismatch+=bits[65536+i*128+slot]!=0xa5a5a5a5u;
    }
    mismatches += guard_mismatch + (ids!=vertices);
    unsigned operand_mismatches=0, operand_checked=0;
    for(unsigned v=0;v<vertices;++v){
        const auto* row=bits+65536+v*128;
        const auto check_word=[&](unsigned slot,unsigned input,unsigned offset){
            uint32_t wanted{};if(offset+4>inputs[input].size())std::exit(3);
            std::memcpy(&wanted,inputs[input].data()+offset,4);
            ++operand_checked;operand_mismatches+=row[slot]!=wanted;
        };
        check_word(1,0,push[84]+v*56);
        for(unsigned c=0;c<3;++c)check_word(2+c,1,push[85]+v*56+c*4);
        for(unsigned c=0;c<2;++c)check_word(5+c,2,push[86]+v*56+c*4);
        for(unsigned c=0;c<8;++c){++operand_checked;operand_mismatches+=row[14+c]!=push[84+c];}
        for(unsigned c=0;c<4;++c){
            uint32_t wanted{};std::memcpy(&wanted,push.data()+32+c*4,4);
            ++operand_checked;operand_mismatches+=row[22+c]!=wanted;
        }
        for(unsigned b=0;b<4;++b){
            if(!inputs[0][push[84]+v*56+b])continue;
            uint16_t bone{};std::memcpy(&bone,inputs[2].data()+push[86]+v*56+b*2,2);
            for(unsigned c=0;c<12;++c)check_word(26+b*12+c,5,push[89]+bone*48+c*4);
        }
        constexpr std::array<unsigned,32> flat_indices{42,43,68,69,52,53,54,56,57,58,60,61,62,64,65,66,70,71,72,73,74,75,76,77,78,79,80,81,82,83,84,85};
        for(unsigned c=0;c<32;++c)check_word(74+c,8,push[92]+flat_indices[c]*4);
    }
    mismatches+=operand_mismatches;
    std::printf("operandVertexIds=%u guardMismatches=%u operandWords=%u operandMismatches=%u\n",
                ids,guard_mismatch,operand_checked,operand_mismatches);
#endif
#else
    if (!geometry_mode) return 3;
    const auto* raw_positions=static_cast<const float*>(mapped[geometry_slot]);
    const bool negative_control=std::abs(raw_positions[0]-(expected[indices[0]*4]+1.f))>2e-5f;
    std::printf("unmodifiedVS=1 VSoutputObserver=0 negativeControl=%s\n",negative_control?"DETECTED":"MISSED");
#endif
    unsigned geometry_mismatches=0, geometry_checked=0;
    if (geometry_mode) {
        const auto* gs=static_cast<const uint32_t*>(mapped[geometry_slot]);
        const auto* vs=static_cast<const uint32_t*>(mapped[output_slot]);
        const auto close=[&](uint32_t a,uint32_t b) {
            float x,y; std::memcpy(&x,&a,4);std::memcpy(&y,&b,4);
            return std::isfinite(x) && std::isfinite(y) && std::abs(x-y)<=2e-5f;
        };
        for(unsigned primitive=0;primitive<draw_vertices/3;++primitive) {


            unsigned rotation=3;
            for(unsigned trial=0;trial<3;++trial) {
                bool equal=true;
                for(unsigned v=0;v<3;++v)for(unsigned c=0;c<4;++c)
                    {
#ifdef ORDER_CHARACTER_PURE_VS_ORACLE
                        uint32_t expected_bits{};
                        std::memcpy(&expected_bits,&expected[indices[primitive*3+(v+trial)%3]*4+c],4);
                        equal &= close(gs[(primitive*3+v)*64+c],expected_bits);
#else
                        equal &= close(gs[(primitive*3+v)*64+c],vs[indices[primitive*3+(v+trial)%3]*32+c]);
#endif
                    }
                if(equal){rotation=trial;break;}
            }
            if(rotation==3){
                if(geometry_mismatches<8){
                    float actual[4];std::memcpy(actual,gs+primitive*3*64,16);
                    const auto* want=expected.data()+indices[primitive*3]*4;
                    std::printf("badPrimitive=%u vertex=%u actual=%g,%g,%g,%g expected=%g,%g,%g,%g\n",
                        primitive,indices[primitive*3],actual[0],actual[1],actual[2],actual[3],want[0],want[1],want[2],want[3]);
                }
                ++geometry_mismatches;continue;
            }
            for(unsigned v=0;v<3;++v) {
                const auto* record=gs+(primitive*3+v)*64;
#ifndef ORDER_CHARACTER_PURE_VS_ORACLE
                for(unsigned attribute=0;attribute<attributes;++attribute)
                    for(unsigned source=0;source<3;++source)for(unsigned c=0;c<4;++c) {
                        const auto expected_bits=vs[indices[primitive*3+(source+rotation)%3]*32+4+attribute*4+c];
                        ++geometry_checked;
                        geometry_mismatches += record[4+attribute*12+source*4+c]!=expected_bits;
                    }
#endif
                for(unsigned c=0;c<3;++c){++geometry_checked; geometry_mismatches+=record[4+attributes*12+c]!=(v==c?0x3f800000u:0u);}
            }
        }
        std::printf("geometryTriangles=%u clipComponents=%u rawAndBaryWords=%u mismatches=%u retainedGS=%s exactLiveDraw=0\n",
            draw_vertices/3,draw_vertices*4,geometry_checked,geometry_mismatches,geometry_mismatches?"FAIL":"PASS");
        std::printf("indexed=%u attributes=%u rasterization=discard\n",indexed_mode,attributes);
    }
    vkDestroyFence(device,fence,nullptr); vkDestroyCommandPool(device,pool,nullptr);
    vkDestroyPipeline(device,pipeline,nullptr); vkDestroyShaderModule(device,module,nullptr);
    if (geometry_module) vkDestroyShaderModule(device,geometry_module,nullptr);
    vkDestroyFramebuffer(device,framebuffer,nullptr); vkDestroyRenderPass(device,pass,nullptr);
    vkDestroyPipelineLayout(device,layout,nullptr); vkDestroyDescriptorPool(device,descriptor_pool,nullptr); vkDestroyDescriptorSetLayout(device,set_layout,nullptr);
#ifdef ORDER_CHARACTER_OPERAND_ORACLE
    vkDestroyDescriptorSetLayout(device,operand_layout,nullptr);
#endif
    for(unsigned i=0;i<buffer_count;++i){vkUnmapMemory(device,allocations[i]); vkDestroyBuffer(device,buffers[i],nullptr); vkFreeMemory(device,allocations[i],nullptr);}
    if(indexed_mode){vkUnmapMemory(device,allocations[14]);vkDestroyBuffer(device,buffers[14],nullptr);vkFreeMemory(device,allocations[14],nullptr);}
#ifdef ORDER_CHARACTER_ALIAS_ORACLE
    vkUnmapMemory(device,alias_memory);vkDestroyBuffer(device,alias_buffer,nullptr);vkFreeMemory(device,alias_memory,nullptr);
#endif
    vkDestroyDevice(device,nullptr); vkDestroyInstance(instance,nullptr);
    return mismatches || geometry_mismatches || !negative_control ? 1 : 0;
}
