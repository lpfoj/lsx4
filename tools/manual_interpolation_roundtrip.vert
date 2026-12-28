#version 450
out gl_PerVertex { vec4 gl_Position; };
layout(push_constant) uniform Payload { uvec4 value[3]; } payload;
layout(location=0) out vec4 packed;
void main() {
    const vec2 positions[3] = vec2[3](vec2(-1,-1), vec2(3,-1), vec2(-1,3));
    gl_Position = vec4(positions[gl_VertexIndex], 0, 1);
    packed = uintBitsToFloat(payload.value[gl_VertexIndex]);
}
