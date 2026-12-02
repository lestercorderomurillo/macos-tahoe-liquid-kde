// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef LIQUIDGLASS_BLUR_GLSL
#define LIQUIDGLASS_BLUR_GLSL

// Reconstruct the half-resolution blur pyramid with a cubic B-spline.
// Group its four weights per axis into pairs for hardware linear filtering.
vec3 lgReconstructBlur(sampler2D texUnit, vec2 texel, vec2 uv)
{
    vec2 position = uv / texel - 0.5;
    vec2 phase = fract(position);
    vec2 inv = 1.0 - phase;
    vec2 first = inv * inv * inv / 6.0;
    vec2 last = phase * phase * phase / 6.0;
    vec2 left = first + (4.0 - 6.0 * phase * phase + 3.0 * phase * phase * phase) / 6.0;
    vec2 right = 1.0 - left;

    vec2 center = floor(position) + 0.5;
    vec2 lo = (center - first / left) * texel;
    vec2 hi = (center + 1.0 + last / right) * texel;
    vec3 lower = mix(LG_SAMPLE(texUnit, lo).rgb,
                     LG_SAMPLE(texUnit, vec2(hi.x, lo.y)).rgb, right.x);
    vec3 upper = mix(LG_SAMPLE(texUnit, vec2(lo.x, hi.y)).rgb,
                     LG_SAMPLE(texUnit, hi).rgb, right.x);
    return mix(lower, upper, right.y);
}

// The window backlight never calls this function. Evaluate the blurred card
// against white ink, then scale the original RGB without replacing its image.
float lgCardLuminance(vec3 rgb)
{
    vec3 linear = mix(pow((rgb + 0.055) / 1.055, vec3(2.4)), rgb / 12.92,
                      step(rgb, vec3(0.04045)));
    return dot(linear, vec3(0.2126, 0.7152, 0.0722));
}

float lgCardGain(sampler2D texUnit, vec2 center, vec2 delta, mat4 matrix, vec3 materialOffset, vec4 contrast)
{
    vec3 mean = (LG_SAMPLE(texUnit, center + delta).rgb + LG_SAMPLE(texUnit, center - delta).rgb
               + LG_SAMPLE(texUnit, center + vec2(delta.x, -delta.y)).rgb
               + LG_SAMPLE(texUnit, center + vec2(-delta.x, delta.y)).rgb) * 0.25;
    vec3 painted = ((vec4(mean, 1.0) * matrix).rgb + materialOffset) * contrast.z + contrast.w;
    float average = lgCardLuminance(clamp(painted, 0.0, 1.0));
    return 1.0 - contrast.y * smoothstep(contrast.x, mix(contrast.x, 1.0, 0.55), average);
}

#endif
