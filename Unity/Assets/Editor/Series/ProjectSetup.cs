using System;
using System.Linq;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// One-time project baseline for production rendering: URP with HDR, MSAA, high-quality soft shadows,
    /// SSAO, depth and opaque textures, HDR colour grading and Linear colour space.
    /// Batch: Unity.exe -batchmode -projectPath Unity -executeMethod Vikram.Editor.Series.ProjectSetup.Run -quit
    /// </summary>
    public static class ProjectSetup
    {
        public const string RenderFolder = "Assets/Settings/Render";
        public const string PipelinePath = RenderFolder + "/VB_URP.asset";
        public const string RendererPath = RenderFolder + "/VB_Renderer.asset";

        [MenuItem("Tools/Vikram/Series/Apply Production Render Settings")]
        public static void Run()
        {
            EnsureFolder(RenderFolder);
            var renderer = AssetDatabase.LoadAssetAtPath<UniversalRendererData>(RendererPath);
            if (renderer == null)
            {
                renderer = ScriptableObject.CreateInstance<UniversalRendererData>();
                AssetDatabase.CreateAsset(renderer, RendererPath);
            }
            if (renderer.postProcessData == null)
                renderer.postProcessData = AssetDatabase.LoadAssetAtPath<PostProcessData>(
                    "Packages/com.unity.render-pipelines.universal/Runtime/Data/PostProcessData.asset");
            ConfigureRenderer(renderer);

            var pipeline = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(PipelinePath);
            if (pipeline == null)
            {
                pipeline = UniversalRenderPipelineAsset.Create(renderer);
                AssetDatabase.CreateAsset(pipeline, PipelinePath);
            }
            ConfigurePipeline(pipeline);

            GraphicsSettings.defaultRenderPipeline = pipeline;
            int current = QualitySettings.GetQualityLevel();
            for (int level = 0; level < QualitySettings.names.Length; level++)
            {
                QualitySettings.SetQualityLevel(level, false);
                QualitySettings.renderPipeline = pipeline;
                QualitySettings.antiAliasing = 0; // MSAA is owned by the URP asset
                QualitySettings.anisotropicFiltering = AnisotropicFiltering.ForceEnable;
                QualitySettings.lodBias = 2f;
                QualitySettings.skinWeights = SkinWeights.FourBones;
                QualitySettings.globalTextureMipmapLimit = 0;
            }
            QualitySettings.SetQualityLevel(QualitySettings.names.Length - 1, true);
            if (current < 0) Debug.Log("No previous quality level.");

            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.SetGraphicsAPIs(BuildTarget.StandaloneWindows64,
                new[] { GraphicsDeviceType.Direct3D11, GraphicsDeviceType.Direct3D12 });

            EditorUtility.SetDirty(renderer);
            EditorUtility.SetDirty(pipeline);
            AssetDatabase.SaveAssets();
            Debug.Log($"VIKRAM SETUP READY pipeline={AssetDatabase.GetAssetPath(GraphicsSettings.defaultRenderPipeline)} " +
                      $"colorSpace={PlayerSettings.colorSpace} features={string.Join(",", renderer.rendererFeatures.Select(f => f.name))}");
        }

        private static void ConfigurePipeline(UniversalRenderPipelineAsset pipeline)
        {
            var so = new SerializedObject(pipeline);
            Set(so, "m_SupportsHDR", true);
            Set(so, "m_HDRColorBufferPrecision", 1);      // 64-bit
            Set(so, "m_MSAA", 4);
            Set(so, "m_RenderScale", 1f);
            Set(so, "m_RequireDepthTexture", true);
            Set(so, "m_RequireOpaqueTexture", true);
            Set(so, "m_MainLightRenderingMode", 1);       // per pixel
            Set(so, "m_MainLightShadowsSupported", true);
            Set(so, "m_MainLightShadowmapResolution", 4096);
            Set(so, "m_AdditionalLightsRenderingMode", 1); // per pixel
            Set(so, "m_AdditionalLightsPerObjectLimit", 8);
            Set(so, "m_AdditionalLightShadowsSupported", true);
            Set(so, "m_AdditionalLightsShadowmapResolution", 4096);
            Set(so, "m_ShadowDistance", 60f);
            Set(so, "m_ShadowCascadeCount", 4);
            Set(so, "m_SoftShadowsSupported", true);
            Set(so, "m_SoftShadowQuality", 3);            // high
            Set(so, "m_SupportsLightLayers", true);
            Set(so, "m_ColorGradingMode", 1);             // HDR grading
            Set(so, "m_ColorGradingLutSize", 64);
            Set(so, "m_UseFastSRGBLinearConversion", false);
            Set(so, "m_SupportsDynamicBatching", false);
            so.ApplyModifiedPropertiesWithoutUndo();
        }

        private static void ConfigureRenderer(UniversalRendererData renderer)
        {
            var so = new SerializedObject(renderer);
            Set(so, "m_RenderingMode", 0);            // forward
            Set(so, "m_DepthPrimingMode", 0);
            Set(so, "m_CopyDepthMode", 0);
            so.ApplyModifiedPropertiesWithoutUndo();

            Type ssaoType = typeof(UniversalRendererData).Assembly.GetType("UnityEngine.Rendering.Universal.ScreenSpaceAmbientOcclusion");
            if (ssaoType != null && renderer.rendererFeatures.All(f => f == null || f.GetType() != ssaoType))
            {
                var feature = (ScriptableRendererFeature)ScriptableObject.CreateInstance(ssaoType);
                feature.name = "SSAO";
                AddFeature(renderer, feature);
            }
            foreach (var feature in renderer.rendererFeatures.Where(f => f != null && f.GetType() == ssaoType))
            {
                var fso = new SerializedObject(feature);
                Set(fso, "m_Settings.Intensity", .6f);    // stronger turns the cloth under a bent arm black
                Set(fso, "m_Settings.Radius", .25f);
                Set(fso, "m_Settings.DirectLightingStrength", .35f);
                Set(fso, "m_Settings.Downsample", false);
                Set(fso, "m_Settings.AfterOpaque", false);
                Set(fso, "m_Settings.Source", 0);       // depth: the visible surface
                Set(fso, "m_Settings.NormalSamples", 2); // high
                Set(fso, "m_Settings.Samples", 0);       // high
                Set(fso, "m_Settings.BlurQuality", 0);   // high
                Set(fso, "m_Settings.Falloff", 60f);
                fso.ApplyModifiedPropertiesWithoutUndo();
            }
        }

        public static void AddFeature(ScriptableRendererData renderer, ScriptableRendererFeature feature)
        {
            AssetDatabase.AddObjectToAsset(feature, renderer);
            AssetDatabase.TryGetGUIDAndLocalFileIdentifier(feature, out _, out long localId);
            var so = new SerializedObject(renderer);
            var features = so.FindProperty("m_RendererFeatures");
            var map = so.FindProperty("m_RendererFeatureMap");
            features.arraySize++;
            features.GetArrayElementAtIndex(features.arraySize - 1).objectReferenceValue = feature;
            map.arraySize++;
            map.GetArrayElementAtIndex(map.arraySize - 1).longValue = localId;
            so.ApplyModifiedPropertiesWithoutUndo();
            EditorUtility.SetDirty(renderer);
        }

        private static void Set(SerializedObject so, string name, object value)
        {
            SerializedProperty property = so.FindProperty(name);
            if (property == null)
            {
                Debug.LogWarning($"VIKRAM SETUP: {so.targetObject.GetType().Name} has no serialized '{name}'.");
                return;
            }
            switch (value)
            {
                case bool b: property.boolValue = b; break;
                case float f: property.floatValue = f; break;
                case int i: property.intValue = i; break; // enums take their underlying value
                default: throw new ArgumentException(name);
            }
        }

        public static void EnsureFolder(string path)
        {
            string[] parts = path.Split('/');
            string current = parts[0];
            for (int i = 1; i < parts.Length; i++)
            {
                string next = current + "/" + parts[i];
                if (!AssetDatabase.IsValidFolder(next))
                    AssetDatabase.CreateFolder(current, parts[i]);
                current = next;
            }
        }
    }
}
