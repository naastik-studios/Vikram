// Skin for the cast: URP lighting plus a cheap scattering term. Light creeps past the terminator with a warm tint and
// fine pores soften in the red, so faces do not look like painted plastic.
// Smoothness map: A = smoothness (matte where hair roots are painted), written by Blender/tools/cast_character.py.
Shader "Vikram/Series/Skin"
{
    Properties
    {
        [MainTexture] _BaseMap ("Albedo", 2D) = "white" {}
        [MainColor] _BaseColor ("Tint", Color) = (1, 1, 1, 1)
        [NoScaleOffset][Normal] _BumpMap ("Pores", 2D) = "bump" {}
        _BumpScale ("Pore Strength", Range(0, 2)) = 1
        [NoScaleOffset] _MetallicGlossMap ("Smoothness (A)", 2D) = "white" {}
        _Smoothness ("Smoothness", Range(0, 1)) = 0.5
        _ScatterColor ("Scatter", Color) = (0.85, 0.32, 0.18, 1)
        _Scatter ("Scatter Amount", Range(0, 1)) = 0.45
        _Wrap ("Wrap", Range(0, 1)) = 0.42
        _Sheen ("Peach Fuzz", Range(0, 1)) = 0.12
        [HideInInspector] _Cutoff ("Cutoff", Float) = 0.5
        [HideInInspector] _Cull ("Cull", Float) = 2
    }
    SubShader
    {
        Tags { "RenderType" = "Opaque" "RenderPipeline" = "UniversalPipeline" "Queue" = "Geometry" }
        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }
            HLSLPROGRAM
            #pragma target 3.5
            #pragma vertex vert
            #pragma fragment frag
            #pragma multi_compile _ _MAIN_LIGHT_SHADOWS _MAIN_LIGHT_SHADOWS_CASCADE _MAIN_LIGHT_SHADOWS_SCREEN
            #pragma multi_compile _ _ADDITIONAL_LIGHTS_VERTEX _ADDITIONAL_LIGHTS
            #pragma multi_compile_fragment _ _ADDITIONAL_LIGHT_SHADOWS
            #pragma multi_compile_fragment _ _SHADOWS_SOFT _SHADOWS_SOFT_LOW _SHADOWS_SOFT_MEDIUM _SHADOWS_SOFT_HIGH
            #pragma multi_compile_fragment _ _SCREEN_SPACE_OCCLUSION
            #pragma multi_compile _ _CLUSTER_LIGHT_LOOP
            #pragma multi_compile_fog
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Lighting.hlsl"

            TEXTURE2D(_BaseMap); SAMPLER(sampler_BaseMap);
            TEXTURE2D(_BumpMap); SAMPLER(sampler_BumpMap);
            TEXTURE2D(_MetallicGlossMap); SAMPLER(sampler_MetallicGlossMap);
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                half4 _BaseColor, _ScatterColor;
                half _BumpScale, _Smoothness, _Scatter, _Wrap, _Sheen, _Cutoff, _Cull;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; float4 tangentOS : TANGENT; float2 uv : TEXCOORD0; };
            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 positionWS : TEXCOORD1;
                float3 normalWS : TEXCOORD2;
                float4 tangentWS : TEXCOORD3;
                half fogFactor : TEXCOORD4;
            };

            Varyings vert(Attributes v)
            {
                Varyings o;
                VertexPositionInputs p = GetVertexPositionInputs(v.positionOS.xyz);
                VertexNormalInputs n = GetVertexNormalInputs(v.normalOS, v.tangentOS);
                o.positionCS = p.positionCS;
                o.positionWS = p.positionWS;
                o.normalWS = n.normalWS;
                o.tangentWS = float4(n.tangentWS, v.tangentOS.w * GetOddNegativeScale());
                o.uv = TRANSFORM_TEX(v.uv, _BaseMap);
                o.fogFactor = ComputeFogFactor(p.positionCS.z);
                return o;
            }

            // Light that has travelled under the skin: the soft wrap minus the direct part, warm at the terminator.
            half3 Scatter(Light light, half3 smoothNormal)
            {
                half nl = dot(smoothNormal, light.direction);
                half wrapped = saturate((nl + _Wrap) / (1 + _Wrap));
                wrapped *= wrapped;
                half bleed = max(0, wrapped - saturate(nl) * 0.75);
                half shadow = lerp(0.35, 1, light.shadowAttenuation);
                return light.color * (light.distanceAttenuation * shadow * bleed);
            }

            half4 frag(Varyings i) : SV_Target
            {
                half3 smoothN = normalize(i.normalWS);
                half3 nTS = UnpackNormalScale(SAMPLE_TEXTURE2D(_BumpMap, sampler_BumpMap, i.uv), _BumpScale);
                half3 bitangent = i.tangentWS.w * cross(i.normalWS, i.tangentWS.xyz);
                half3 normalWS = normalize(TransformTangentToWorld(nTS, half3x3(i.tangentWS.xyz, bitangent, i.normalWS)));
                half3 albedo = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, i.uv).rgb * _BaseColor.rgb;
                half smooth = SAMPLE_TEXTURE2D(_MetallicGlossMap, sampler_MetallicGlossMap, i.uv).a * _Smoothness;

                SurfaceData surface = (SurfaceData)0;
                surface.albedo = albedo;
                surface.smoothness = smooth;
                surface.occlusion = 1;
                surface.alpha = 1;
                surface.normalTS = nTS;

                InputData input = (InputData)0;
                input.positionWS = i.positionWS;
                input.positionCS = i.positionCS;
                input.normalWS = normalWS;
                input.viewDirectionWS = GetWorldSpaceNormalizeViewDir(i.positionWS);
                input.shadowCoord = TransformWorldToShadowCoord(i.positionWS);
                input.fogCoord = i.fogFactor;
                input.bakedGI = SampleSH(lerp(normalWS, smoothN, 0.6));
                input.normalizedScreenSpaceUV = GetNormalizedScreenSpaceUV(i.positionCS);
                input.shadowMask = half4(1, 1, 1, 1);
                half4 result = UniversalFragmentPBR(input, surface);

                half3 under = Scatter(GetMainLight(input.shadowCoord), smoothN);
                #if defined(_ADDITIONAL_LIGHTS)
                InputData inputData = input;
                uint count = GetAdditionalLightsCount();
                LIGHT_LOOP_BEGIN(count)
                    under += Scatter(GetAdditionalLight(lightIndex, i.positionWS, half4(1, 1, 1, 1)), smoothN);
                LIGHT_LOOP_END
                #endif
                half occlusion = 1;
                #if defined(_SCREEN_SPACE_OCCLUSION)
                occlusion = SampleAmbientOcclusion(input.normalizedScreenSpaceUV);
                #endif
                result.rgb += under * albedo * _ScatterColor.rgb * (_Scatter * 2 * lerp(0.5, 1, occlusion));
                half rim = pow(1 - saturate(dot(smoothN, input.viewDirectionWS)), 4);
                result.rgb += rim * _Sheen * albedo * (input.bakedGI + under);
                return half4(MixFog(result.rgb, i.fogFactor), 1);
            }
            ENDHLSL
        }
        UsePass "Universal Render Pipeline/Lit/SHADOWCASTER"
        UsePass "Universal Render Pipeline/Lit/DEPTHONLY"
        UsePass "Universal Render Pipeline/Lit/DEPTHNORMALS"
    }
    FallBack "Hidden/Universal Render Pipeline/FallbackError"
}
