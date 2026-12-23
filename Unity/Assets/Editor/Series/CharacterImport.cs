using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// Imports a cast member exported by Blender/tools (MPFB body, mixamo rig, face units FX_*, Hindi visemes VIS_*)
    /// and builds its URP materials from the <c>&lt;Name&gt;_Materials.json</c> manifest written next to the FBX.
    /// Batch: <c>-executeMethod Vikram.Editor.Series.CharacterImport.ImportAndCheck -vikramCharacter Vikram</c>.
    /// </summary>
    public static class CharacterImport
    {
        public const string CharactersRoot = "Assets/Art/Characters";

        [Serializable] private class Manifest { public string character; public string fbx; public MaterialSpec[] materials; public string[] hidden; }

        [Serializable]
        private class MaterialSpec
        {
            public string name;
            public string albedo;
            public float[] color;
            public float smoothness;
            public float metallic;
            public float alphaClip;
            public bool twoSided;
            public string metalSmooth;
            public string normal;
            public string detail;     // thread detail shared by the cast: _Shared/Textures/<detail>_Detail(.png, _N.png)
            public float[] tiling;
            public float detailScale = 1f;   // how strongly the threads show, 0..1
            public string kind;       // skin, hair, cloth, leather, metal or empty (plain Lit)
        }

        private const string SharedTextures = CharactersRoot + "/_Shared/Textures";

        [MenuItem("Vikram/Characters/Import Vikram")]
        public static void ImportVikram() => Import("Vikram");

        [MenuItem("Vikram/Characters/Import Betal")]
        public static void ImportBetal() => Import("Betal");

        [MenuItem("Vikram/Characters/Import Gopal")]
        public static void ImportGopal() => Import("Gopal");

        public static void ImportAndCheck()
        {
            // Several names, separated by commas, share one start of the editor; one that fails does not stop the others.
            var failed = new System.Collections.Generic.List<string>();
            foreach (string character in SeriesBuildKit.Arg("-vikramCharacter", "Vikram").Split(','))
            {
                try
                {
                    RenderCheck(character, Import(character));
                    Debug.Log($"[CharacterImport] {character} ready");
                }
                catch (Exception e)
                {
                    Debug.LogException(e);
                    failed.Add(character);
                }
            }
            if (failed.Count > 0) throw new InvalidOperationException("Import failed: " + string.Join(", ", failed));
        }

        private static string RepoRoot => Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));

        public static GameObject Import(string character)
        {
            string folder = $"{CharactersRoot}/{character}";
            string manifestPath = Path.Combine(RepoRoot, "Unity", folder, $"{character}_Materials.json");
            if (!File.Exists(manifestPath)) throw new FileNotFoundException("Material manifest missing", manifestPath);
            var manifest = JsonUtility.FromJson<Manifest>(File.ReadAllText(manifestPath, Encoding.UTF8));
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);

            // Textures: colour maps sRGB, the metallic/smoothness map linear, cut-out cards keep their alpha.
            foreach (MaterialSpec spec in manifest.materials)
            {
                if (!string.IsNullOrEmpty(spec.albedo)) ConfigureTexture($"{folder}/Textures/{spec.albedo}", true, spec.alphaClip > 0f);
                if (!string.IsNullOrEmpty(spec.metalSmooth)) ConfigureTexture($"{folder}/Textures/{spec.metalSmooth}", false, false);
                if (!string.IsNullOrEmpty(spec.normal)) ConfigureTexture($"{folder}/Textures/{spec.normal}", false, false, true);
                if (!string.IsNullOrEmpty(spec.detail))
                {
                    ConfigureTexture($"{SharedTextures}/{spec.detail}_Detail.png", false, false);
                    ConfigureTexture($"{SharedTextures}/{spec.detail}_Detail_N.png", false, false, true);
                }
            }

            string materialFolder = $"{folder}/Materials";
            ProjectSetup.EnsureFolder(materialFolder);
            var materials = new Dictionary<string, Material>();
            foreach (MaterialSpec spec in manifest.materials) materials[spec.name] = BuildMaterial(folder, materialFolder, spec);

            string fbxPath = $"{folder}/{manifest.fbx}";
            var importer = (ModelImporter)AssetImporter.GetAtPath(fbxPath) ?? throw new InvalidOperationException($"No model at {fbxPath}");
            importer.globalScale = 1f;
            importer.useFileScale = true;
            importer.importBlendShapes = true;
            importer.importNormals = ModelImporterNormals.Import;
            importer.importBlendShapeNormals = ModelImporterNormals.Calculate;
            importer.importTangents = ModelImporterTangents.CalculateMikk;
            importer.importCameras = false;
            importer.importLights = false;
            importer.importAnimation = false;
            importer.animationType = ModelImporterAnimationType.Human;
            importer.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
            importer.optimizeGameObjects = false;
            importer.materialImportMode = ModelImporterMaterialImportMode.ImportViaMaterialDescription;
            importer.materialLocation = ModelImporterMaterialLocation.InPrefab;
            foreach (var pair in materials)
                importer.AddRemap(new AssetImporter.SourceAssetIdentifier(typeof(Material), pair.Key), pair.Value);
            importer.SaveAndReimport();

            var avatar = AssetDatabase.LoadAllAssetsAtPath(fbxPath).OfType<Avatar>().FirstOrDefault();
            bool human = avatar != null && avatar.isValid && avatar.isHuman;
            if (!human)
            {
                Debug.LogWarning($"VIKRAM CHARACTER {character}: humanoid avatar invalid, importing as Generic");
                importer.animationType = ModelImporterAnimationType.Generic;
                importer.SaveAndReimport();
            }

            var model = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath);
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(model);
            instance.name = character;
            foreach (var smr in instance.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                smr.updateWhenOffscreen = true;  // face shapes and the skirt stay culled correctly in close-ups
                smr.skinnedMotionVectors = true;
            }
            // Story-state pieces (Betal's ankle wrap) start switched off; scenes turn them on.
            var hidden = new HashSet<string>(manifest.hidden ?? Array.Empty<string>());
            foreach (Transform child in instance.GetComponentsInChildren<Transform>(true))
                if (hidden.Contains(child.name)) child.gameObject.SetActive(false);
            string prefabPath = $"{folder}/{character}.prefab";
            GameObject prefab = PrefabUtility.SaveAsPrefabAsset(instance, prefabPath);
            Object.DestroyImmediate(instance);

            WriteReport(character, fbxPath, prefab, human, materials);
            return prefab;
        }

        private static void ConfigureTexture(string path, bool srgb, bool alpha, bool normal = false)
        {
            if (AssetImporter.GetAtPath(path) is not TextureImporter ti)
            {
                Debug.LogWarning($"VIKRAM CHARACTER missing texture {path}");
                return;
            }
            TextureImporterType type = normal ? TextureImporterType.NormalMap : TextureImporterType.Default;
            if (ti.textureType == type && ti.sRGBTexture == srgb && ti.alphaIsTransparency == alpha && ti.anisoLevel == 4
                && ti.textureCompression == TextureImporterCompression.CompressedHQ) return;  // already set, nothing to reimport
            ti.textureType = type;
            ti.sRGBTexture = srgb;
            ti.alphaSource = alpha || !srgb ? TextureImporterAlphaSource.FromInput : TextureImporterAlphaSource.None;
            ti.alphaIsTransparency = alpha;
            ti.mipmapEnabled = true;
            ti.anisoLevel = 4;
            ti.maxTextureSize = 2048;
            ti.textureCompression = TextureImporterCompression.CompressedHQ;
            ti.SaveAndReimport();
        }

        private static Material BuildMaterial(string folder, string materialFolder, MaterialSpec spec)
        {
            string shader = spec.kind == "skin" ? "Vikram/Series/Skin" : spec.kind == "hair" ? "Vikram/Series/Hair" : "Universal Render Pipeline/Lit";
            var m = new Material(Shader.Find(shader) ?? throw new InvalidOperationException($"Shader {shader} missing")) { name = spec.name };
            Color color = spec.color is { Length: >= 3 } ? new Color(spec.color[0], spec.color[1], spec.color[2]) : Color.white;
            if (!string.IsNullOrEmpty(spec.albedo))
            {
                var tex = AssetDatabase.LoadAssetAtPath<Texture2D>($"{folder}/Textures/{spec.albedo}");
                m.SetTexture("_BaseMap", tex);
            }
            m.SetColor("_BaseColor", color);
            m.SetFloat("_Smoothness", spec.smoothness);
            m.SetFloat("_Metallic", spec.metallic);
            if (!string.IsNullOrEmpty(spec.metalSmooth))
            {
                m.SetTexture("_MetallicGlossMap", AssetDatabase.LoadAssetAtPath<Texture2D>($"{folder}/Textures/{spec.metalSmooth}"));
                m.SetFloat("_SmoothnessTextureChannel", 0f);
                m.EnableKeyword("_METALLICSPECGLOSSMAP");
            }
            if (!string.IsNullOrEmpty(spec.normal))
            {
                m.SetTexture("_BumpMap", AssetDatabase.LoadAssetAtPath<Texture2D>($"{folder}/Textures/{spec.normal}"));
                m.EnableKeyword("_NORMALMAP");
            }
            if (!string.IsNullOrEmpty(spec.detail))
            {
                m.SetTexture("_DetailAlbedoMap", AssetDatabase.LoadAssetAtPath<Texture2D>($"{SharedTextures}/{spec.detail}_Detail.png"));
                m.SetTexture("_DetailNormalMap", AssetDatabase.LoadAssetAtPath<Texture2D>($"{SharedTextures}/{spec.detail}_Detail_N.png"));
                if (spec.tiling is { Length: >= 2 }) m.SetTextureScale("_DetailAlbedoMap", new Vector2(spec.tiling[0], spec.tiling[1]));
                m.SetFloat("_DetailAlbedoMapScale", spec.detailScale);
                m.SetFloat("_DetailNormalMapScale", 1.1f * spec.detailScale);
                m.EnableKeyword("_DETAIL_SCALED");
            }
            if (spec.alphaClip > 0f)
            {
                m.SetFloat("_AlphaClip", 1f);
                m.SetFloat("_Cutoff", spec.alphaClip);
                m.EnableKeyword("_ALPHATEST_ON");
                m.SetOverrideTag("RenderType", "TransparentCutout");
                m.renderQueue = (int)RenderQueue.AlphaTest;
            }
            if (spec.twoSided) m.SetFloat("_Cull", 0f);

            string path = $"{materialFolder}/{spec.name}.mat";
            var existing = AssetDatabase.LoadAssetAtPath<Material>(path);
            if (existing == null)
            {
                AssetDatabase.CreateAsset(m, path);
                return m;
            }
            existing.shader = m.shader;
            existing.CopyPropertiesFromMaterial(m);
            existing.shaderKeywords = m.shaderKeywords;
            existing.renderQueue = m.renderQueue;
            existing.SetOverrideTag("RenderType", m.GetTag("RenderType", false));
            EditorUtility.SetDirty(existing);
            Object.DestroyImmediate(m);
            return existing;
        }

        private static void WriteReport(string character, string fbxPath, GameObject prefab, bool human, Dictionary<string, Material> materials)
        {
            var sb = new StringBuilder();
            sb.AppendLine($"{{\n \"character\": \"{character}\",\n \"fbx\": \"{fbxPath}\",\n \"humanoid\": {(human ? "true" : "false")},");
            Bounds bounds = default;
            bool first = true;
            var lines = new List<string>();
            int totalVerts = 0;
            foreach (var smr in prefab.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                Mesh mesh = smr.sharedMesh;
                int vis = 0, fx = 0;
                for (int i = 0; i < mesh.blendShapeCount; i++)
                {
                    string n = mesh.GetBlendShapeName(i);
                    if (n.StartsWith("VIS_")) vis++;
                    else if (n.StartsWith("FX_")) fx++;
                }
                totalVerts += mesh.vertexCount;
                string mats = string.Join(", ", smr.sharedMaterials.Select(x => x ? $"\"{x.name}\"" : "null"));
                lines.Add($"  {{\"name\": \"{smr.name}\", \"verts\": {mesh.vertexCount}, \"bones\": {smr.bones.Length}, \"visemes\": {vis}, \"faceUnits\": {fx}, \"materials\": [{mats}]}}");
                if (first) { bounds = smr.bounds; first = false; } else bounds.Encapsulate(smr.bounds);
            }
            sb.AppendLine($" \"heightM\": {bounds.size.y:F3},\n \"totalVerts\": {totalVerts},\n \"materials\": {materials.Count},\n \"renderers\": [");
            sb.AppendLine(string.Join(",\n", lines));
            sb.AppendLine(" ]\n}");
            string outPath = Path.Combine(RepoRoot, "Renders", $"{character}_MPFB", $"{character}_Unity_Import.json");
            Directory.CreateDirectory(Path.GetDirectoryName(outPath));
            File.WriteAllText(outPath, sb.ToString(), new UTF8Encoding(false));
            Debug.Log($"VIKRAM CHARACTER {character}: humanoid={human}, renderers={lines.Count}, verts={totalVerts}, height={bounds.size.y:F3} m -> {outPath}");
        }

        // ------------------------------------------------------------ review sheet

        /// <summary>Renders the prefab in URP (front, three-quarter, side, back and two face views) into one PNG.</summary>
        public static void RenderCheck(string character, GameObject prefab)
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var root = new GameObject("Review").transform;
            var actor = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            actor.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity);

            var renderers = actor.GetComponentsInChildren<Renderer>();
            Bounds b = renderers[0].bounds;
            foreach (Renderer r in renderers) b.Encapsulate(r.bounds);
            Transform head = actor.GetComponent<Animator>() is { isHuman: true } anim
                ? anim.GetBoneTransform(HumanBodyBones.Head)
                : actor.GetComponentsInChildren<Transform>().FirstOrDefault(t => t.name.EndsWith("Head"));
            var eyes = actor.GetComponentsInChildren<SkinnedMeshRenderer>().FirstOrDefault(r => r.name.Contains("high_poly"));
            Vector3 face = eyes != null ? eyes.bounds.center : head != null ? head.position + Vector3.up * 0.1f : new Vector3(0, b.max.y - 0.25f, 0);
            Vector3 forward = FaceForward(actor, head);

            var floorMat = new Material(Shader.Find("Universal Render Pipeline/Lit"));
            floorMat.SetColor("_BaseColor", new Color(0.075f, 0.07f, 0.065f));
            floorMat.SetFloat("_Smoothness", 0.1f);
            var floor = GameObject.CreatePrimitive(PrimitiveType.Plane);
            floor.transform.SetParent(root);
            floor.transform.localScale = Vector3.one * 2f;
            floor.GetComponent<Renderer>().sharedMaterial = floorMat;

            Quaternion toward = Quaternion.LookRotation(-forward);
            SeriesBuildKit.MakeLight("Key", root, LightType.Directional, new Color(1f, 0.9f, 0.78f), 2.1f, Vector3.zero,
                Quaternion.AngleAxis(-35f, Vector3.up) * toward * Quaternion.Euler(38f, 0, 0));
            SeriesBuildKit.MakeLight("Fill", root, LightType.Directional, new Color(0.62f, 0.7f, 0.9f), 0.45f, Vector3.zero,
                Quaternion.AngleAxis(50f, Vector3.up) * toward * Quaternion.Euler(12f, 0, 0), shadows: LightShadows.None);
            SeriesBuildKit.MakeLight("Rim", root, LightType.Directional, new Color(1f, 0.82f, 0.6f), 1.6f, Vector3.zero,
                Quaternion.AngleAxis(160f, Vector3.up) * toward * Quaternion.Euler(28f, 0, 0), shadows: LightShadows.None);
            RenderSettings.ambientMode = AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(0.32f, 0.34f, 0.4f);
            RenderSettings.ambientEquatorColor = new Color(0.22f, 0.2f, 0.19f);
            RenderSettings.ambientGroundColor = new Color(0.08f, 0.07f, 0.06f);

            var profile = SeriesBuildKit.Profile($"{CharactersRoot}/{character}/Review/{character}_Review_Look.asset", p =>
                SeriesBuildKit.FilmLook(p, 0.65f, 8f, 4f, new Color(0.45f, 0.5f, 0.6f), new Color(0.65f, 0.55f, 0.45f), 0.25f, 0.18f, 0f, 3f));
            SeriesBuildKit.MakeVolume("Review Look", root, profile, 10f);

            Camera cam = SeriesBuildKit.ShotCamera(root, 28f, false);
            cam.backgroundColor = new Color(0.16f, 0.155f, 0.155f);
            float bodyDist = b.size.y * 0.62f / Mathf.Tan(14f * Mathf.Deg2Rad);
            Vector3 mid = new(b.center.x, b.size.y * 0.5f + b.min.y, b.center.z);
            var shots = new List<(Vector3 eye, Vector3 target, float fov, int w, int h)>();
            foreach (float yaw in new[] { 0f, 35f, 90f, 180f })
                shots.Add((mid + Quaternion.AngleAxis(yaw, Vector3.up) * forward * bodyDist, mid, 28f, 560, 1000));
            foreach (float yaw in new[] { 0f, 38f })
                shots.Add((face + Quaternion.AngleAxis(yaw, Vector3.up) * forward * 1.05f + Vector3.up * 0.03f, face + Vector3.up * 0.01f, 27f, 640, 760));

            // Compile every shader variant now and throw away one frame, so the first panel is not a warm-up frame.
            bool async = ShaderUtil.allowAsyncCompilation;
            ShaderUtil.allowAsyncCompilation = false;
            cam.transform.SetPositionAndRotation(shots[0].eye, Quaternion.LookRotation(shots[0].target - shots[0].eye));
            Object.DestroyImmediate(Grab(cam, shots[0].w, shots[0].h));
            Object.DestroyImmediate(Grab(cam, shots[0].w, shots[0].h));

            var tiles = new List<Texture2D>();
            foreach (var shot in shots)
            {
                cam.transform.SetPositionAndRotation(shot.eye, Quaternion.LookRotation(shot.target - shot.eye));
                cam.fieldOfView = shot.fov;
                tiles.Add(Grab(cam, shot.w, shot.h));
            }
            ShaderUtil.allowAsyncCompilation = async;
            int height = tiles.Max(t => t.height);
            int width = tiles.Sum(t => t.width) + 8 * (tiles.Count - 1);
            var sheet = new Texture2D(width, height, TextureFormat.RGB24, false);
            sheet.SetPixels32(Enumerable.Repeat(new Color32(18, 18, 20, 255), width * height).ToArray());
            int x = 0;
            foreach (Texture2D t in tiles)
            {
                sheet.SetPixels(x, 0, t.width, t.height, t.GetPixels());
                x += t.width + 8;
            }
            sheet.Apply(false);
            string outPng = Path.Combine(RepoRoot, "Blender", "Previews", $"{character}_MPFB_Unity.png");
            File.WriteAllBytes(outPng, sheet.EncodeToPNG());
            string scenePath = $"{CharactersRoot}/{character}/Review/{character}_Review.unity";
            EditorSceneManager.SaveScene(EditorSceneManager.GetActiveScene(), scenePath);
            Debug.Log($"VIKRAM CHARACTER {character}: review sheet {outPng} ({width}x{height}), scene {scenePath}");
        }

        /// <summary>The direction the face looks: from the head bone towards the eyes, flattened.</summary>
        internal static Vector3 FaceForward(GameObject actor, Transform head)
        {
            var eyes = actor.GetComponentsInChildren<SkinnedMeshRenderer>().FirstOrDefault(r => r.name.Contains("high_poly"));
            if (head != null && eyes != null)
            {
                Vector3 d = eyes.bounds.center - head.position;
                d.y = 0f;
                if (d.sqrMagnitude > 1e-6f) return d.normalized;
            }
            return Vector3.forward;
        }

        internal static Texture2D Grab(Camera cam, int width, int height)
        {
            var target = new RenderTexture(width, height, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB) { antiAliasing = 4 };
            target.Create();
            cam.targetTexture = target;
            var request = new RenderPipeline.StandardRequest { destination = target };
            if (RenderPipeline.SupportsRenderRequest(cam, request)) RenderPipeline.SubmitRenderRequest(cam, request);
            else cam.Render();
            var image = new Texture2D(width, height, TextureFormat.RGB24, false, false);
            RenderTexture prior = RenderTexture.active;
            RenderTexture.active = target;
            image.ReadPixels(new Rect(0, 0, width, height), 0, 0, false);
            image.Apply(false);
            RenderTexture.active = prior;
            cam.targetTexture = null;
            target.Release();
            return image;
        }
    }
}
