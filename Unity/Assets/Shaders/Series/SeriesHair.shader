// Hair cards for the cast: alpha-tested strands with two highlights that run across the hair (Kajiya-Kay), soft wrapped
// diffuse, and the same shading on both sides of a card. Strands run along V in the atlas (cast_hair.py).
Shader "Vikram/Series/Hair"
{
    Properties
    {
        [MainTexture] _BaseMap ("Strands (A = coverage)", 2D) = "white" {}
        [MainColor] _BaseColor ("Tint", Color) = (1, 1, 1, 1)
        _Cutoff ("Cutoff", Range(0, 1)) = 0.33
        _Smoothness ("Gloss", Range(0, 1)) = 0.5
        _SpecColor1 ("Outer Highlight", Color) = (0.26, 0.25, 0.24, 1)
        _SpecColor2 ("Inner Highlight", Color) = (0.17, 0.13, 0.10, 1)
        _Shift ("Highlight Shift", Range(-0.5, 0.5)) = 0.08
        [HideInInspector] _BumpMap ("Normal", 2D) = "bump" {}
        [HideInInspector] _Cull ("Cull", Float) = 0
    }
    SubShader
    {
        Tags { "RenderType" = "TransparentCutout" "RenderPipeline" = "UniversalPipeline" "Queue" = "AlphaTest" }
        Pass
        {
            Name "ForwardLit"
            Tags { "LightMode" = "UniversalForward" }
            Cull Off
            AlphaToMask On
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
            float4 _BaseMap_TexelSize;
            CBUFFER_START(UnityPerMaterial)
                float4 _BaseMap_ST;
                half4 _BaseColor, _SpecColor1, _SpecColor2;
                half _Cutoff, _Smoothness, _Shift, _Cull;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float3 normalOS : NORMAL; float4 tangentOS : TANGENT; float2 uv : TEXCOORD0; };
            struct Varyings
            {
                float4 positionCS : SV_POSITION;
                float2 uv : TEXCOORD0;
                float3 positionWS : TEXCOORD1;
                float3 normalWS : TEXCOORD2;
                float3 strandWS : TEXCOORD3;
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
                o.strandWS = n.bitangentWS;
                o.uv = TRANSFORM_TEX(v.uv, _BaseMap);
                o.fogFactor = ComputeFogFactor(p.positionCS.z);
                return o;
            }

            half Lobe(half3 strand, half3 h, half exponent)
            {
                half th = dot(strand, h);
                half s = sqrt(max(0.0001, 1 - th * th));
                return smoothstep(-1, 0, th) * pow(s, exponent);
            }

            half3 Shade(Light light, half3 n, half3 strand, half3 v, half3 albedo, half grain)
            {
                half nl = dot(n, light.direction);
                half diffuse = saturate((nl + 0.35) / 1.35);
                half3 h = normalize(light.direction + v);
                half3 t1 = normalize(strand + n * (_Shift + grain * 0.12));
                half3 t2 = normalize(strand + n * (-_Shift * 1.4 + grain * 0.16));
                half gloss = lerp(24, 160, _Smoothness);
                half3 spec = _SpecColor1.rgb * Lobe(t1, h, gloss) + _SpecColor2.rgb * Lobe(t2, h, gloss * 0.35) * saturate(albedo * 6 + 0.25);
                half back = pow(saturate(dot(-light.direction, v)), 6) * 0.25;  // light through the edge of the hair
                half atten = light.distanceAttenuation * light.shadowAttenuation;
                return light.color * atten * (albedo * (diffuse + back) + spec * saturate(nl * 1.6 + 0.35) * 0.42);
            }

            // White hair in full light washes out to one flat patch: its tone is held back and the strands are set apart
            // around the mean colour of the lock. Dark hair (mean below 0.06 linear) is left as it is.
            half3 LightHair(half3 c, half3 mean)
            {
                half m = dot(mean, half3(0.3, 0.5, 0.2));
                half w = smoothstep(0.06, 0.35, m);
                half ratio = dot(c, half3(0.3, 0.5, 0.2)) / max(m, 0.02);
                return c * lerp(1, clamp(pow(max(ratio, 0.05), 1.1), 0.12, 1.35) / (1 + 0.9 * m), w);
            }

            half4 frag(Varyings i) : SV_Target
            {
                half4 tex = SAMPLE_TEXTURE2D(_BaseMap, sampler_BaseMap, i.uv);
                // Coverage kept with distance: small mips lose alpha, so it is scaled back up.
                float2 px = i.uv * _BaseMap_TexelSize.zw;
                float mip = max(0, 0.5 * log2(max(dot(ddx(px), ddx(px)), dot(ddy(px), ddy(px)))));
                half alpha = tex.a * _BaseColor.a * (1 + mip * 0.22);
                half edge = saturate((alpha - _Cutoff) / max(fwidth(alpha), 0.001) + 0.5);
                alpha = saturate(edge * lerp(1, alpha * 1.15, 0.65));  // thin strands stay see-through (MSAA coverage)
                clip(alpha - 0.12);

                half3 albedo = LightHair(tex.rgb, SAMPLE_TEXTURE2D_LOD(_BaseMap, sampler_BaseMap, i.uv, 6).rgb) * _BaseColor.rgb;
                half3 n = normalize(i.normalWS);
                half3 strand = normalize(i.strandWS);
                half3 v = GetWorldSpaceNormalizeViewDir(i.positionWS);
                half grain = frac(sin(floor(i.uv.x * 512) * 12.9898) * 43758.5453) - 0.5;
                half ao = 1;
                float2 screenUV = GetNormalizedScreenSpaceUV(i.positionCS);
                #if defined(_SCREEN_SPACE_OCCLUSION)
                ao = SampleAmbientOcclusion(screenUV);
                #endif
                half3 color = SampleSH(n) * albedo * ao;
                color += Shade(GetMainLight(TransformWorldToShadowCoord(i.positionWS)), n, strand, v, albedo, grain) * lerp(0.6, 1, ao);
                #if defined(_ADDITIONAL_LIGHTS)
                InputData inputData = (InputData)0;
                inputData.positionWS = i.positionWS;
                inputData.normalizedScreenSpaceUV = screenUV;
                uint count = GetAdditionalLightsCount();
                LIGHT_LOOP_BEGIN(count)
                    color += Shade(GetAdditionalLight(lightIndex, i.positionWS, half4(1, 1, 1, 1)), n, strand, v, albedo, grain);
                LIGHT_LOOP_END
                #endif
                return half4(MixFog(color, i.fogFactor), alpha);
            }
            ENDHLSL
        }
        UsePass "Universal Render Pipeline/Lit/SHADOWCASTER"
        UsePass "Universal Render Pipeline/Lit/DEPTHONLY"
        UsePass "Universal Render Pipeline/Lit/DEPTHNORMALS"
    }
    FallBack "Hidden/Universal Render Pipeline/FallbackError"
}
