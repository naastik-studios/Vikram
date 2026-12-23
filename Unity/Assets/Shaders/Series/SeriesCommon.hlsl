#ifndef VIKRAM_SERIES_COMMON_INCLUDED
#define VIKRAM_SERIES_COMMON_INCLUDED

// Sequence clock set by SeriesSequence each evaluated frame, so offline renders are deterministic.
float _SeriesTime;

float SeriesHash(float2 p, float seed)
{
    p = frac(p * float2(123.34, 456.21) + seed * 0.1234);
    p += dot(p, p + 45.32);
    return frac(p.x * p.y);
}

float SeriesNoise(float2 p, float seed)
{
    float2 i = floor(p);
    float2 f = frac(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = SeriesHash(i, seed);
    float b = SeriesHash(i + float2(1, 0), seed);
    float c = SeriesHash(i + float2(0, 1), seed);
    float d = SeriesHash(i + float2(1, 1), seed);
    return lerp(lerp(a, b, f.x), lerp(c, d, f.x), f.y);
}

float SeriesFbm(float2 p, float seed)
{
    float sum = 0.0;
    float amplitude = 0.5;
    [unroll] for (int k = 0; k < 5; k++)
    {
        sum += amplitude * SeriesNoise(p, seed + k * 17.0);
        p = p * 2.03 + float2(17.1, 9.7);
        amplitude *= 0.5;
    }
    return sum;
}

#endif
