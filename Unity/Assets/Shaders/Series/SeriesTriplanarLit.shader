// World-space (triplanar) PBR for sets and props without reliable UVs. Uses URP lighting, shadows, SSAO and fog.
// Mask map: R = metal, G = ambient occlusion, A = smoothness (see Production/tools/polyhaven_to_urp.py).
Shader "Vikram/Series/Triplanar Lit"
{
    Properties
    {
        _BaseMap ("Albedo", 2D) = "white" {}
        [NoScaleOffset][Normal] _BumpMap ("Normal", 2D) = "bump" {}
        [NoScaleOffset] _MaskMap ("Mask (R metal, G AO, A smooth)", 2D) = "white" {}
        _BaseColor ("Tint", Color) = (1, 1, 1, 1)
        _Tiling ("Metres per Tile", Float) = 2
        _BlendSharpness ("Blend Sharpness", Range(1, 16)) = 6
        _NormalStrength ("Normal Strength", Range(0, 2)) = 1
        _Smoothness ("Smoothness Scale", Range(0, 1.5)) = 1
        _Metallic ("Metallic Scale", Range(0, 1)) = 0
        _OcclusionStrength ("Occlusion Strength", Range(0, 1)) = 1
        _Variation ("Macro Variation", Range(0, 1)) = 0.25
        _VariationScale ("Variation Scale (1/m)", Float) = 0.18
        _DirtColor ("Contact Grime", Color) = (0.35, 0.3, 0.26, 1)
        _DirtHeight ("Grime Height (m)", Float) = -100
        _DirtFade ("Grime Fade (m)", Float) = 0.6
        [HDR] _EmissionColor ("Emission", Color) = (0, 0, 0, 1)
        _EmissionCracks ("Emission in Cavities", Range(0, 1)) = 0.8
        [Enum(UnityEngine.Rendering.CullMode)] _Cull ("Cull", Float) = 2
    }
    SubShader
    {
        Tags { "RenderType" = "Opaque" "RenderPipeline" = "UniversalPipeline" "Queue" = "Geometry" }
        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }
            Cull [_Cull]
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE
            #pragma multi_compile _ _ADDITIONAL_LIGHTS_VERTEX _ADDITIONAL_LIGHTS
            #pragma multi_compile_fragment _ _ADDITIONAL_LIGHT_SHADOWS
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile_fog
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"
            #include "SeriesCommon.hlsl"

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);
            TEXTURE2D(_BumpMap); SAMPLER(sampler_BumpMap);
            TEXTURE2D(_MaskMap); SAMPLER(sampler_MaskMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                half4 _BaseColor;
                float _Tiling;
                half _BlendSharpness, _NormalStrength, _Smoothness, _Metallic, _OcclusionStrength;
                half _Variation;
                float _VariationScale;
                half4 _DirtColor;
                float _DirtHeight, _DirtFade;
                half4 _EmissionColor;
                half _EmissionCracks;
                half _Cull;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; };
            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float3 positionWS : TEXCOORD0;
                float3 normalWS : TEXCOORD1;
                half fogFactor : TEXCOORD2;
            };

            Varyings vert(Attributes v)
            {
                Varyings o;
                VertexPositionInputs p = GetVertexPositionInputs(v.positionOS.xyz);
                o.positionCS = p.positionCS;
                o.positionWS = p.positionWS;
                o.normalWS = TransformObjectToWorldNormal(v.normalOS);
                o.fogFactor = ComputeFogFactor(p.positionCS.z);
                return o;
            }

            half4 frag(Varyings i, bool frontFace : SV_IsFrontFace) : SV_Target
            {
                float3 n = normalize(i.normalWS) * (frontFace ? 1 : -1);
                float3 w = pow(abs(n), _BlendSharpness);
                w /= (w.x + w.y + w.z);
                float3 p = i.positionWS / max(_Tiling, 0.001);
                float3 s = step(0, n) * 2 - 1;
                float2 uvX = float2(p.z * s.x, p.y);
                float2 uvY = float2(p.x * s.y, p.z);
                float2 uvZ = float2(-p.x * s.z, p.y);

                half4 albedo = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, uvX) * w.x
                             + SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, uvY) * w.y
                             + SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, uvZ) * w.z;
                half4 mask = SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, uvX) * w.x
                           + SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, uvY) * w.y
                           + SAMPLE_TEXTURE2D(_MaskMap, sampler_MaskMap, uvZ) * w.z;
                half3 tX = UnpackNormalScale(SAMPLE_TEXTURE2D(_BumpMap, sampler_BumpMap, uvX), _NormalStrength);
                half3 tY = UnpackNormalScale(SAMPLE_TEXTURE2D(_BumpMap, sampler_BumpMap, uvY), _NormalStrength);
                half3 tZ = UnpackNormalScale(SAMPLE_TEXTURE2D(_BumpMap, sampler_BumpMap, uvZ), _NormalStrength);
                tX.x *= s.x; tY.x *= s.y; tZ.x *= -s.z;
                // Whiteout blend (Golus) of the three tangent-space normals into world space.
                tX = half3(tX.xy + n.zy, abs(tX.z) * n.x);
                tY = half3(tY.xy + n.xz, abs(tY.z) * n.y);
                tZ = half3(tZ.xy + n.xy, abs(tZ.z) * n.z);
                float3 normalWS = normalize(tX.zyx * w.x + tY.xzy * w.y + tZ.xyz * w.z);

                float macro = SeriesFbm(i.positionWS.xz * _VariationScale + i.positionWS.y * 0.05, 11.0);
                half3 color = albedo.rgb * _BaseColor.rgb * lerp(1 - _Variation, 1 + _Variation, macro);
                float grime = 1 - saturate((i.positionWS.y - _DirtHeight) / max(_DirtFade, 0.01));
                color = lerp(color, color * _DirtColor.rgb, grime);

                SurfaceData surface = (SurfaceData)0;
                surface.albedo = color;
                surface.metallic = mask.r * _Metallic;
                surface.smoothness = saturate(mask.a * _Smoothness);
                surface.occlusion = lerp(1, mask.g, _OcclusionStrength);
                half cavity = saturate(1 - mask.g * 1.25);
                surface.emission = _EmissionColor.rgb * lerp(1, cavity * 2.5, _EmissionCracks);
                surface.alpha = 1;
                surface.normalTS = half3(0, 0, 1);

                InputData input = (InputData)0;
                input.positionWS = i.positionWS;
                input.normalWS = normalWS;
                input.viewDirectionWS = GetWorldSpaceNormalizeViewDir(i.positionWS);
                input.shadowCoord = TransformWorldToShadowCoord(i.positionWS);
                input.fogCoord = i.fogFactor;
                input.bakedGI = SampleSH(normalWS);
                input.normalizedScreenSpaceUV = GetNormalizedScreenSpaceUV(i.positionCS);
                input.shadowMask = half4(1, 1, 1, 1);

                half4 result = UniversalFragmentPBR(input, surface);
                result.rgb = MixFog(result.rgb, input.fogCoord);
                return half4(result.rgb, 1);
            }
            ENDHLSL
        }
        UsePass "Universal Render Pipeline/Lit/SHADOWCASTER"
        UsePass "Universal Render Pipeline/Lit/DEPTHONLY"
        UsePass "Universal Render Pipeline/Lit/DEPTHNORMALS"
    }
    FallBack "Hidden/Universal Render Pipeline/FallbackError"
}
