// Soft additive particles for embers, sparks and dust motes (uses particle vertex colour).
Shader "Vikram/Series/Particle Additive"
{
    Properties
    {
        _Softness ("Softness", Range(0.5, 6)) = 2.2
        _Intensity ("Intensity", Float) = 1
        _SoftDepth ("Soft Depth (m)", Float) = 0.3
    }
    SubShader
    {
        Tags { "RenderType" = "Transparent" "Queue" = "Transparent+2" "RenderPipeline" = "UniversalPipeline" "IgnoreProjector" = "True" }
        Blend SrcAlpha One
        ZWrite Off
        Cull Off
        Pass
        {
            Name "SeriesParticle"
            HLSLPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/Core.hlsl"
            #include "Packages/com.unity.render-pipelines.universal/ShaderLibrary/DeclareDepthTexture.hlsl"

            CBUFFER_START(UnityPerMaterial)
                half _Softness;
                half _Intensity;
                float _SoftDepth;
            CBUFFER_END

            struct Attributes { float4 positionOS : POSITION; float2 uv : TEXCOORD0; half4 color : COLOR; };
            struct Varyings { float4 positionCS : SV_POSITION; float2 uv : TEXCOORD0; half4 color : COLOR; float4 screen : TEXCOORD1; float eyeDepth : TEXCOORD2; };

            Varyings vert(Attributes v)
            {
                Varyings o;
                VertexPositionInputs p = GetVertexPositionInputs(v.positionOS.xyz);
                o.positionCS = p.positionCS;
                o.uv = v.uv;
                o.color = v.color;
                o.screen = ComputeScreenPos(p.positionCS);
                o.eyeDepth = -p.positionVS.z;
                return o;
            }

            half4 frag(Varyings i) : SV_Target
            {
                float r = length(i.uv * 2 - 1);
                float shape = pow(saturate(1 - r), _Softness);
                float scene = LinearEyeDepth(SampleSceneDepth(i.screen.xy / i.screen.w), _ZBufferParams);
                float soft = saturate((scene - i.eyeDepth) / max(_SoftDepth, 0.001));
                return half4(i.color.rgb * _Intensity, i.color.a * shape * soft);
            }
            ENDHLSL
        }
    }
}
