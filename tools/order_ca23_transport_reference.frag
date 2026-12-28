#version 450
layout(location=0) flat in uvec4 packed;
layout(location=0) out vec4 color;
void main() {
    uint h=packed.x^packed.y^packed.z^packed.w;
    color=vec4(vec3(h&255u,(h>>8)&255u,(h>>16)&255u)/255.0,1.0);
}
