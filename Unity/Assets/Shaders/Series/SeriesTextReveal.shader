// Title, caption and credit text: an ember-edged noise reveal (and burn-away when Reveal runs back to 0).
Shader "Vikram/Series/Text Reveal"
{
    Properties
    {
        _MainTex ("Text (alpha)", 2D) = "white" {}
        [HDR] _Color ("Color", Color) = (1, 1, 1, 1)
        [HDR] _EdgeColor ("Ember Edge", Color) = (6, 1.6, 0.25, 1)
        _Reveal ("Reveal", Range(0, 1)) = 1
        _EdgeWidth ("Edge Width", Range(0.005, 0.4)) = 0.09
        _NoiseScale ("Noise Scale", Float) = 7
        _Sweep ("Left-to-right Sweep", Range(0, 1)) = 0.55
        _Fade ("Fade", Range(0, 1)) = 1
        _Seed ("Seed", Float) = 0
        _Shimmer ("Heat Shimmer", Range(0, 0.02)) = 0.002
        _TextureColor ("Use Texture Colour", Range(0, 1)) = 0
        [Enum(UnityEngine.Rendering.CompareFunction)] _ZTest ("ZTest (Always for overlays)", Float) = 8
    }
    SubShader
    {
        Tags { "RenderType" = "Transparent" "Queue" = "Transparent+10" "RenderPipeline" = "UniversalPipeline" "IgnoreProjector" = "True" }
        Blend SrcAlpha OneMinusSrcAlpha
        ZWrite Off
        ZTest [_ZTest]
        Cull Off
        Pass
        {
            Name "SeriesText"
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "SeriesCommon.hlsl"

            TEXTURE2D(_MainTex);
            SAMPLER(sampler_MainTex);
            CBUFFER_START(UnityPerMaterial)
                float4 _MainTex_ST;
                half4 _Color;
                half4 _EdgeColor;
                half _Reveal;
                half _EdgeWidth;
                half _NoiseScale;
                half _Sweep;
                half _Fade;
                half _Seed;
                half _Shimmer;
                half _TextureColor;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float2 uv : TEXCOORD0; };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; };

            Varyings vert(Attributes v)
            {
                Varyings o;
                o.positionCS = TransformObjectToHClip(v.positionOS.xyz);
                o.uv = TRANSFORM_TEX(v.uv, _MainTex);
                return o;
            }

            half4 frag(Varyings i) : SV_Target
            {
                float2 uv = i.uv;
                float wobble = SeriesNoise(uv * float2(9, 3) + float2(0, _SeriesTime * 0.7), _Seed) - 0.5;
                uv.x += wobble * _Shimmer * (1.0 - _Reveal * 0.5);
                half4 tex = SAMPLE_TEXTURE2D(_MainTex, sampler_MainTex, uv);
                half alpha = tex.a;
                float field = lerp(SeriesFbm(uv * _NoiseScale * float2(2.2, 1.0), _Seed), uv.x, _Sweep);
                float front = _Reveal * (1.0 + 2.0 * _EdgeWidth) - _EdgeWidth;
                float visible = smoothstep(field - 0.008, field + 0.008, front);
                float edge = (1.0 - smoothstep(0.0, _EdgeWidth, front - field)) * visible;
                half3 color = _Color.rgb * lerp(1, tex.rgb, _TextureColor) + _EdgeColor.rgb * edge;
                return half4(color, alpha * visible * _Fade * _Color.a);
            }
            ENDHLSL
        }
    }
}
