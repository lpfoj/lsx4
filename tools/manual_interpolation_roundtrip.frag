#version 450
#extension GL_EXT_fragment_shader_barycentric : require
layout(location=0) pervertexEXT in vec4 packed[3];
layout(location=0) out uvec4 color;
void main() {
    color = floatBitsToUint(packed[int(gl_FragCoord.x) % 3]);
}
