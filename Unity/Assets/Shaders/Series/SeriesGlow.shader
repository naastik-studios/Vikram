// Additive radial glow: moon halo, lamp and flame glows, logo flares. Optional solid core disc and flicker.
Shader "Vikram/Series/Glow"
{
    Properties
    {
        [HDR] _Color ("Color", Color) = (1, 0.6, 0.3, 1)
        _Intensity ("Intensity", Float) = 1
        _Falloff ("Halo Falloff", Range(0.5, 12)) = 3
        _Core ("Core Radius", Range(0, 0.5)) = 0
        [HDR] _CoreColor ("Core Color", Color) = (1, 1, 1, 1)
        _CoreSoftness ("Core Softness", Range(0.001, 0.2)) = 0.01
        _Flicker ("Flicker", Range(0, 1)) = 0
        _FlickerSpeed ("Flicker Speed", Float) = 9
        _Seed ("Seed", Float) = 0
        _Stretch ("Horizontal Streak", Range(0, 1)) = 0
    }
    SubShader
    {
        Tags { "RenderType" = "Transparent" "Queue" = "Transparent+5" "RenderPipeline" = "UniversalPipeline" "IgnoreProjector" = "True" }
        Blend One One
        ZWrite Off
        Cull Off
        Pass
        {
            Name "SeriesGlow"
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "SeriesCommon.hlsl"

            CBUFFER_START(UnityPerMaterial)
                half4 _Color;
                half _Intensity;
                half _Falloff;
                half _Core;
                half4 _CoreColor;
                half _CoreSoftness;
                half _Flicker;
                half _FlickerSpeed;
                half _Seed;
                half _Stretch;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float2 uv : TEXCOORD0; half4 color : COLOR; };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; half4 color : COLOR; };

            Varyings vert(Attributes v)
            {
                Varyings o;
                o.positionCS = TransformObjectToHClip(v.positionOS.xyz);
                o.uv = v.uv;
                o.color = v.color;
                return o;
            }

            half4 frag(Varyings i) : SV_Target
            {
                float2 d = i.uv * 2 - 1;
                float r = length(d);
                float halo = pow(saturate(1 - r), _Falloff);
                float streak = pow(saturate(1 - abs(d.y) * 14), 3) * pow(saturate(1 - abs(d.x)), 2) * _Stretch;
                float core = 1 - smoothstep(_Core - _CoreSoftness, _Core + _CoreSoftness, r);
                float flicker = 1 - _Flicker * SeriesNoise(float2(_SeriesTime * _FlickerSpeed, _Seed), _Seed);
                half3 color = (_Color.rgb * (halo + streak) + _CoreColor.rgb * core * step(0.0001, _Core)) * _Intensity * flicker;
                return half4(color, 0);
            }
            ENDHLSL
        }
    }
}
