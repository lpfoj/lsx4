#version 450
layout(location=0) in vec3 bary;
layout(location=4) flat in vec4 a1[3];
layout(location=0) out vec4 color;
void main() {
    vec2 uv = unpackHalf2x16(floatBitsToUint(a1[0].x))*bary.x
            + unpackHalf2x16(floatBitsToUint(a1[1].x))*bary.y
            + unpackHalf2x16(floatBitsToUint(a1[2].x))*bary.z;
    color = vec4(uv*.5+.5, .5, 1);
}
