#version 450
layout(location=0) in vec3 bary;
layout(location=4) flat in vec4 a1[3];
layout(location=7) flat in vec4 a2[3];
layout(location=0) out vec4 color;
vec3 decodeNormal(int i) {
    // Independent sign extension through shifts, not OpBitFieldSExtract.
    int xy = floatBitsToInt(a1[i].w);
    int z = floatBitsToInt(a2[i].x);
    return vec3((xy << 16) >> 16, xy >> 16, (z << 16) >> 16) / 32767.0;
}
void main() {
    vec3 n = normalize(decodeNormal(0)*bary.x + decodeNormal(1)*bary.y + decodeNormal(2)*bary.z);
    color = vec4(n*.5+.5, 1);
}
