using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using Vikram.Series;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    /// <summary>Shared building blocks for the series title, card and credit scenes.</summary>
    public static class SeriesBuildKit
    {
        public const string Root = "Assets/Series";
        public const string Materials = Root + "/Materials";
        public const string PolyHaven = "Assets/Art/Shared/Textures/PolyHaven";
        public const float ReferenceHeight = 1080f;
        public const float OverlayDistance = 1.2f;

        // ------------------------------------------------------------ importers

        public static void ConfigureImporters(string episode)
        {
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            foreach (string folder in new[] { Root + "/Text", Root + "/Episodes/" + episode + "/Text", Root + "/Brand", Root + "/Textures" })
                if (AssetDatabase.IsValidFolder(folder))
                    foreach (string path in Find("t:Texture2D", folder))
                        ConfigureTexture(path, text: true, linear: false, normal: false);
            foreach (string path in Find("t:Texture2D", Root + "/Intro/Textures"))
                ConfigureTexture(path, text: false, linear: false, normal: false, coverage: true);
            foreach (string path in Find("t:Texture2D", PolyHaven))
                ConfigureTexture(path, text: false, linear: path.Contains("_mask_"), normal: path.Contains("_nor_gl_"));
            foreach (string path in Find("t:Model", Root))
            {
                var importer = (ModelImporter)AssetImporter.GetAtPath(path);
                bool changed = importer.animationType != ModelImporterAnimationType.None || importer.importAnimation ||
                               importer.importTangents != ModelImporterTangents.CalculateMikk || importer.meshCompression != ModelImporterMeshCompression.Off;
                if (!changed) continue;
                importer.animationType = ModelImporterAnimationType.None;
                importer.importAnimation = false;
                importer.importNormals = ModelImporterNormals.Import;
                importer.importTangents = ModelImporterTangents.CalculateMikk;
                importer.meshCompression = ModelImporterMeshCompression.Off;
                importer.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
                importer.SaveAndReimport();
            }
        }

        private static IEnumerable<string> Find(string filter, string folder) =>
            AssetDatabase.IsValidFolder(folder) ? AssetDatabase.FindAssets(filter, new[] { folder }).Select(AssetDatabase.GUIDToAssetPath).Distinct().ToArray() : Array.Empty<string>();

        private static void ConfigureTexture(string path, bool text, bool linear, bool normal, bool coverage = false)
        {
            if (AssetImporter.GetAtPath(path) is not TextureImporter t) return;
            bool dirty = false;
            void Set<T>(T current, T wanted, Action<T> apply) { if (!EqualityComparer<T>.Default.Equals(current, wanted)) { apply(wanted); dirty = true; } }
            Set(t.textureType, normal ? TextureImporterType.NormalMap : TextureImporterType.Default, v => t.textureType = v);
            Set(t.sRGBTexture, !linear && !normal, v => t.sRGBTexture = v);
            Set(t.mipmapEnabled, true, v => t.mipmapEnabled = v);
            Set(t.anisoLevel, 8, v => t.anisoLevel = v);
            Set(t.filterMode, FilterMode.Trilinear, v => t.filterMode = v);
            if (text)
            {
                Set(t.alphaIsTransparency, true, v => t.alphaIsTransparency = v);
                Set(t.wrapMode, TextureWrapMode.Clamp, v => t.wrapMode = v);
                Set(t.textureCompression, TextureImporterCompression.Uncompressed, v => t.textureCompression = v);
                Set(t.npotScale, TextureImporterNPOTScale.None, v => t.npotScale = v);
                Set(t.maxTextureSize, 4096, v => t.maxTextureSize = v);
            }
            if (coverage)
            {
                Set(t.alphaIsTransparency, true, v => t.alphaIsTransparency = v);
                Set(t.mipMapsPreserveCoverage, true, v => t.mipMapsPreserveCoverage = v);
                Set(t.alphaTestReferenceValue, .42f, v => t.alphaTestReferenceValue = v);
            }
            if (dirty) t.SaveAndReimport();
        }

        // ------------------------------------------------------------ materials

        public static Material Save(Material material, string name, string sub = null)
        {
            string folder = sub == null ? Materials : Materials + "/" + sub;
            ProjectSetup.EnsureFolder(folder);
            string path = $"{folder}/{Sanitize(name)}.mat";
            var existing = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (existing == null)
            {
                AssetDatabase.CreateAsset(material, path);
                return material;
            }
            existing.shader = material.shader;
            existing.CopyPropertiesFromMaterial(material);
            existing.shaderKeywords = material.shaderKeywords;
            existing.renderQueue = material.renderQueue;
            EditorUtility.SetDirty(existing);
            return existing;
        }

        public static string Sanitize(string name) => Regex.Replace(name, @"[^\w\-]+", "_").Trim('_');

        public static Texture2D PolyTex(string id, string kind) =>
            AssetDatabase.LoadAssetAtPath<Texture2D>($"{PolyHaven}/{id}/{id}_{kind}_2k.{(kind == "mask" ? "png" : "jpg")}");

        public static Material Triplanar(string name, string texture, Color tint, float metresPerTile, float smoothness = 1f,
            float metallic = 0f, float variation = .25f, float normalStrength = 1f, Color? emission = null, float grimeHeight = -100f, bool twoSided = false)
        {
            var m = new Material(Shader.Find("Vikram/Series/Triplanar Lit"));
            m.SetTexture("_BaseMap", PolyTex(texture, "diff"));
            m.SetTexture("_BumpMap", PolyTex(texture, "nor_gl"));
            m.SetTexture("_MaskMap", PolyTex(texture, "mask"));
            m.SetColor("_BaseColor", tint);
            m.SetFloat("_Tiling", metresPerTile);
            m.SetFloat("_Smoothness", smoothness);
            m.SetFloat("_Metallic", metallic);
            m.SetFloat("_Variation", variation);
            m.SetFloat("_NormalStrength", normalStrength);
            m.SetColor("_EmissionColor", emission ?? Color.black);
            m.SetFloat("_DirtHeight", grimeHeight);
            m.SetFloat("_Cull", twoSided ? 0f : 2f);
            return Save(m, name);
        }

        public static Material Lit(string name, Color color, float smoothness, float metallic = 0f, Color? emission = null, bool twoSided = false)
        {
            var m = new Material(Shader.Find("Universal Render Pipeline/Lit"));
            m.SetColor("_BaseColor", color);
            m.SetFloat("_Smoothness", smoothness);
            m.SetFloat("_Metallic", metallic);
            if (emission.HasValue)
            {
                m.EnableKeyword("_EMISSION");
                m.SetColor("_EmissionColor", emission.Value);
                m.globalIlluminationFlags = MaterialGlobalIlluminationFlags.None;
            }
            if (twoSided) m.SetFloat("_Cull", 0f);
            return Save(m, name);
        }

        public static Material Cutout(string name, Texture2D texture, Color tint, float cutoff = .42f)
        {
            var m = new Material(Shader.Find("Universal Render Pipeline/Lit"));
            m.SetTexture("_BaseMap", texture);
            m.SetColor("_BaseColor", tint);
            m.SetFloat("_Smoothness", .18f);
            m.SetFloat("_AlphaClip", 1f);
            m.SetFloat("_Cutoff", cutoff);
            m.EnableKeyword("_ALPHATEST_ON");
            m.SetFloat("_Cull", 0f);
            m.SetOverrideTag("RenderType", "TransparentCutout");
            m.renderQueue = (int)RenderQueue.AlphaTest;
            return Save(m, name);
        }

        public static Material Glass(string name, Color color, float smoothness = .95f)
        {
            var m = new Material(Shader.Find("Universal Render Pipeline/Lit"));
            m.SetColor("_BaseColor", color);
            m.SetFloat("_Smoothness", smoothness);
            m.SetFloat("_Surface", 1f);
            m.SetFloat("_Blend", 0f);
            m.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha);
            m.SetFloat("_DstBlend", (float)BlendMode.OneMinusSrcAlpha);
            m.SetFloat("_SrcBlendAlpha", (float)BlendMode.One);
            m.SetFloat("_DstBlendAlpha", (float)BlendMode.OneMinusSrcAlpha);
            m.SetFloat("_ZWrite", 0f);
            m.SetOverrideTag("RenderType", "Transparent");
            m.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            m.renderQueue = (int)RenderQueue.Transparent;
            m.SetShaderPassEnabled("DepthOnly", false);
            m.SetShaderPassEnabled("ShadowCaster", false);
            return Save(m, name);
        }

        public static Material Unlit(string name, Color color)
        {
            var m = new Material(Shader.Find("Universal Render Pipeline/Unlit"));
            m.SetColor("_BaseColor", color);
            return Save(m, name);
        }

        public static Material Glow(string name, Color color, float falloff, float flicker = 0f, float core = 0f, float streak = 0f, float seed = 0f)
        {
            var m = new Material(Shader.Find("Vikram/Series/Glow"));
            m.SetColor("_Color", color);
            m.SetFloat("_Falloff", falloff);
            m.SetFloat("_Flicker", flicker);
            m.SetFloat("_Core", core);
            m.SetFloat("_Stretch", streak);
            m.SetFloat("_Seed", seed);
            return Save(m, name);
        }

        public static Material Fog(string name, Color color, float density, Vector2 scale, Vector2 flow, float seed, float softDepth = 2.5f, float contrast = 1.6f)
        {
            var m = new Material(Shader.Find("Vikram/Series/Fog Card"));
            m.SetColor("_Color", color);
            m.SetFloat("_Density", density);
            m.SetVector("_Scale", scale);
            m.SetVector("_Flow", flow);
            m.SetFloat("_Seed", seed);
            m.SetFloat("_SoftDepth", softDepth);
            m.SetFloat("_Contrast", contrast);
            return Save(m, name);
        }

        public static Material Particle(string name, float softness = 2.2f, float intensity = 1f)
        {
            var m = new Material(Shader.Find("Vikram/Series/Particle Additive"));
            m.SetFloat("_Softness", softness);
            m.SetFloat("_Intensity", intensity);
            return Save(m, name);
        }

        public static Material TextMaterial(string name, Texture2D texture, Color color, Color edge, float seed, float sweep = .55f, int queue = 3010)
        {
            var m = new Material(Shader.Find("Vikram/Series/Text Reveal"));
            m.SetTexture("_MainTex", texture);
            m.SetColor("_Color", color);
            m.SetColor("_EdgeColor", edge);
            m.SetFloat("_Seed", seed);
            m.SetFloat("_Sweep", sweep);
            m.SetFloat("_Reveal", 0f);
            m.renderQueue = queue;
            return Save(m, name, "Text");
        }

        // ------------------------------------------------------------ textures made in code

        public static Texture2D SolidTexture(string name, Color color)
        {
            string path = $"{Root}/Textures/{name}.png";
            if (!File.Exists(path))
            {
                ProjectSetup.EnsureFolder(Root + "/Textures");
                var t = new Texture2D(4, 4, TextureFormat.RGBA32, false);
                t.SetPixels(Enumerable.Repeat(color, 16).ToArray());
                File.WriteAllBytes(path, t.EncodeToPNG());
                AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport);
            }
            return AssetDatabase.LoadAssetAtPath<Texture2D>(path);
        }

        /// <summary>Vertical alpha gradient: opaque at the bottom row (v = 0), clear at the top.</summary>
        public static Texture2D GradientTexture(string name)
        {
            string path = $"{Root}/Textures/{name}.png";
            if (!File.Exists(path))
            {
                ProjectSetup.EnsureFolder(Root + "/Textures");
                var t = new Texture2D(4, 256, TextureFormat.RGBA32, false);
                for (int y = 0; y < 256; y++)
                {
                    float a = 1f - Mathf.SmoothStep(0f, 1f, y / 255f);
                    for (int x = 0; x < 4; x++) t.SetPixel(x, y, new Color(1, 1, 1, a));
                }
                File.WriteAllBytes(path, t.EncodeToPNG());
                AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport);
                ConfigureTexture(path, text: true, linear: false, normal: false);
            }
            return AssetDatabase.LoadAssetAtPath<Texture2D>(path);
        }

        // ------------------------------------------------------------ text

        public class TextLibrary
        {
            private readonly Dictionary<string, (string folder, float size)> entries = new();

            public TextLibrary(params string[] folders)
            {
                foreach (string folder in folders)
                {
                    string metrics = Path.Combine(folder, "text_metrics.json");
                    if (!File.Exists(metrics)) throw new FileNotFoundException("Run the text stage first", metrics);
                    string json = File.ReadAllText(metrics);
                    foreach (Match m in Regex.Matches(json, "\"([A-Za-z0-9_]+)\"\\s*:\\s*\\{[^{}]*?\"size\"\\s*:\\s*([0-9.]+)", RegexOptions.Singleline))
                        entries[m.Groups[1].Value] = (folder, float.Parse(m.Groups[2].Value, System.Globalization.CultureInfo.InvariantCulture));
                }
            }

            public bool Has(string id) => entries.ContainsKey(id);

            public (Texture2D texture, float renderSize) Get(string id)
            {
                if (!entries.TryGetValue(id, out var e)) throw new KeyNotFoundException($"Text '{id}' was not rendered.");
                var tex = AssetDatabase.LoadAssetAtPath<Texture2D>($"{e.folder}/{id}.png");
                if (tex == null) throw new FileNotFoundException($"{e.folder}/{id}.png");
                return (tex, e.size);
            }
        }

        public static float PixelToWorld(Camera camera, float distance = OverlayDistance) =>
            2f * distance * Mathf.Tan(camera.fieldOfView * .5f * Mathf.Deg2Rad) / ReferenceHeight;

        /// <summary>Camera-attached text quad. fontPx is the on-screen em size at 1080p; centre is in 1080p pixels from frame centre.</summary>
        public static Renderer Overlay(Camera camera, Transform parent, TextLibrary text, string id, float fontPx, Vector2 centre,
            Color color, Color edge, float seed, string materialPrefix, float sweep = .55f, int queue = 3010, float maxWidthPx = 0f)
        {
            var (texture, renderSize) = text.Get(id);
            float px = PixelToWorld(camera);
            float scale = FitScale(texture, renderSize, fontPx, maxWidthPx);
            var quad = GameObject.CreatePrimitive(PrimitiveType.Quad);
            Object.DestroyImmediate(quad.GetComponent<Collider>());
            quad.name = "Text | " + id;
            quad.transform.SetParent(parent, false);
            quad.transform.localPosition = new Vector3(centre.x * px, centre.y * px, parent == camera.transform ? OverlayDistance : 0f);
            quad.transform.localRotation = Quaternion.identity;
            quad.transform.localScale = new Vector3(texture.width * scale * px, texture.height * scale * px, 1f);
            var r = quad.GetComponent<MeshRenderer>();
            r.sharedMaterial = TextMaterial($"{materialPrefix}_{id}", texture, color, edge, seed, sweep, queue);
            r.shadowCastingMode = ShadowCastingMode.Off;
            r.receiveShadows = false;
            return r;
        }

        public static float OverlayHeightPx(TextLibrary text, string id, float fontPx, float maxWidthPx = 0f)
        {
            var (texture, renderSize) = text.Get(id);
            return texture.height * FitScale(texture, renderSize, fontPx, maxWidthPx);
        }

        private static float FitScale(Texture2D texture, float renderSize, float fontPx, float maxWidthPx)
        {
            float scale = fontPx / renderSize;
            if (maxWidthPx > 0f && texture.width * scale > maxWidthPx) scale = maxWidthPx / texture.width;
            return scale;
        }

        public static Renderer ScreenQuad(Camera camera, string name, Material material, float distance, float scaleMargin = 1.3f)
        {
            var quad = GameObject.CreatePrimitive(PrimitiveType.Quad);
            Object.DestroyImmediate(quad.GetComponent<Collider>());
            quad.name = name;
            quad.transform.SetParent(camera.transform, false);
            float h = 2f * distance * Mathf.Tan(camera.fieldOfView * .5f * Mathf.Deg2Rad) * scaleMargin;
            quad.transform.localPosition = new Vector3(0, 0, distance);
            quad.transform.localScale = new Vector3(h * 16f / 9f, h, 1f);
            var r = quad.GetComponent<MeshRenderer>();
            r.sharedMaterial = material;
            r.shadowCastingMode = ShadowCastingMode.Off;
            r.receiveShadows = false;
            return r;
        }

        // ------------------------------------------------------------ scene pieces

        public static Camera ShotCamera(Transform parent, float fov, bool skybox)
        {
            var go = new GameObject("Shot Camera");
            go.transform.SetParent(parent, false);
            go.tag = "MainCamera";
            var camera = go.AddComponent<Camera>();
            camera.fieldOfView = fov;
            camera.nearClipPlane = .05f;
            camera.farClipPlane = 500f;
            camera.clearFlags = skybox ? CameraClearFlags.Skybox : CameraClearFlags.SolidColor;
            camera.backgroundColor = Color.black;
            camera.allowHDR = true;
            camera.allowMSAA = true;
            var data = camera.GetUniversalAdditionalCameraData();
            data.renderPostProcessing = true;
            data.antialiasing = AntialiasingMode.SubpixelMorphologicalAntiAliasing;
            data.antialiasingQuality = AntialiasingQuality.High;
            data.renderShadows = true;
            data.requiresDepthOption = CameraOverrideOption.On;
            data.requiresColorOption = CameraOverrideOption.On;
            data.stopNaN = true;
            data.dithering = true;
            go.AddComponent<AudioListener>();
            return camera;
        }

        public static Light MakeLight(string name, Transform parent, LightType type, Color color, float intensity, Vector3 position,
            Quaternion rotation, float range = 10f, float spotAngle = 40f, LightShadows shadows = LightShadows.Soft)
        {
            var go = new GameObject(name);
            go.transform.SetParent(parent, false);
            go.transform.SetPositionAndRotation(position, rotation);
            var light = go.AddComponent<Light>();
            light.type = type;
            light.color = color;
            light.intensity = intensity;
            light.range = range;
            light.spotAngle = spotAngle;
            light.innerSpotAngle = spotAngle * .55f;
            light.shadows = shadows;
            light.shadowStrength = .92f;
            light.shadowBias = .02f;
            light.shadowNormalBias = .25f;
            if (shadows != LightShadows.None) light.shadowResolution = LightShadowResolution.VeryHigh;
            return light;
        }

        public static Renderer Card(string name, Transform parent, Material material, Vector3 position, Quaternion rotation, Vector2 size)
        {
            var quad = GameObject.CreatePrimitive(PrimitiveType.Quad);
            Object.DestroyImmediate(quad.GetComponent<Collider>());
            quad.name = name;
            quad.transform.SetParent(parent, false);
            quad.transform.SetPositionAndRotation(position, rotation);
            quad.transform.localScale = new Vector3(size.x, size.y, 1f);
            var r = quad.GetComponent<MeshRenderer>();
            r.sharedMaterial = material;
            r.shadowCastingMode = ShadowCastingMode.Off;
            r.receiveShadows = false;
            return r;
        }

        /// <summary>Card whose visible face looks back at <paramref name="eye"/>.</summary>
        public static Quaternion Facing(Vector3 position, Vector3 eye, bool upright = true)
        {
            Vector3 away = position - eye;
            if (upright) away.y = 0f;
            return Quaternion.LookRotation(away.normalized, Vector3.up);
        }

        public static ParticleSystem Particles(string name, Transform parent, Vector3 position, Material material, int seed,
            Vector3 box, Color colorA, Color colorB, float rate, Vector2 lifetime, Vector2 speed, Vector2 size,
            float gravity = -.05f, float noise = .35f, int burst = 0, bool stretched = false, float drag = 0f, Vector3? direction = null, float coneAngle = 25f)
        {
            var go = new GameObject("FX | " + name);
            go.transform.SetParent(parent, false);
            go.transform.position = position;
            if (direction.HasValue) go.transform.rotation = Quaternion.LookRotation(direction.Value);
            var ps = go.AddComponent<ParticleSystem>();
            ps.Stop(true, ParticleSystemStopBehavior.StopEmittingAndClear);
            ps.useAutoRandomSeed = false;
            ps.randomSeed = (uint)seed;
            var main = ps.main;
            main.playOnAwake = false;
            main.duration = 60f;
            main.loop = burst == 0;
            main.startLifetime = new ParticleSystem.MinMaxCurve(lifetime.x, lifetime.y);
            main.startSpeed = new ParticleSystem.MinMaxCurve(speed.x, speed.y);
            main.startSize = new ParticleSystem.MinMaxCurve(size.x, size.y);
            main.startColor = new ParticleSystem.MinMaxGradient(colorA, colorB);
            main.gravityModifier = gravity;
            main.simulationSpace = ParticleSystemSimulationSpace.World;
            main.maxParticles = 4000;
            main.scalingMode = ParticleSystemScalingMode.Hierarchy;
            var emission = ps.emission;
            emission.rateOverTime = burst > 0 ? 0f : rate;
            if (burst > 0) emission.SetBursts(new[] { new ParticleSystem.Burst(0f, (short)burst) });
            var shape = ps.shape;
            shape.enabled = true;
            if (direction.HasValue)
            {
                shape.shapeType = ParticleSystemShapeType.Cone;
                shape.angle = coneAngle;
                shape.radius = Mathf.Max(box.x, .01f);
            }
            else
            {
                shape.shapeType = ParticleSystemShapeType.Box;
                shape.scale = box;
            }
            if (noise > 0f)
            {
                var n = ps.noise;
                n.enabled = true;
                n.strength = noise;
                n.frequency = .6f;
                n.scrollSpeed = .35f;
                n.octaveCount = 2;
            }
            if (drag > 0f)
            {
                var limit = ps.limitVelocityOverLifetime;
                limit.enabled = true;
                limit.drag = drag;
                limit.multiplyDragByParticleSize = false;
            }
            var colour = ps.colorOverLifetime;
            colour.enabled = true;
            var gradient = new Gradient();
            gradient.SetKeys(new[] { new GradientColorKey(Color.white, 0f), new GradientColorKey(new Color(1f, .55f, .35f), 1f) },
                new[] { new GradientAlphaKey(0f, 0f), new GradientAlphaKey(1f, .12f), new GradientAlphaKey(.8f, .6f), new GradientAlphaKey(0f, 1f) });
            colour.color = gradient;
            var sizeOverLife = ps.sizeOverLifetime;
            sizeOverLife.enabled = true;
            sizeOverLife.size = new ParticleSystem.MinMaxCurve(1f, AnimationCurve.EaseInOut(0f, 1f, 1f, .25f));
            var renderer = go.GetComponent<ParticleSystemRenderer>();
            renderer.sharedMaterial = material;
            renderer.renderMode = stretched ? ParticleSystemRenderMode.Stretch : ParticleSystemRenderMode.Billboard;
            if (stretched)
            {
                renderer.velocityScale = .045f;
                renderer.lengthScale = 1.2f;
            }
            renderer.shadowCastingMode = ShadowCastingMode.Off;
            renderer.receiveShadows = false;
            return ps;
        }

        public static GameObject Instantiate(string path, Transform parent)
        {
            var asset = AssetDatabase.LoadAssetAtPath<GameObject>(path);
            if (asset == null) throw new FileNotFoundException(path);
            var go = (GameObject)PrefabUtility.InstantiatePrefab(asset, parent);
            PrefabUtility.UnpackPrefabInstance(go, PrefabUnpackMode.Completely, InteractionMode.AutomatedAction);
            return go;
        }

        /// <summary>Replace imported material slots by name using the mapping function (null keeps the import).</summary>
        public static void Remap(GameObject root, Func<string, Material> map)
        {
            var cache = new Dictionary<string, Material>();
            foreach (Renderer r in root.GetComponentsInChildren<Renderer>(true))
            {
                Material[] mats = r.sharedMaterials;
                for (int i = 0; i < mats.Length; i++)
                {
                    string key = mats[i] == null ? "" : mats[i].name;
                    if (!cache.TryGetValue(key, out Material m))
                        cache[key] = m = map(key.ToLowerInvariant());
                    if (m != null) mats[i] = m;
                }
                r.sharedMaterials = mats;
                r.shadowCastingMode = ShadowCastingMode.On;
            }
        }

        // ------------------------------------------------------------ post-processing

        public static VolumeProfile Profile(string path, Action<VolumeProfile> configure)
        {
            if (AssetDatabase.LoadAssetAtPath<VolumeProfile>(path) != null) AssetDatabase.DeleteAsset(path);
            ProjectSetup.EnsureFolder(Path.GetDirectoryName(path).Replace('\\', '/'));
            var profile = ScriptableObject.CreateInstance<VolumeProfile>();
            AssetDatabase.CreateAsset(profile, path);
            configure(profile);
            foreach (VolumeComponent c in profile.components)
            {
                c.name = c.GetType().Name;
                AssetDatabase.AddObjectToAsset(c, profile);
            }
            EditorUtility.SetDirty(profile);
            return profile;
        }

        public static Volume MakeVolume(string name, Transform parent, VolumeProfile profile, float priority, float weight = 1f)
        {
            var go = new GameObject(name);
            go.transform.SetParent(parent, false);
            var v = go.AddComponent<Volume>();
            v.isGlobal = true;
            v.priority = priority;
            v.weight = weight;
            v.sharedProfile = profile;
            return v;
        }

        public static void FilmLook(VolumeProfile p, float exposure, float contrast, float saturation, Color shadows, Color highlights,
            float bloom, float vignette, float grain, float temperature)
        {
            p.Add<Tonemapping>(true).mode.Override(TonemappingMode.ACES);
            var b = p.Add<Bloom>(true);
            b.intensity.Override(bloom);
            b.threshold.Override(1.05f);
            b.scatter.Override(.72f);
            b.highQualityFiltering.Override(true);
            var c = p.Add<ColorAdjustments>(true);
            c.postExposure.Override(exposure);
            c.contrast.Override(contrast);
            c.saturation.Override(saturation);
            var s = p.Add<SplitToning>(true);
            s.shadows.Override(shadows);
            s.highlights.Override(highlights);
            s.balance.Override(-15f);
            var w = p.Add<WhiteBalance>(true);
            w.temperature.Override(temperature);
            var v = p.Add<Vignette>(true);
            v.intensity.Override(vignette);
            v.smoothness.Override(.42f);
            var g = p.Add<FilmGrain>(true);
            g.type.Override(FilmGrainLookup.Medium3);
            g.intensity.Override(grain);
            g.response.Override(.75f);
            p.Add<ChromaticAberration>(true).intensity.Override(.1f);
        }

        // ------------------------------------------------------------ keys

        public static PoseKey Key(float time, Vector3 position, Vector3 euler, float scale, SeriesEase ease = SeriesEase.Smooth) =>
            new() { time = time, position = position, euler = euler, scale = Vector3.one * scale, ease = ease };

        /// <summary>Key relative to the transform's imported pose: offset position and rotation, multiplied scale.</summary>
        public static PoseKey Rel(float time, Transform t, Vector3 offset, Vector3 eulerOffset, float scale, SeriesEase ease = SeriesEase.Smooth) =>
            new() { time = time, position = t.localPosition + offset, euler = (t.localRotation * Quaternion.Euler(eulerOffset)).eulerAngles,
                    scale = t.localScale * scale, ease = ease };

        public static FloatKey F(float time, float value, SeriesEase ease = SeriesEase.Smooth) => new(time, value, ease);

        public static FloatTrack Reveal(string name, Renderer r, float revealIn, float inDuration, float burnOut, float outDuration)
        {
            var keys = new List<FloatKey> { F(0, 0), F(revealIn, 0, SeriesEase.Hold), F(revealIn + inDuration, 1, SeriesEase.OutCubic) };
            if (burnOut > 0f) keys.AddRange(new[] { F(burnOut, 1, SeriesEase.Hold), F(burnOut + outDuration, 0, SeriesEase.InCubic) });
            return new FloatTrack { name = name, kind = FloatTarget.MaterialFloat, renderers = new[] { r }, property = "_Reveal", keys = keys.ToArray() };
        }

        public static string Arg(string name, string fallback)
        {
            string[] args = Environment.GetCommandLineArgs();
            int i = Array.IndexOf(args, name);
            return i >= 0 && i + 1 < args.Length ? args[i + 1] : fallback;
        }
    }
}
