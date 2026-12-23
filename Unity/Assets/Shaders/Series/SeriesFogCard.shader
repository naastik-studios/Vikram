// Drifting volumetric-looking fog and smoke on camera-facing cards, softened against scene depth.
Shader "Vikram/Series/Fog Card"
{
    Properties
    {
        [HDR] _Color ("Color", Color) = (0.35, 0.42, 0.55, 1)
        _Density ("Density", Range(0, 2)) = 0.6
        _Scale ("Noise Scale", Vector) = (2.2, 1.2, 0, 0)
        _Flow ("Flow (uv per second)", Vector) = (0.03, 0.006, 0, 0)
        _Contrast ("Contrast", Range(0.5, 4)) = 1.6
        _SoftDepth ("Soft Depth (m)", Float) = 2
        _NearFade ("Near Fade (m)", Float) = 1.5
        _EdgeSoftness ("Edge Softness", Range(0.01, 0.5)) = 0.3
        _Seed ("Seed", Float) = 0
    }
    SubShader
    {
        Tags { "RenderType" = "Transparent" "Queue" = "Transparent" "RenderPipeline" = "UniversalPipeline" "IgnoreProjector" = "True" }
        Blend SrcAlpha OneMinusSrcAlpha
        ZWrite Off
        Cull Off
        Pass
        {
            Name "SeriesFog"
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/DeclareDepthTexture.hlsl"
            #include "SeriesCommon.hlsl"

            CBUFFER_START(UnityPerMaterial)
                half4 _Color;
                half _Density;
                float4 _Scale;
                float4 _Flow;
                half _Contrast;
                float _SoftDepth;
                float _NearFade;
                half _EdgeSoftness;
                half _Seed;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float2 uv : TEXCOORD0; };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; float4 screen : TEXCOORD1; float eyeDepth : TEXCOORD2; };

            Varyings vert(Attributes v)
            {
                Varyings o;
                VertexPositionInputs p = GetVertexPositionInputs(v.positionOS.xyz);
                o.positionCS = p.positionCS;
                o.uv = v.uv;
                o.screen = ComputeScreenPos(p.positionCS);
                o.eyeDepth = -p.positionVS.z;
                return o;
            }

            half4 frag(Varyings i) : SV_Target
            {
                float2 p = i.uv * _Scale.xy + _Flow.xy * _SeriesTime;
                float n = SeriesFbm(p, _Seed);
                float n2 = SeriesFbm(p * 1.9 - _Flow.xy * _SeriesTime * 0.6 + 3.1, _Seed + 5);
                float shape = saturate(pow(saturate(n * 0.65 + n2 * 0.5), _Contrast) * 1.6);
                float2 e = smoothstep(0, _EdgeSoftness, i.uv) * smoothstep(0, _EdgeSoftness, 1 - i.uv);
                shape *= e.x * e.y;
                float2 screenUV = i.screen.xy / i.screen.w;
                float scene = LinearEyeDepth(SampleSceneDepth(screenUV), _ZBufferParams);
                float soft = saturate((scene - i.eyeDepth) / max(_SoftDepth, 0.01));
                float near = saturate((i.eyeDepth - _ProjectionParams.y) / max(_NearFade, 0.01));
                return half4(_Color.rgb, saturate(shape * _Density * soft * near * _Color.a));
            }
            ENDHLSL
        }
    }
}
