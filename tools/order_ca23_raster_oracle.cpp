



#include <vulkan/vulkan.h>
#include <algorithm>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
#include <unistd.h>

static void check(VkResult r,const char* what){if(r!=VK_SUCCESS){std::fprintf(stderr,"%s: %d\n",what,r);std::exit(2);}}
#define CHECK(x) check((x),#x)
static std::vector<unsigned char> load(const char* path){
    std::ifstream f(path,std::ios::binary|std::ios::ate);auto n=f.tellg();
    if(n<=0||n>4*1024*1024)std::exit(3);
    std::vector<unsigned char> b(static_cast<size_t>(n));f.seekg(0);f.read(reinterpret_cast<char*>(b.data()),n);
    if(!f)std::exit(3);return b;
}
struct Buffer {VkBuffer buffer{};VkDeviceMemory memory{};void* mapped{};};
struct Image {VkImage image{};VkImageView view{};VkDeviceMemory memory{};};
int main(int argc,char** argv){
    const bool normal_prefix=argc==9 && std::strcmp(argv[7],"normal-prefix")==0;
    const bool transport=argc==9 && (std::strcmp(argv[7],"raw-transport")==0 || normal_prefix);
    if(argc!=7 && !(argc==8 && std::strcmp(argv[7],"explain-msaa")==0) && !transport)return 3;
    const bool explain_msaa=argc==8;
    std::string stat;std::getline(std::ifstream("/proc/self/stat"),stat);
    std::printf("oraclePid=%d stat=%s\n",int(getpid()),stat.c_str());std::fflush(stdout);
    const auto vs=load(argv[1]),fixture=load(argv[2]),gs=load(argv[3]),indices=load(argv[4]),
        direct_fs=load(argv[5]),geometry_fs=load(argv[6]);
    if(fixture.size()<144||std::memcmp(fixture.data(),"ORDERVS1",8)||indices.size()!=7440)return 3;
    size_t at=8;
    auto word=[&](){if(at+4>fixture.size())std::exit(3);uint32_t v;std::memcpy(&v,fixture.data()+at,4);at+=4;return v;};
    if(word()!=9213||word()!=9)return 3;
    std::array<unsigned char,128> push{};std::memcpy(push.data(),fixture.data()+at,128);at+=128;
    std::array<std::vector<unsigned char>,9> inputs;
    for(auto& input:inputs){auto n=word();if(!n||n>1048576||at+n>fixture.size())return 3;input.assign(fixture.begin()+at,fixture.begin()+at+n);at+=n;}
    if(at+9213*16!=fixture.size())return 3;
    for(size_t i=0;i<indices.size();i+=2){uint16_t v;std::memcpy(&v,indices.data()+i,2);if(v>1150)return 3;}
    constexpr unsigned width=1920,height=800;constexpr size_t bytes=width*height*4;
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};app.pApplicationName="ca23 raster coverage differential";app.apiVersion=VK_API_VERSION_1_3;
    VkInstanceCreateInfo ici{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};ici.pApplicationInfo=&app;
    VkInstance instance{};CHECK(vkCreateInstance(&ici,nullptr,&instance));
    uint32_t count{};CHECK(vkEnumeratePhysicalDevices(instance,&count,nullptr));if(count!=1)return 4;
    VkPhysicalDevice physical{};CHECK(vkEnumeratePhysicalDevices(instance,&count,&physical));
    VkPhysicalDeviceProperties props{};vkGetPhysicalDeviceProperties(physical,&props);if(props.apiVersion<VK_API_VERSION_1_3)return 4;
    auto get_features=reinterpret_cast<PFN_vkGetPhysicalDeviceFeatures2>(vkGetInstanceProcAddr(instance,"vkGetPhysicalDeviceFeatures2"));if(!get_features)return 4;
    VkPhysicalDeviceVulkan12Features f12{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES};
    VkPhysicalDeviceVulkan11Features f11{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES};f11.pNext=&f12;
    VkPhysicalDeviceFeatures2 f{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2};f.pNext=&f11;get_features(physical,&f);
    if(!f.features.geometryShader||!f.features.shaderInt16||!f.features.shaderInt64||!f11.storageBuffer16BitAccess||!f12.shaderFloat16||
       !f11.shaderDrawParameters||!f12.shaderInt8||!f12.storageBuffer8BitAccess||props.limits.maxPushConstantsSize<128||
       props.limits.maxPerStageDescriptorStorageBuffers<9||props.limits.maxGeometryOutputComponents<43||
       props.limits.maxGeometryTotalOutputComponents<129||props.limits.maxGeometryOutputVertices<3||
       props.limits.maxGeometryInputComponents<16||props.limits.maxFragmentInputComponents<39||
       props.limits.maxFramebufferWidth<width||props.limits.maxFramebufferHeight<height)return 4;
    VkImageFormatProperties format{};
    CHECK(vkGetPhysicalDeviceImageFormatProperties(physical,VK_FORMAT_R8G8B8A8_UNORM,VK_IMAGE_TYPE_2D,VK_IMAGE_TILING_OPTIMAL,
        VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT,0,&format));
    if((format.sampleCounts&(VK_SAMPLE_COUNT_1_BIT|VK_SAMPLE_COUNT_2_BIT))!=(VK_SAMPLE_COUNT_1_BIT|VK_SAMPLE_COUNT_2_BIT))return 4;
    std::printf("device=%s driver=%u moduleProvenance=run.json liveDraw=0\n",props.deviceName,props.driverVersion);
    vkGetPhysicalDeviceQueueFamilyProperties(physical,&count,nullptr);std::vector<VkQueueFamilyProperties> families(count);
    vkGetPhysicalDeviceQueueFamilyProperties(physical,&count,families.data());uint32_t family=0;
    while(family<count&&!(families[family].queueFlags&VK_QUEUE_GRAPHICS_BIT))++family;if(family==count)return 4;
    float priority=.1f;VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};qci.queueFamilyIndex=family;qci.queueCount=1;qci.pQueuePriorities=&priority;
    VkPhysicalDeviceFeatures enabled{};enabled.geometryShader=enabled.shaderInt16=enabled.shaderInt64=VK_TRUE;
    f11={VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES};f12={VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES};
    f11.pNext=&f12;f11.storageBuffer16BitAccess=f11.shaderDrawParameters=VK_TRUE;f12.shaderInt8=f12.storageBuffer8BitAccess=f12.shaderFloat16=VK_TRUE;
    VkDeviceCreateInfo dci{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};dci.pNext=&f11;dci.queueCreateInfoCount=1;dci.pQueueCreateInfos=&qci;dci.pEnabledFeatures=&enabled;
    VkDevice device{};CHECK(vkCreateDevice(physical,&dci,nullptr,&device));VkQueue queue{};vkGetDeviceQueue(device,family,0,&queue);
    VkPhysicalDeviceMemoryProperties memory{};vkGetPhysicalDeviceMemoryProperties(physical,&memory);
    auto type_for=[&](uint32_t bits,VkMemoryPropertyFlags flags){for(uint32_t t=0;t<memory.memoryTypeCount;++t)if((bits&(1u<<t))&&(memory.memoryTypes[t].propertyFlags&flags)==flags)return t;std::exit(4);};
    auto make_buffer=[&](size_t n,VkBufferUsageFlags usage){Buffer b;VkBufferCreateInfo ci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};ci.size=n;ci.usage=usage;CHECK(vkCreateBuffer(device,&ci,nullptr,&b.buffer));
        VkMemoryRequirements r{};vkGetBufferMemoryRequirements(device,b.buffer,&r);VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};ai.allocationSize=r.size;
        ai.memoryTypeIndex=type_for(r.memoryTypeBits,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);CHECK(vkAllocateMemory(device,&ai,nullptr,&b.memory));
        CHECK(vkBindBufferMemory(device,b.buffer,b.memory,0));CHECK(vkMapMemory(device,b.memory,0,VK_WHOLE_SIZE,0,&b.mapped));return b;};
    auto free_buffer=[&](Buffer b){vkUnmapMemory(device,b.memory);vkDestroyBuffer(device,b.buffer,nullptr);vkFreeMemory(device,b.memory,nullptr);};
    auto make_image=[&](VkSampleCountFlagBits samples){Image image;VkImageCreateInfo ci{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};ci.imageType=VK_IMAGE_TYPE_2D;ci.format=VK_FORMAT_R8G8B8A8_UNORM;
        ci.extent={width,height,1};ci.mipLevels=ci.arrayLayers=1;ci.samples=samples;ci.tiling=VK_IMAGE_TILING_OPTIMAL;ci.usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
        CHECK(vkCreateImage(device,&ci,nullptr,&image.image));VkMemoryRequirements r{};vkGetImageMemoryRequirements(device,image.image,&r);
        VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};ai.allocationSize=r.size;ai.memoryTypeIndex=type_for(r.memoryTypeBits,0);
        CHECK(vkAllocateMemory(device,&ai,nullptr,&image.memory));CHECK(vkBindImageMemory(device,image.image,image.memory,0));
        VkImageViewCreateInfo vi{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};vi.image=image.image;vi.viewType=VK_IMAGE_VIEW_TYPE_2D;vi.format=ci.format;vi.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
        CHECK(vkCreateImageView(device,&vi,nullptr,&image.view));return image;};
    auto free_image=[&](Image i){vkDestroyImageView(device,i.view,nullptr);vkDestroyImage(device,i.image,nullptr);vkFreeMemory(device,i.memory,nullptr);};
    std::array<Buffer,9> buffers;std::array<VkDescriptorSetLayoutBinding,9> bindings{};std::array<VkDescriptorBufferInfo,9> infos{};
    for(unsigned i=0;i<9;++i){buffers[i]=make_buffer(inputs[i].size(),VK_BUFFER_USAGE_STORAGE_BUFFER_BIT);std::memcpy(buffers[i].mapped,inputs[i].data(),inputs[i].size());
        bindings[i]={20+i,VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,1,VK_SHADER_STAGE_VERTEX_BIT,nullptr};infos[i]={buffers[i].buffer,0,inputs[i].size()};}
    Buffer ib=make_buffer(indices.size(),VK_BUFFER_USAGE_INDEX_BUFFER_BIT),rb=make_buffer(bytes,VK_BUFFER_USAGE_TRANSFER_DST_BIT);
    std::memcpy(ib.mapped,indices.data(),indices.size());
    VkDescriptorSetLayoutCreateInfo slci{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};slci.bindingCount=9;slci.pBindings=bindings.data();VkDescriptorSetLayout set_layout{};CHECK(vkCreateDescriptorSetLayout(device,&slci,nullptr,&set_layout));
    VkDescriptorPoolSize ps{VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,9};VkDescriptorPoolCreateInfo dpci{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};dpci.maxSets=1;dpci.poolSizeCount=1;dpci.pPoolSizes=&ps;VkDescriptorPool dp{};CHECK(vkCreateDescriptorPool(device,&dpci,nullptr,&dp));
    VkDescriptorSetAllocateInfo dsai{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};dsai.descriptorPool=dp;dsai.descriptorSetCount=1;dsai.pSetLayouts=&set_layout;VkDescriptorSet set{};CHECK(vkAllocateDescriptorSets(device,&dsai,&set));
    std::array<VkWriteDescriptorSet,9> writes{};for(unsigned i=0;i<9;++i){writes[i]={VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};writes[i].dstSet=set;writes[i].dstBinding=20+i;writes[i].descriptorCount=1;writes[i].descriptorType=VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;writes[i].pBufferInfo=&infos[i];}vkUpdateDescriptorSets(device,9,writes.data(),0,nullptr);
    VkPushConstantRange push_range{VK_SHADER_STAGE_VERTEX_BIT,0,128};VkPipelineLayoutCreateInfo plci{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};plci.setLayoutCount=1;plci.pSetLayouts=&set_layout;plci.pushConstantRangeCount=1;plci.pPushConstantRanges=&push_range;VkPipelineLayout layout{};CHECK(vkCreatePipelineLayout(device,&plci,nullptr,&layout));
    auto module=[&](const auto& b){if(b.size()%4||b.size()<20)std::exit(3);VkShaderModuleCreateInfo ci{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};ci.codeSize=b.size();ci.pCode=reinterpret_cast<const uint32_t*>(b.data());VkShaderModule m{};CHECK(vkCreateShaderModule(device,&ci,nullptr,&m));return m;};
    auto vsm=module(vs),gsm=module(gs),dfm=module(direct_fs),gfm=module(geometry_fs);
    VkShaderModule reference_gsm=transport?module(load(argv[8])):VK_NULL_HANDLE;
    VkCommandPoolCreateInfo cpci{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};cpci.queueFamilyIndex=family;VkCommandPool pool{};CHECK(vkCreateCommandPool(device,&cpci,nullptr,&pool));
    unsigned total_mismatch=0,negative=0;
    for(auto samples:{VK_SAMPLE_COUNT_1_BIT,VK_SAMPLE_COUNT_2_BIT}){
        if(explain_msaa && samples==VK_SAMPLE_COUNT_1_BIT)continue;
        if(transport && samples!=VK_SAMPLE_COUNT_1_BIT)continue;
        Image color=make_image(samples),resolve{};if(samples!=VK_SAMPLE_COUNT_1_BIT)resolve=make_image(VK_SAMPLE_COUNT_1_BIT);
        std::array<VkAttachmentDescription,2> attachments{};attachments[0].format=VK_FORMAT_R8G8B8A8_UNORM;attachments[0].samples=samples;attachments[0].loadOp=VK_ATTACHMENT_LOAD_OP_CLEAR;attachments[0].storeOp=VK_ATTACHMENT_STORE_OP_STORE;attachments[0].stencilLoadOp=VK_ATTACHMENT_LOAD_OP_DONT_CARE;attachments[0].stencilStoreOp=VK_ATTACHMENT_STORE_OP_DONT_CARE;attachments[0].finalLayout=VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
        attachments[1]=attachments[0];attachments[1].samples=VK_SAMPLE_COUNT_1_BIT;attachments[1].loadOp=VK_ATTACHMENT_LOAD_OP_DONT_CARE;
        VkAttachmentReference cref{0,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL},rref{1,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
        VkSubpassDescription sub{};sub.pipelineBindPoint=VK_PIPELINE_BIND_POINT_GRAPHICS;sub.colorAttachmentCount=1;sub.pColorAttachments=&cref;if(samples!=VK_SAMPLE_COUNT_1_BIT)sub.pResolveAttachments=&rref;
        std::array<VkSubpassDependency,2> dependencies{};dependencies[0]={VK_SUBPASS_EXTERNAL,0,VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,0,VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,0};
        dependencies[1]={0,VK_SUBPASS_EXTERNAL,VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT,0};
        VkRenderPassCreateInfo rpci{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO};rpci.attachmentCount=samples==VK_SAMPLE_COUNT_1_BIT?1:2;rpci.pAttachments=attachments.data();rpci.subpassCount=1;rpci.pSubpasses=&sub;rpci.dependencyCount=2;rpci.pDependencies=dependencies.data();VkRenderPass pass{};CHECK(vkCreateRenderPass(device,&rpci,nullptr,&pass));
        std::array<VkImageView,2> views{color.view,resolve.view};VkFramebufferCreateInfo fbci{VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO};fbci.renderPass=pass;fbci.attachmentCount=rpci.attachmentCount;fbci.pAttachments=views.data();fbci.width=width;fbci.height=height;fbci.layers=1;VkFramebuffer fb{};CHECK(vkCreateFramebuffer(device,&fbci,nullptr,&fb));
        std::vector<unsigned char> baseline;
        for(unsigned mode=0;mode<2;++mode){
            std::array<VkPipelineShaderStageCreateInfo,3> stages{};for(auto& s:stages){s.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;s.pName="main";}
            stages[0].stage=VK_SHADER_STAGE_VERTEX_BIT;stages[0].module=vsm;stages[1].stage=mode?VK_SHADER_STAGE_GEOMETRY_BIT:VK_SHADER_STAGE_FRAGMENT_BIT;stages[1].module=mode?gsm:dfm;stages[2].stage=VK_SHADER_STAGE_FRAGMENT_BIT;stages[2].module=gfm;
            if(transport){stages[1].stage=VK_SHADER_STAGE_GEOMETRY_BIT;stages[1].module=mode?gsm:reference_gsm;stages[2].module=mode?gfm:dfm;}
            VkPipelineVertexInputStateCreateInfo vi{VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};VkPipelineInputAssemblyStateCreateInfo ia{VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO};ia.topology=VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
            VkViewport viewport{0,0,float(width),float(height),0,1};VkRect2D scissor{{0,0},{width,height}};VkPipelineViewportStateCreateInfo vp{VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO};vp.viewportCount=vp.scissorCount=1;vp.pViewports=&viewport;vp.pScissors=&scissor;
            VkPipelineRasterizationStateCreateInfo raster{VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO};raster.polygonMode=VK_POLYGON_MODE_FILL;raster.cullMode=VK_CULL_MODE_NONE;raster.frontFace=VK_FRONT_FACE_COUNTER_CLOCKWISE;raster.lineWidth=1;
            VkPipelineMultisampleStateCreateInfo ms{VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO};ms.rasterizationSamples=samples;
            VkPipelineColorBlendAttachmentState blend{};blend.colorWriteMask=15;VkPipelineColorBlendStateCreateInfo cb{VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO};cb.attachmentCount=1;cb.pAttachments=&blend;
            VkGraphicsPipelineCreateInfo pci{VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO};pci.stageCount=(mode||transport)?3:2;pci.pStages=stages.data();pci.pVertexInputState=&vi;pci.pInputAssemblyState=&ia;pci.pViewportState=&vp;pci.pRasterizationState=&raster;pci.pMultisampleState=&ms;pci.pColorBlendState=&cb;pci.layout=layout;pci.renderPass=pass;
            VkPipeline pipeline{};CHECK(vkCreateGraphicsPipelines(device,VK_NULL_HANDLE,1,&pci,nullptr,&pipeline));
            VkCommandBufferAllocateInfo cai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};cai.commandPool=pool;cai.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY;cai.commandBufferCount=1;VkCommandBuffer cmd{};CHECK(vkAllocateCommandBuffers(device,&cai,&cmd));VkCommandBufferBeginInfo bi{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};CHECK(vkBeginCommandBuffer(cmd,&bi));
            VkClearValue clear{};VkRenderPassBeginInfo rbi{VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO};rbi.renderPass=pass;rbi.framebuffer=fb;rbi.renderArea=scissor;rbi.clearValueCount=1;rbi.pClearValues=&clear;vkCmdBeginRenderPass(cmd,&rbi,VK_SUBPASS_CONTENTS_INLINE);
            vkCmdBindPipeline(cmd,VK_PIPELINE_BIND_POINT_GRAPHICS,pipeline);vkCmdBindDescriptorSets(cmd,VK_PIPELINE_BIND_POINT_GRAPHICS,layout,0,1,&set,0,nullptr);vkCmdPushConstants(cmd,layout,VK_SHADER_STAGE_VERTEX_BIT,0,128,push.data());vkCmdBindIndexBuffer(cmd,ib.buffer,0,VK_INDEX_TYPE_UINT16);vkCmdDrawIndexed(cmd,3720,1,0,0,0);vkCmdEndRenderPass(cmd);
            VkBufferImageCopy copy{};copy.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1};copy.imageExtent={width,height,1};vkCmdCopyImageToBuffer(cmd,resolve.image?resolve.image:color.image,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,rb.buffer,1,&copy);
            VkBufferMemoryBarrier barrier{VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER};barrier.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;barrier.dstAccessMask=VK_ACCESS_HOST_READ_BIT;barrier.srcQueueFamilyIndex=barrier.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED;barrier.buffer=rb.buffer;barrier.size=VK_WHOLE_SIZE;vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,0,nullptr,1,&barrier,0,nullptr);CHECK(vkEndCommandBuffer(cmd));
            VkFenceCreateInfo fci{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};VkFence fence{};CHECK(vkCreateFence(device,&fci,nullptr,&fence));VkSubmitInfo si{VK_STRUCTURE_TYPE_SUBMIT_INFO};si.commandBufferCount=1;si.pCommandBuffers=&cmd;CHECK(vkQueueSubmit(queue,1,&si,fence));CHECK(vkWaitForFences(device,1,&fence,VK_TRUE,5000000000ull));
            const auto* pixels=static_cast<const unsigned char*>(rb.mapped);unsigned covered=0,mismatch=0;std::array<unsigned,4> box{width,height,0,0};
            std::array<unsigned,256> alpha_hist{};std::array<unsigned,65536> pairs{};unsigned max_delta=0,occupancy_delta=0;
            for(unsigned y=0;y<height;++y)for(unsigned x=0;x<width;++x){size_t i=(y*width+x)*4+3;if(pixels[i]){++covered;box[0]=std::min(box[0],x);box[1]=std::min(box[1],y);box[2]=std::max(box[2],x);box[3]=std::max(box[3],y);}++alpha_hist[pixels[i]];if(mode){mismatch+=pixels[i]!=baseline[i];++pairs[baseline[i]*256+pixels[i]];max_delta=std::max(max_delta,unsigned(std::abs(int(pixels[i])-int(baseline[i]))));occupancy_delta+=(pixels[i]!=0)!=(baseline[i]!=0);}}
            if(!covered||covered>=width*height)return 5;
            if(transport){unsigned printed=0;for(size_t i=0;i<bytes&&printed<8;i+=4)if(pixels[i+3]){std::printf("rawSample mode=%u pixel=%zu rgb=%u,%u,%u\n",mode,i/4,pixels[i],pixels[i+1],pixels[i+2]);++printed;}}
            if(transport&&mode){unsigned rgb_mismatch=0,max_rgb_delta=0;for(size_t i=0;i<bytes;i+=4){bool different=false;for(unsigned c=0;c<3;++c){const auto delta=unsigned(std::abs(int(pixels[i+c])-int(baseline[i+c])));different|=delta>(normal_prefix?2u:0u);max_rgb_delta=std::max(max_rgb_delta,delta);}rgb_mismatch+=different;}std::printf("fragmentComparison rgbMismatchPixels=%u maxRgbDelta=%u tolerance=%u covered=%u\n",rgb_mismatch,max_rgb_delta,normal_prefix?2u:0u,covered);total_mismatch+=rgb_mismatch;}
            if(!mode)baseline.assign(pixels,pixels+bytes);else{total_mismatch+=mismatch;for(size_t i=3;i<bytes;i+=4)negative+=(pixels[i]!=static_cast<unsigned char>(baseline[i]^1));}
            std::printf("samples=%u geometry=%u covered=%u bbox=%u,%u,%u,%u alphaMismatch=%u\n",unsigned(samples),mode,covered,box[0],box[1],box[2],box[3],mismatch);std::fflush(stdout);
            if(explain_msaa){for(unsigned a=0;a<256;++a)if(alpha_hist[a])std::printf("alpha[%u]=%u ",a,alpha_hist[a]);std::printf("\n");if(mode){std::printf("maxAlphaDelta=%u occupancyDelta=%u\n",max_delta,occupancy_delta);for(unsigned a=0;a<256;++a)for(unsigned b=0;b<256;++b)if(a!=b && pairs[a*256+b])std::printf("alphaPair %u -> %u count=%u\n",a,b,pairs[a*256+b]);}std::fflush(stdout);}
            vkDestroyFence(device,fence,nullptr);vkFreeCommandBuffers(device,pool,1,&cmd);vkDestroyPipeline(device,pipeline,nullptr);
        }
        vkDestroyFramebuffer(device,fb,nullptr);vkDestroyRenderPass(device,pass,nullptr);free_image(color);if(resolve.image)free_image(resolve);
    }
    std::printf("comparison=%s comparatorAlphaPerturbation=%s frozenFixtureOnly=1 liveArtifactFixed=0\n",total_mismatch?"DIFF":"PASS",negative?"DETECTED":"FAILED");
    vkDestroyCommandPool(device,pool,nullptr);for(auto m:{vsm,gsm,dfm,gfm})vkDestroyShaderModule(device,m,nullptr);
    if(reference_gsm)vkDestroyShaderModule(device,reference_gsm,nullptr);
    vkDestroyPipelineLayout(device,layout,nullptr);vkDestroyDescriptorPool(device,dp,nullptr);vkDestroyDescriptorSetLayout(device,set_layout,nullptr);
    for(auto b:buffers)free_buffer(b);free_buffer(ib);free_buffer(rb);vkDestroyDevice(device,nullptr);vkDestroyInstance(instance,nullptr);
    return total_mismatch||!negative?1:0;
}
