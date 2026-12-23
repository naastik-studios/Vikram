// Painterly night sky for URP: horizon-to-zenith gradient, a large moon with halo, banded cloud and sparse stars.
Shader "Vikram/Series/Night Sky"
{
    Properties
    {
        [HDR] _Zenith ("Zenith", Color) = (0.01, 0.015, 0.035, 1)
        [HDR] _Horizon ("Horizon", Color) = (0.09, 0.11, 0.16, 1)
        [HDR] _Ground ("Below Horizon", Color) = (0.015, 0.014, 0.016, 1)
        _MoonDirection ("Moon Direction", Vector) = (0, 0.25, 1, 0)
        [HDR] _MoonColor ("Moon Color", Color) = (2.6, 2.5, 2.2, 1)
        _MoonSize ("Moon Angular Radius", Range(0.005, 0.2)) = 0.06
        [HDR] _HaloColor ("Halo Color", Color) = (0.35, 0.4, 0.5, 1)
        _HaloFalloff ("Halo Falloff", Range(1, 64)) = 10
        [HDR] _CloudColor ("Cloud Color", Color) = (0.12, 0.13, 0.17, 1)
        _CloudAmount ("Cloud Amount", Range(0, 1)) = 0.5
        _Stars ("Stars", Range(0, 4)) = 1
        _Seed ("Seed", Float) = 3
    }
    SubShader
    {
        Tags { "Queue" = "Background" "RenderType" = "Background" "PreviewType" = "Skybox" "RenderPipeline" = "UniversalPipeline" }
        Cull Off
        ZWrite Off
        Pass
        {
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "SeriesCommon.hlsl"

            CBUFFER_START(UnityPerMaterial)
                half4 _Zenith, _Horizon, _Ground, _MoonColor, _HaloColor, _CloudColor;
                float4 _MoonDirection;
                half _MoonSize, _HaloFalloff, _CloudAmount, _Stars, _Seed;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; };
            struct Varyings { float4 positionCS : SV_POSITION; float3 direction : TEXCOORD0; };

            Varyings vert(Attributes v)
            {
                Varyings o;
                o.positionCS = TransformObjectToHClip(v.positionOS.xyz);
                o.direction = v.positionOS.xyz;
                return o;
            }

            half4 frag(Varyings i) : SV_Target
            {
                float3 d = normalize(i.direction);
                float h = d.y;
                half3 sky = lerp(_Horizon.rgb, _Zenith.rgb, smoothstep(0.0, 0.55, h));
                sky = lerp(_Ground.rgb, sky, smoothstep(-0.08, 0.02, h));
                float3 m = normalize(_MoonDirection.xyz);
                float cosAngle = dot(d, m);
                float angle = acos(clamp(cosAngle, -1, 1));
                float disc = 1 - smoothstep(_MoonSize * 0.96, _MoonSize, angle);
                // Soft lunar maria on the disc.
                float2 mp = float2(dot(d, normalize(cross(m, float3(0, 1, 0)))), dot(d, float3(0, 1, 0))) / _MoonSize;
                float maria = SeriesFbm(mp * 1.6 + 4.0, _Seed) * 0.35;
                half3 moon = _MoonColor.rgb * (1 - maria) * disc;
                half3 halo = _HaloColor.rgb * (pow(saturate(cosAngle), _HaloFalloff * 40) * 1.6 + pow(saturate(cosAngle), _HaloFalloff) * 0.35);
                // Long horizontal cloud bands lit from the moon side.
                float2 cp = float2(atan2(d.x, d.z) * 1.4, h * 7.0);
                float cloud = smoothstep(0.45, 0.85, SeriesFbm(cp * float2(1.0, 2.6) + float2(_SeriesTime * 0.004, 0), _Seed + 9));
                cloud *= _CloudAmount * smoothstep(-0.02, 0.15, h) * (1 - smoothstep(0.45, 0.8, h));
                half3 cloudColor = _CloudColor.rgb + _HaloColor.rgb * pow(saturate(cosAngle), 6) * 1.5;
                float3 cell = floor(d * 380);
                float star = step(0.9965, SeriesHash(cell.xy + cell.z * 7.1, _Seed)) * smoothstep(0.05, 0.4, h);
                half3 color = sky + halo + star * _Stars * 0.6;
                color = lerp(color, cloudColor, cloud);
                color += moon * (1 - cloud * 0.85);
                return half4(color, 1);
            }
            ENDHLSL
        }
    }
}
