// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef LIQUIDGLASS_BLUR_GLSL
#define LIQUIDGLASS_BLUR_GLSL

// Dense 5x5 binomial Gaussian, reconstructed with nine bilinear samples.
// Pair weights 4 + 1 at +/-1.2 texels; the centre has weight 6.
// Increasing tap spacing creates displaced copies of edges, not a wider
// Gaussian. The Kawase pyramid owns the radius; this pass only smooths it.
vec3 lgGaussianBlur(sampler2D texUnit, vec2 texel, vec2 uvCenter)
{
    vec3 total = vec3(0.0);
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            float weight = (x == 0 ? 6.0 : 5.0) * (y == 0 ? 6.0 : 5.0);
            vec2 coord = uvCenter + vec2(float(x), float(y)) * texel * 1.2;
            total += LG_SAMPLE(texUnit, clamp(coord, 0.0, 1.0)).rgb * weight;
        }
    }
    return total / 256.0;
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
