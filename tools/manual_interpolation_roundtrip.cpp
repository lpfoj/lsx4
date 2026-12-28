

#include <vulkan/vulkan.h>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <vector>
#include "shader_recompiler/backend/spirv/manual_interpolation_geometry.h"

static void check(VkResult result, const char* operation) {
    if (result != VK_SUCCESS) {
        std::fprintf(stderr, "%s: VkResult=%d\n", operation, result);
        std::exit(2);
    }
}
#define VK_CHECK(expr) check((expr), #expr)

static std::vector<uint32_t> load(const char* path) {
    std::ifstream input(path, std::ios::binary | std::ios::ate);
    const auto size = input.tellg();
    if (size < 20 || size > 1024 * 1024 || size % 4) std::exit(3);
    std::vector<uint32_t> words(size_t(size) / 4);
    input.seekg(0); input.read(reinterpret_cast<char*>(words.data()), size);
    if (!input || words[0] != 0x07230203) std::exit(3);
    return words;
}

int main(int argc, char** argv) {
    if (argc != 3) return 3;
    const auto vertex = load(argv[1]), fragment = load(argv[2]);
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName = "PS4 raw interpolation roundtrip";
    app.apiVersion = VK_API_VERSION_1_1;
    VkInstanceCreateInfo ici{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ici.pApplicationInfo = &app;
    VkInstance instance{};
    VK_CHECK(vkCreateInstance(&ici, nullptr, &instance));
    uint32_t count{};
    VK_CHECK(vkEnumeratePhysicalDevices(instance, &count, nullptr));
    if (count != 1) return 4;
    VkPhysicalDevice physical{};
    VK_CHECK(vkEnumeratePhysicalDevices(instance, &count, &physical));
    VkPhysicalDeviceProperties properties{};
    VkPhysicalDeviceFeatures available{};
    vkGetPhysicalDeviceProperties(physical, &properties);
    vkGetPhysicalDeviceFeatures(physical, &available);
    std::printf("device=%s api=%u driver=%u geometry=%u\n", properties.deviceName,
                properties.apiVersion, properties.driverVersion, available.geometryShader);
    if (!available.geometryShader) return 4;
    const auto& limits = properties.limits;
    Shader::Backend::SPIRV::ManualInterpolationGeometry bridge;
    std::string error;
    if (!Shader::Backend::SPIRV::LowerManualInterpolationWithGeometry(
            vertex, fragment, 3,
            {limits.maxGeometryInputComponents, limits.maxGeometryOutputComponents,
             limits.maxGeometryTotalOutputComponents, limits.maxGeometryOutputVertices,
             limits.maxFragmentInputComponents}, bridge, error)) {
        std::fprintf(stderr, "lowering: %s\n", error.c_str()); return 5;
    }
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, nullptr);
    std::vector<VkQueueFamilyProperties> families(count);
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, families.data());
    uint32_t family{};
    while (family < count && !(families[family].queueFlags & VK_QUEUE_GRAPHICS_BIT)) ++family;
    if (family == count) return 4;
    const float priority = 0.1f;
    VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex = family; qci.queueCount = 1; qci.pQueuePriorities = &priority;
    VkPhysicalDeviceFeatures enabled{};
    enabled.geometryShader = VK_TRUE;
    VkDeviceCreateInfo dci{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dci.queueCreateInfoCount = 1; dci.pQueueCreateInfos = &qci; dci.pEnabledFeatures = &enabled;
    VkDevice device{};
    VK_CHECK(vkCreateDevice(physical, &dci, nullptr, &device));
    VkQueue queue{}; vkGetDeviceQueue(device, family, 0, &queue);
    VkPhysicalDeviceMemoryProperties memory_properties{};
    vkGetPhysicalDeviceMemoryProperties(physical, &memory_properties);
    const auto allocate = [&](VkMemoryRequirements requirements, VkMemoryPropertyFlags flags) {
        uint32_t type = 0;
        while (type < memory_properties.memoryTypeCount &&
               (!(requirements.memoryTypeBits & (1u << type)) ||
                (memory_properties.memoryTypes[type].propertyFlags & flags) != flags)) ++type;
        if (type == memory_properties.memoryTypeCount) std::exit(4);
        VkMemoryAllocateInfo info{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
        info.allocationSize = requirements.size; info.memoryTypeIndex = type;
        VkDeviceMemory allocation{};
        VK_CHECK(vkAllocateMemory(device, &info, nullptr, &allocation));
        return allocation;
    };
    constexpr uint32_t Width = 32, Height = 32;
    constexpr VkDeviceSize Bytes = Width * Height * 4 * sizeof(uint32_t);
    VkImageCreateInfo imci{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
    imci.imageType = VK_IMAGE_TYPE_2D; imci.format = VK_FORMAT_R32G32B32A32_UINT;
    imci.extent = {Width, Height, 1}; imci.mipLevels = imci.arrayLayers = 1;
    imci.samples = VK_SAMPLE_COUNT_1_BIT; imci.tiling = VK_IMAGE_TILING_OPTIMAL;
    imci.usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
    VkImage image{}; VK_CHECK(vkCreateImage(device, &imci, nullptr, &image));
    VkMemoryRequirements requirements{};
    vkGetImageMemoryRequirements(device, image, &requirements);
    auto image_memory = allocate(requirements, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
    VK_CHECK(vkBindImageMemory(device, image, image_memory, 0));
    VkImageViewCreateInfo ivci{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
    ivci.image = image; ivci.viewType = VK_IMAGE_VIEW_TYPE_2D; ivci.format = imci.format;
    ivci.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
    VkImageView view{}; VK_CHECK(vkCreateImageView(device, &ivci, nullptr, &view));
    VkBufferCreateInfo bci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    bci.size = Bytes; bci.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    VkBuffer buffer{}; VK_CHECK(vkCreateBuffer(device, &bci, nullptr, &buffer));
    vkGetBufferMemoryRequirements(device, buffer, &requirements);
    auto buffer_memory = allocate(requirements,
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    VK_CHECK(vkBindBufferMemory(device, buffer, buffer_memory, 0));
    void* mapped{};
    VK_CHECK(vkMapMemory(device, buffer_memory, 0, VK_WHOLE_SIZE, 0, &mapped));
    std::memset(mapped, 0xa5, Bytes);

    VkAttachmentDescription attachment{};
    attachment.format = imci.format; attachment.samples = VK_SAMPLE_COUNT_1_BIT;
    attachment.loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR; attachment.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
    attachment.stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE;
    attachment.stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE;
    attachment.initialLayout = VK_IMAGE_LAYOUT_UNDEFINED;
    attachment.finalLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
    VkAttachmentReference reference{0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
    VkSubpassDescription subpass{};
    subpass.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS;
    subpass.colorAttachmentCount = 1; subpass.pColorAttachments = &reference;
    std::array<VkSubpassDependency, 2> deps{};
    deps[0] = {VK_SUBPASS_EXTERNAL, 0, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,
        VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, 0, VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, 0};
    deps[1] = {0, VK_SUBPASS_EXTERNAL, VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,
        VK_PIPELINE_STAGE_TRANSFER_BIT, VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT, 0};
    VkRenderPassCreateInfo rpci{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO};
    rpci.attachmentCount = 1; rpci.pAttachments = &attachment;
    rpci.subpassCount = 1; rpci.pSubpasses = &subpass;
    rpci.dependencyCount = deps.size(); rpci.pDependencies = deps.data();
    VkRenderPass render_pass{}; VK_CHECK(vkCreateRenderPass(device, &rpci, nullptr, &render_pass));
    VkFramebufferCreateInfo fbci{VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO};
    fbci.renderPass = render_pass; fbci.attachmentCount = 1; fbci.pAttachments = &view;
    fbci.width = Width; fbci.height = Height; fbci.layers = 1;
    VkFramebuffer framebuffer{}; VK_CHECK(vkCreateFramebuffer(device, &fbci, nullptr, &framebuffer));
    VkPushConstantRange push{VK_SHADER_STAGE_VERTEX_BIT, 0, 48};
    VkPipelineLayoutCreateInfo plci{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    plci.pushConstantRangeCount = 1; plci.pPushConstantRanges = &push;
    VkPipelineLayout layout{}; VK_CHECK(vkCreatePipelineLayout(device, &plci, nullptr, &layout));
    std::array<VkShaderModule, 3> modules{};
    std::array<VkPipelineShaderStageCreateInfo, 3> stages{};
    const std::array<const std::vector<uint32_t>*, 3> code{&vertex, &bridge.geometry, &bridge.pixel};
    const std::array<VkShaderStageFlagBits, 3> stage_bits{
        VK_SHADER_STAGE_VERTEX_BIT, VK_SHADER_STAGE_GEOMETRY_BIT, VK_SHADER_STAGE_FRAGMENT_BIT};
    for (unsigned i = 0; i < modules.size(); ++i) {
        VkShaderModuleCreateInfo smci{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
        smci.codeSize = code[i]->size() * 4; smci.pCode = code[i]->data();
        VK_CHECK(vkCreateShaderModule(device, &smci, nullptr, &modules[i]));
        stages[i] = {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, nullptr, 0,
                     stage_bits[i], modules[i], "main", nullptr};
    }
    VkPipelineVertexInputStateCreateInfo vertex_input{VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo assembly{VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO};
    assembly.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
    VkViewport viewport{0, 0, float(Width), float(Height), 0, 1};
    VkRect2D scissor{{0, 0}, {Width, Height}};
    VkPipelineViewportStateCreateInfo vp{VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO};
    vp.viewportCount = vp.scissorCount = 1; vp.pViewports = &viewport; vp.pScissors = &scissor;
    VkPipelineRasterizationStateCreateInfo raster{VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO};
    raster.polygonMode = VK_POLYGON_MODE_FILL; raster.cullMode = VK_CULL_MODE_NONE;
    raster.frontFace = VK_FRONT_FACE_COUNTER_CLOCKWISE; raster.lineWidth = 1;
    VkPipelineMultisampleStateCreateInfo samples{VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO};
    samples.rasterizationSamples = VK_SAMPLE_COUNT_1_BIT;
    VkPipelineColorBlendAttachmentState blend_attachment{};
    blend_attachment.colorWriteMask = 15;
    VkPipelineColorBlendStateCreateInfo blend{VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO};
    blend.attachmentCount = 1; blend.pAttachments = &blend_attachment;
    VkGraphicsPipelineCreateInfo gpci{VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO};
    gpci.stageCount = stages.size(); gpci.pStages = stages.data(); gpci.pVertexInputState = &vertex_input;
    gpci.pInputAssemblyState = &assembly; gpci.pViewportState = &vp; gpci.pRasterizationState = &raster;
    gpci.pMultisampleState = &samples; gpci.pColorBlendState = &blend;
    gpci.layout = layout; gpci.renderPass = render_pass;
    VkPipeline pipeline{};
    VK_CHECK(vkCreateGraphicsPipelines(device, VK_NULL_HANDLE, 1, &gpci, nullptr, &pipeline));
    VkCommandPoolCreateInfo cpci{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cpci.queueFamilyIndex = family;
    VkCommandPool pool{}; VK_CHECK(vkCreateCommandPool(device, &cpci, nullptr, &pool));
    VkCommandBufferAllocateInfo cbai{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    cbai.commandPool = pool; cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY; cbai.commandBufferCount = 1;
    VkCommandBuffer command{}; VK_CHECK(vkAllocateCommandBuffers(device, &cbai, &command));
    VkCommandBufferBeginInfo cbbi{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    cbbi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    VK_CHECK(vkBeginCommandBuffer(command, &cbbi));
    VkClearValue clear{};
    VkRenderPassBeginInfo rpbi{VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO};
    rpbi.renderPass = render_pass; rpbi.framebuffer = framebuffer; rpbi.renderArea = scissor;
    rpbi.clearValueCount = 1; rpbi.pClearValues = &clear;

    const std::array<uint32_t, 12> patterns{
        0x00000001, 0x80000000, 0x7fc12345, 0x7f812345,
        0xffffffff, 0x7fff8000, 0x80000001, 0x007fffff,
        0x3c003800, 0xbc00391a, 0x7f800000, 0xff800000};
    vkCmdBeginRenderPass(command, &rpbi, VK_SUBPASS_CONTENTS_INLINE);
    vkCmdBindPipeline(command, VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline);
    vkCmdPushConstants(command, layout, VK_SHADER_STAGE_VERTEX_BIT, 0, sizeof(patterns), patterns.data());
    vkCmdDraw(command, 3, 1, 0, 0);
    vkCmdEndRenderPass(command);
    VkBufferImageCopy copy{};
    copy.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
    copy.imageExtent = {Width, Height, 1};
    vkCmdCopyImageToBuffer(command, image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, buffer, 1, &copy);
    VkBufferMemoryBarrier host{VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER};
    host.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT; host.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
    host.srcQueueFamilyIndex = host.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
    host.buffer = buffer; host.size = Bytes;
    vkCmdPipelineBarrier(command, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                         0, 0, nullptr, 1, &host, 0, nullptr);
    VK_CHECK(vkEndCommandBuffer(command));
    VkFenceCreateInfo fci{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO};
    VkFence fence{}; VK_CHECK(vkCreateFence(device, &fci, nullptr, &fence));
    VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO};
    submit.commandBufferCount = 1; submit.pCommandBuffers = &command;
    VK_CHECK(vkQueueSubmit(queue, 1, &submit, fence));
    VK_CHECK(vkWaitForFences(device, 1, &fence, VK_TRUE, 5000000000ULL));
    const auto* result = static_cast<const uint32_t*>(mapped);
    uint32_t mismatches = 0;
    for (uint32_t y = 0; y < Height; ++y) for (uint32_t x = 0; x < Width; ++x) {
        for (uint32_t c = 0; c < 4; ++c) {
            const auto expected = patterns[(x % 3) * 4 + c];
            const auto actual = result[(y * Width + x) * 4 + c];
            if (actual != expected && mismatches++ < 16)
                std::printf("mismatch x=%u y=%u component=%u expected=%08x actual=%08x\n", x, y, c, expected, actual);
        }
    }
    std::printf("words=%u mismatches=%u transport=%s\n", Width * Height * 4,
                mismatches, mismatches ? "FAIL" : "PASS");
    vkDestroyFence(device, fence, nullptr); vkDestroyCommandPool(device, pool, nullptr);
    vkDestroyPipeline(device, pipeline, nullptr);
    for (auto module : modules) vkDestroyShaderModule(device, module, nullptr);
    vkDestroyPipelineLayout(device, layout, nullptr); vkDestroyFramebuffer(device, framebuffer, nullptr);
    vkDestroyRenderPass(device, render_pass, nullptr); vkUnmapMemory(device, buffer_memory);
    vkDestroyBuffer(device, buffer, nullptr); vkFreeMemory(device, buffer_memory, nullptr);
    vkDestroyImageView(device, view, nullptr); vkDestroyImage(device, image, nullptr);
    vkFreeMemory(device, image_memory, nullptr); vkDestroyDevice(device, nullptr);
    vkDestroyInstance(instance, nullptr);
    return mismatches ? 1 : 0;
}
