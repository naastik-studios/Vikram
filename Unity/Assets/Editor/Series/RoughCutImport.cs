using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using UnityEditor;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using Vikram.RoughCut;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// Imports the Chapter 1 rough-cut exports from Blender/tools/export_roughcut_unity.py:
    /// sets (geometry, marks, cameras, light rigs), the secondary cast (humanoid avatars from an explicit bone map
    /// on a straightened T-pose, as BuildPerformanceFilm does for the cast rig) and the story props, builds URP
    /// materials and prefabs under Assets/Art/E01/RoughCut/Prefabs, and writes RoughCut_Manifest.json.
    /// Batch: <c>-executeMethod Vikram.Editor.Series.RoughCutImport.ImportAll</c> (or ImportAndRenderProofs).
    /// </summary>
    public static class RoughCutImport
    {
        public const string Root = RoughCutPostprocessor.Root;
        public const string Prefabs = Root + "/Prefabs";
        public const string ManifestPath = Root + "/RoughCut_Manifest.json";
        private const string MaterialsRoot = Root + "/Materials";

        // MPFB characters (CharacterImport): every Assets/Art/Characters/<Id>/<Id>.prefab replaces the rough body of that id.
        internal static string[] Mpfb => Directory.GetDirectories(Disk(CharacterImport.CharactersRoot)).Select(Path.GetFileName)
            .Where(id => !id.StartsWith("_") && File.Exists(Disk($"{CharacterImport.CharactersRoot}/{id}/{id}.prefab")))
            .OrderBy(id => id == "Vikram" ? 0 : id == "Betal" ? 1 : id == "Gopal" ? 2 : 3).ThenBy(id => id, System.StringComparer.Ordinal).ToArray();

        // Rough-cut bodies that are the same person as an MPFB character.
        private static readonly Dictionary<string, string> SamePerson = new Dictionary<string, string> { ["Guard_Duty"] = "Guard" };

        // What the Chapter 1 shot list calls a character -> the MPFB character that plays the part.
        private static readonly Dictionary<string, string> StoryName = new Dictionary<string, string> { ["Ojha"] = "Bhairavnath", ["Chela"] = "Apprentice" };

        internal static bool IsMpfb(string id) => Mpfb.Contains(id);

        internal static string RepoRoot => Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));
        private static string Disk(string assetPath) => Path.Combine(RepoRoot, "Unity", assetPath);

        [MenuItem("Vikram/Rough Cut/Import All")]
        public static void ImportAll()
        {
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            var export = ReadJson($"{Root}/Cast/Cast_Export.json");
            var manifest = new Dictionary<string, object>
            {
                ["schemaVersion"] = 1,
                ["coordinates"] = "Unity metres. Positions from Blender: unity = (blender.x, blender.z, blender.y): +X east, +Y up, " +
                                  "+Z north. Rotations: Quaternion.LookRotation(forward, up) of the exported vectors.",
                ["roughCut"] = "Production/E01/RoughCut/E01_RoughCut.json",
                ["posing"] = "Character prefabs: root (RoughCutActor) stands at the feet and faces +Z; its child model carries the " +
                             "Animator. Pose with new HumanPoseHandler(actor.animator.avatar, actor.animator.transform) and HumanPose muscles.",
            };
            var sets = new Dictionary<string, object>();
            foreach (string json in Directory.GetFiles(Disk($"{Root}/Sets"), "SET_*.json").OrderBy(p => p))
            {
                string name = Path.GetFileNameWithoutExtension(json).Substring(4);
                sets[name] = ImportSet(name);
            }
            manifest["sets"] = sets;

            var castRows = export.Child("cast");
            var cast = new Dictionary<string, object>();
            string[] mpfb = Mpfb;
            foreach (var pair in castRows.OrderBy(p => p.Key))
            {
                string same = SamePerson.TryGetValue(pair.Key, out string person) ? person : pair.Key;
                cast[pair.Key] = mpfb.Contains(same) ? DescribeMpfb(same) : ImportCharacter(pair.Key, RoughCutJson.Obj(pair.Value));
            }
            foreach (string name in mpfb)
                cast[name] = DescribeMpfb(name);
            manifest["cast"] = cast;

            var props = new Dictionary<string, object>();
            foreach (var pair in export.Child("props").OrderBy(p => p.Key))
                props[pair.Key] = ImportProp(pair.Key, RoughCutJson.Obj(pair.Value));
            manifest["props"] = props;

            // Rough-cut character ids -> cast entries (first variant is the default).
            var characters = new Dictionary<string, object>();
            foreach (string name in mpfb)
                characters[name] = Character(new[] { name }, cast, $"{name}_MPFB (hero cast, CharacterImport)");
            foreach (var pair in StoryName.Where(p => mpfb.Contains(p.Value)))
                characters[pair.Key] = Character(new[] { pair.Value }, cast, $"{pair.Value}_MPFB (hero cast, CharacterImport)");
            foreach (var pair in export.Child("roughCut"))
            {
                if (mpfb.Contains(pair.Key)) continue;
                string[] ids = RoughCutJson.Arr(pair.Value).Select(v => (string)v).ToArray();
                string note = pair.Key == "Mausi"
                    ? "Citizen_Witnesses has only two bodies (WitnessA/WitnessB), so Mausi uses the Crowd_Kit woman."
                    : pair.Key == "Crowd" ? "Crowd_Kit bodies; avoid CrowdWoman beside Mausi." : null;
                characters[pair.Key] = Character(ids, cast, note);
            }
            characters["Horse"] = new Dictionary<string, object>
            {
                ["asset"] = "Smashan horse (group_horse)", ["default"] = "Horse", ["prefab"] = props.ContainsKey("Horse")
                    ? RoughCutJson.Obj(props["Horse"]).Str("prefab") : null,
                ["humanoid"] = false, ["notes"] = "Static prop (no rig). Place at the Smashan 'horse' mark.",
            };
            manifest["characters"] = characters;

            File.WriteAllText(Disk(ManifestPath), RoughCutJson.Write(manifest), new UTF8Encoding(false));
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh();
            int failed = cast.Values.Select(RoughCutJson.Obj).Count(c => !c.Bool("humanoid") && c.Str("kind") != "prop");
            Debug.Log($"VIKRAM ROUGHCUT IMPORTED {sets.Count} sets, {cast.Count} cast, {props.Count} props; " +
                      $"{failed} characters without a humanoid avatar -> {ManifestPath}");
        }

        /// <summary>
        /// Imports only props: the ids of -roughProps a,b,c or, without it, every exported prop that has no prefab yet.
        /// Updates the "props" part of the manifest and leaves the cast alone. -roughSets Town also imports those sets again.
        /// </summary>
        [MenuItem("Vikram/Rough Cut/Import New Props")]
        public static void ImportProps()
        {
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            var export = ReadJson($"{Root}/Cast/Cast_Export.json").Child("props");
            string[] args = System.Environment.GetCommandLineArgs();
            int option = System.Array.IndexOf(args, "-roughProps");
            string[] ids = option >= 0 && option < args.Length - 1
                ? args[option + 1].Split(',').Select(s => s.Trim()).Where(s => s.Length > 0).ToArray()
                : export.Keys.Where(id => !File.Exists(Disk($"{Prefabs}/Props/{id}.prefab"))).OrderBy(id => id).ToArray();
            var manifest = ReadJson(ManifestPath);
            var props = manifest.Child("props");
            foreach (string id in ids)
                props[id] = ImportProp(id, export.Child(id));
            manifest["props"] = props;
            option = System.Array.IndexOf(args, "-roughSets");
            if (option >= 0 && option < args.Length - 1)
            {
                var sets = manifest.Child("sets");
                foreach (string name in args[option + 1].Split(',').Select(s => s.Trim()).Where(s => s.Length > 0))
                    sets[name] = ImportSet(name);
                manifest["sets"] = sets;
            }
            File.WriteAllText(Disk(ManifestPath), RoughCutJson.Write(manifest), new UTF8Encoding(false));
            AssetDatabase.SaveAssets();
            Debug.Log($"VIKRAM ROUGHCUT PROPS IMPORTED {ids.Length}: {string.Join(", ", ids)}");
        }

        [MenuItem("Vikram/Rough Cut/Import All and Render Proofs")]
        public static void ImportAndRenderProofs()
        {
            ImportAll();
            RoughCutProofs.RenderAll();
        }

        private static Dictionary<string, object> Character(string[] ids, Dictionary<string, object> cast, string note)
        {
            var row = new Dictionary<string, object>
            {
                ["default"] = ids[0],
                ["variants"] = ids.ToList(),
            };
            if (cast.TryGetValue(ids[0], out object entry))
            {
                var c = RoughCutJson.Obj(entry);
                foreach (string key in new[] { "prefab", "fbx", "humanoid", "avatar", "heightM", "humanBones" })
                    row[key] = c.Get(key);
            }
            if (note != null) row["notes"] = note;
            return row;
        }

        // ------------------------------------------------------------------------------------------ JSON helpers

        internal static Dictionary<string, object> ReadJson(string assetPath)
        {
            string path = Disk(assetPath);
            if (!File.Exists(path)) throw new FileNotFoundException("Run Blender/tools/export_roughcut_unity.py first", path);
            return RoughCutJson.Obj(RoughCutJson.Parse(File.ReadAllText(path, Encoding.UTF8)));
        }

        private static void Reimport(string path)
        {
            var importer = AssetImporter.GetAtPath(path) as ModelImporter
                ?? throw new InvalidOperationException($"No model importer for {path}");
            if (RoughCutPostprocessor.Configure(importer, path))
                importer.SaveAndReimport();
        }

        // ------------------------------------------------------------------------------------------ materials

        private static readonly string[] FabricKeys =
        {
            "cloth", "cotton", "linen", "silk", "dhoti", "kurta", "kurti", "saree", "sari", "pallu", "odhni", "ghagra", "dupatta",
            "shawl", "gamchha", "turban", "pagri", "dhurrie", "brocade", "fabric", "textile", "sash", "cummerbund", "angarkha",
            "pajama", "pyjama", "lungi", "wrap", "drape", "cap", "blouse", "vest", "sadri", "thread", "cord", "rope", "jute",
            "hemp", "headcloth", "head_cloth", "chatai", "cushion", "rug", "pennant", "flag", "canopy", "curtain", "bandhani",
        };

        private static bool Has(string key, params string[] words) => words.Any(key.Contains);

        private static Material BuildMaterial(Dictionary<string, object> spec, string folder, string textures, bool setSurface)
        {
            string name = spec.Str("name");
            string key = (spec.Str("sourceName") + " " + name).ToLowerInvariant();
            Color linear = spec.Col("color", new Color(.5f, .5f, .5f));
            Color colour = new Color(linear.r, linear.g, linear.b).gamma;
            float smooth = Mathf.Clamp01(spec.Num("smoothness", .2f));
            float metallic = Mathf.Clamp01(spec.Num("metallic"));
            bool fabric = Has(key, FabricKeys) && !Has(key, "brass", "metal", "gold", "silver");
            bool hair = Has(key, "hair", "brow", "lash", "moustache", "beard", "fiber", "fibre", "strand");
            bool cornea = Has(key, "cornea", "corneal", "eye_wet", "tear", "wet_shell");
            bool glow = spec.Num("emissionStrength") > .02f || Has(key, "flame", "glow");
            bool transparent = spec.Bool("transparent") || cornea;
            string albedo = spec.Str("albedo");

            Material material;
            (string texture, float tile)? triplanar = setSurface && !fabric && !glow && !transparent && string.IsNullOrEmpty(albedo)
                ? TriplanarFor(key) : null;
            if (triplanar.HasValue && SeriesBuildKit.PolyTex(triplanar.Value.texture, "diff") != null)
            {
                material = new Material(Shader.Find("Vikram/Series/Triplanar Lit")) { name = name };
                Texture2D diffuse = SeriesBuildKit.PolyTex(triplanar.Value.texture, "diff");
                material.SetTexture("_BaseMap", diffuse);
                material.SetTexture("_BumpMap", SeriesBuildKit.PolyTex(triplanar.Value.texture, "nor_gl"));
                material.SetTexture("_MaskMap", SeriesBuildKit.PolyTex(triplanar.Value.texture, "mask"));
                Color mean = TextureMean(diffuse);
                // Tint so the textured surface averages the Blender colour (painterly detail, same palette).
                var tint = new Color(Mathf.Clamp(colour.r / Mathf.Max(.05f, mean.r), 0f, 2.5f),
                    Mathf.Clamp(colour.g / Mathf.Max(.05f, mean.g), 0f, 2.5f), Mathf.Clamp(colour.b / Mathf.Max(.05f, mean.b), 0f, 2.5f));
                material.SetColor("_BaseColor", tint);
                material.SetFloat("_Tiling", triplanar.Value.tile);
                material.SetFloat("_Smoothness", Mathf.Min(.7f, smooth + .2f));
                material.SetFloat("_Metallic", metallic);
                material.SetFloat("_Variation", .3f);
                material.SetFloat("_NormalStrength", .8f);
                material.SetColor("_EmissionColor", Color.black);
                material.SetFloat("_DirtHeight", -100f);
                material.SetFloat("_Cull", 2f);
            }
            else
            {
                material = new Material(Shader.Find("Universal Render Pipeline/Lit")) { name = name };
                if (!string.IsNullOrEmpty(albedo))
                {
                    var texture = AssetDatabase.LoadAssetAtPath<Texture2D>($"{textures}/{albedo}");
                    if (texture == null) Debug.LogWarning($"VIKRAM ROUGHCUT missing texture {textures}/{albedo}");
                    material.SetTexture("_BaseMap", texture);
                    colour = Color.white;
                }
                material.SetColor("_BaseColor", colour);
                float s = fabric ? Mathf.Min(.18f, smooth) : hair ? Mathf.Min(.32f, smooth) : smooth;
                material.SetFloat("_Smoothness", s);
                material.SetFloat("_Metallic", metallic);
                bool twoSided = spec.Bool("twoSided") || fabric || hair || Has(key, "leaf", "leaves", "paper", "doc_");
                material.SetFloat("_Cull", twoSided ? 0f : 2f);
                material.doubleSidedGI = twoSided;
                if (glow)
                {
                    Color e = spec.Col("emission", linear);
                    if (e.maxColorComponent < .01f) e = linear;
                    material.EnableKeyword("_EMISSION");
                    material.SetColor("_EmissionColor", new Color(e.r, e.g, e.b).gamma * Mathf.Clamp(spec.Num("emissionStrength", 2f), 1f, 4f));
                    material.globalIlluminationFlags = MaterialGlobalIlluminationFlags.None;
                }
                if (transparent)
                {
                    material.SetFloat("_Surface", 1f);
                    material.SetFloat("_Blend", 0f);
                    material.SetFloat("_SrcBlend", (float)BlendMode.SrcAlpha);
                    material.SetFloat("_DstBlend", (float)BlendMode.OneMinusSrcAlpha);
                    material.SetFloat("_ZWrite", 0f);
                    material.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
                    material.SetOverrideTag("RenderType", "Transparent");
                    material.renderQueue = (int)RenderQueue.Transparent;
                    material.SetColor("_BaseColor", new Color(colour.r, colour.g, colour.b, cornea ? .06f : .55f));
                    if (cornea) material.SetFloat("_Smoothness", .92f);
                }
                else if (spec.Num("alphaClip") > 0f && !string.IsNullOrEmpty(albedo))
                {
                    material.SetFloat("_AlphaClip", 1f);
                    material.SetFloat("_Cutoff", spec.Num("alphaClip"));
                    material.EnableKeyword("_ALPHATEST_ON");
                    material.SetOverrideTag("RenderType", "TransparentCutout");
                    material.renderQueue = (int)RenderQueue.AlphaTest;
                }
            }
            return Save(material, folder);
        }

        private static (string, float)? TriplanarFor(string key)
        {
            if (Has(key, "brass", "metal", "iron", "gold", "silver", "copper", "leaf", "leaves", "water", "flame", "glass",
                    "skin", "marker", "shadow_recess", "deep_shadow", "ink", "paper", "garland", "marigold", "flower", "moss"))
                return null;
            if (Has(key, "bark", "trunk", "root")) return ("bark_brown_02", 2f);
            if (Has(key, "roof_tile", "rooftile", "tiles", "khaprail", "terracotta_tile")) return ("clay_roof_tiles_02", 2f);
            if (Has(key, "brick")) return Has(key, "plaster") ? ("plastered_stone_wall", 3f) : ("red_brick_03", 2f);
            if (Has(key, "plaster", "lime", "whitewash", "wash")) return ("white_rough_plaster", 3f);
            if (Has(key, "slab", "paving", "floor", "quay", "inlay", "basalt")) return ("stone_tiles_02", 2.5f);
            if (Has(key, "sandstone", "carved", "jali", "stone_step", "steps")) return ("sandstone_blocks_05", 2.5f);
            if (Has(key, "river_stone", "stone", "wall", "rock", "pyre_stone", "plinth")) return ("rustic_stone_wall_02", 3f);
            if (Has(key, "teak", "wood", "timber", "plank", "beam", "post", "bamboo", "log", "pyre")) return ("weathered_brown_planks", 2f);
            if (Has(key, "ash", "char")) return ("brown_mud_dry", 3f);
            if (Has(key, "path", "lane", "earth", "ground", "mud", "silt", "soil", "land", "dust", "clay")) return ("brown_mud_02", 4f);
            if (Has(key, "sand", "gravel")) return ("gravelly_sand", 4f);
            if (Has(key, "grass")) return ("forest_ground_04", 4f);
            if (Has(key, "thatch", "straw", "chhappar", "reed")) return ("weathered_brown_planks", 1.5f);
            if (Has(key, "terracotta", "pot", "matka")) return ("mud_cracked_dry_03", 1.5f);
            return null;
        }

        private static readonly Dictionary<Texture, Color> MeanCache = new();

        private static Color TextureMean(Texture2D texture)
        {
            if (MeanCache.TryGetValue(texture, out Color cached)) return cached;
            Color mean = new Color(.45f, .42f, .38f);
            // Decode the source file on the CPU, so this also works in -nographics imports.
            string file = Disk(AssetDatabase.GetAssetPath(texture));
            if (File.Exists(file))
            {
                var read = new Texture2D(2, 2, TextureFormat.RGBA32, false, false);
                if (read.LoadImage(File.ReadAllBytes(file), false))
                {
                    Color32[] pixels = read.GetPixels32();
                    int step = Mathf.Max(1, pixels.Length / 20000);
                    double r = 0, g = 0, b = 0;
                    int n = 0;
                    for (int i = 0; i < pixels.Length; i += step, n++)
                    {
                        r += pixels[i].r;
                        g += pixels[i].g;
                        b += pixels[i].b;
                    }
                    var m = new Color((float)(r / n / 255), (float)(g / n / 255), (float)(b / n / 255));
                    if (m.maxColorComponent > .03f) mean = m;
                }
                Object.DestroyImmediate(read);
            }
            MeanCache[texture] = mean;
            return mean;
        }

        private static Material Save(Material material, string folder)
        {
            ProjectSetup.EnsureFolder(folder);
            string path = $"{folder}/{SeriesBuildKit.Sanitize(material.name)}.mat";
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
            existing.doubleSidedGI = material.doubleSidedGI;
            existing.globalIlluminationFlags = material.globalIlluminationFlags;
            existing.SetOverrideTag("RenderType", material.GetTag("RenderType", false));
            EditorUtility.SetDirty(existing);
            Object.DestroyImmediate(material);
            return existing;
        }

        private static Dictionary<string, Material> Palette(IEnumerable<object> rows, string folder, string textures, bool setSurface)
        {
            var result = new Dictionary<string, Material>(StringComparer.Ordinal);
            foreach (var row in rows.Select(RoughCutJson.Obj))
                result[row.Str("name")] = BuildMaterial(row, folder, textures, setSurface);
            return result;
        }

        private static void ConfigureTextures(string folder)
        {
            if (!AssetDatabase.IsValidFolder(folder)) return;
            foreach (string guid in AssetDatabase.FindAssets("t:Texture2D", new[] { folder }))
            {
                string path = AssetDatabase.GUIDToAssetPath(guid);
                if (AssetImporter.GetAtPath(path) is not TextureImporter ti) continue;
                if (ti.sRGBTexture && ti.maxTextureSize == 2048 && ti.mipmapEnabled && ti.anisoLevel == 4) continue;
                ti.textureType = TextureImporterType.Default;
                ti.sRGBTexture = true;
                ti.mipmapEnabled = true;
                ti.anisoLevel = 4;
                ti.maxTextureSize = 2048;
                ti.textureCompression = TextureImporterCompression.CompressedHQ;
                ti.SaveAndReimport();
            }
        }

        /// <summary>Puts the palette on every renderer; returns the slot names that had no palette entry.</summary>
        private static List<string> ApplyPalette(GameObject root, Dictionary<string, Material> palette)
        {
            var missing = new List<string>();
            foreach (Renderer renderer in root.GetComponentsInChildren<Renderer>(true))
            {
                Material[] slots = renderer.sharedMaterials;
                for (int i = 0; i < slots.Length; i++)
                {
                    string name = slots[i] != null ? slots[i].name : "";
                    if (palette.TryGetValue(name, out Material m)) slots[i] = m;
                    else
                    {
                        // FBX may append nothing or a suffix; try the longest palette name that prefixes the slot name.
                        Material match = palette.Where(p => name.StartsWith(p.Key, StringComparison.Ordinal))
                            .OrderByDescending(p => p.Key.Length).Select(p => p.Value).FirstOrDefault();
                        if (match != null) slots[i] = match;
                        else missing.Add($"{renderer.name}:{name}");
                    }
                }
                renderer.sharedMaterials = slots;
            }
            return missing;
        }

        // ------------------------------------------------------------------------------------------ sets

        private static Dictionary<string, object> ImportSet(string name)
        {
            string folder = $"{Root}/Sets";
            var data = ReadJson($"{folder}/SET_{name}.json");
            string fbxPath = $"{folder}/{data.Str("fbx")}";
            Reimport(fbxPath);
            var palette = Palette(data.Items("materials"), $"{MaterialsRoot}/Sets/{name}", null, true);
            var model = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath)
                ?? throw new FileNotFoundException("Set FBX did not import", fbxPath);

            var root = new GameObject($"SET_{name}");
            var set = root.AddComponent<RoughCutSet>();
            set.setName = name;
            set.geometry = Child(root.transform, "Geometry");
            Transform correction = Child(set.geometry, "FBX axes");
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(model, correction);
            BuildGhatSightlines.Calibrate(correction, instance.GetComponentsInChildren<Transform>(true));
            List<string> unmapped = ApplyPalette(instance, palette);
            foreach (var renderer in instance.GetComponentsInChildren<MeshRenderer>(true))
            {
                renderer.shadowCastingMode = ShadowCastingMode.On;
                renderer.receiveShadows = true;
            }

            set.marks = Child(root.transform, "Marks");
            var markIds = new List<object>();
            foreach (var pair in data.Child("marks"))
            {
                var mark = RoughCutJson.Obj(pair.Value);
                Transform t = Child(set.marks, pair.Key);
                Place(t, mark);
                markIds.Add(pair.Key);
                var positions = mark.Items("positions");
                for (int i = 0; i < positions.Count; i++)
                {
                    var p = RoughCutJson.Arr(positions[i]);
                    Transform seat = Child(t, $"{pair.Key}_{i + 1:D2}");
                    seat.position = new Vector3((float)(double)p[0], (float)(double)p[1], (float)(double)p[2]);
                }
            }
            set.namedMarks = Child(root.transform, "Named marks");
            foreach (var pair in data.Child("namedMarks"))
                Place(Child(set.namedMarks, pair.Key), RoughCutJson.Obj(pair.Value));

            set.cameras = Child(root.transform, "Cameras");
            var cameraIds = new List<object>();
            foreach (var row in data.Items("cameras").Select(RoughCutJson.Obj))
            {
                string id = row.Str("id");
                Transform t = Child(set.cameras, id);
                t.SetPositionAndRotation(row.Vec("position"), Quaternion.LookRotation(row.Vec("forward"), row.Vec("up")));
                var camera = t.gameObject.AddComponent<Camera>();
                camera.enabled = false;
                camera.nearClipPlane = Mathf.Max(.02f, row.Num("near", .1f));
                camera.farClipPlane = Mathf.Max(100f, row.Num("far", 1000f));
                camera.orthographic = row.Bool("orthographic");
                if (camera.orthographic) camera.orthographicSize = row.Num("orthographicSize", 50f);
                else camera.fieldOfView = row.Num("verticalFov", 40f);
                camera.clearFlags = CameraClearFlags.SolidColor;
                camera.allowHDR = true;
                camera.allowMSAA = true;
                var urp = camera.GetUniversalAdditionalCameraData();
                urp.renderPostProcessing = true;
                urp.antialiasing = AntialiasingMode.SubpixelMorphologicalAntiAliasing;
                urp.antialiasingQuality = AntialiasingQuality.High;
                urp.renderShadows = true;
                var info = t.gameObject.AddComponent<RoughCutCameraInfo>();
                info.blenderName = row.Str("name");
                info.lensMm = row.Num("lensMm");
                info.sensorWidthMm = row.Num("sensorWidthMm", 36f);
                cameraIds.Add(id);
            }

            set.lighting = Child(root.transform, "Lighting");
            var times = new List<RoughCutSet.TimeOfDay>();
            foreach (var pair in data.Child("timeOfDay"))
            {
                var time = RoughCutJson.Obj(pair.Value);
                Transform group = Child(set.lighting, pair.Key);
                foreach (var light in time.Items("lights").Select(RoughCutJson.Obj))
                    MakeLight(group, light);
                Color world = time.Col("worldColor", new Color(.05f, .05f, .06f)) * Mathf.Max(.2f, time.Num("worldStrength", 1f));
                Color sky = new Color(world.r, world.g, world.b).gamma;
                times.Add(new RoughCutSet.TimeOfDay
                {
                    label = pair.Key, lights = group.gameObject, background = sky,
                    ambientSky = Color.Lerp(sky, Color.white, .08f) * 1.2f,
                    ambientEquator = sky * .7f + new Color(.04f, .035f, .03f),
                    ambientGround = sky * .3f + new Color(.02f, .018f, .015f),
                });
                group.gameObject.SetActive(times.Count == 1);
            }
            set.timesOfDay = times.ToArray();

            string prefabPath = $"{Prefabs}/Sets/SET_{name}.prefab";
            ProjectSetup.EnsureFolder($"{Prefabs}/Sets");
            PrefabUtility.SaveAsPrefabAsset(root, prefabPath);
            Object.DestroyImmediate(root);
            int pink = CountBrokenMaterials(AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath));
            Debug.Log($"VIKRAM ROUGHCUT SET {name}: {markIds.Count} marks, {cameraIds.Count} cameras, {palette.Count} materials, " +
                      $"{unmapped.Count} unmapped slots, {pink} non-URP slots -> {prefabPath}");
            if (unmapped.Count > 0) Debug.LogWarning($"VIKRAM ROUGHCUT SET {name} unmapped: {string.Join(", ", unmapped.Take(20))}");
            return new Dictionary<string, object>
            {
                ["prefab"] = prefabPath, ["fbx"] = fbxPath, ["json"] = $"{folder}/SET_{name}.json",
                ["fbxBytes"] = new FileInfo(Disk(fbxPath)).Length, ["triangles"] = data.Num("triangles"),
                ["timesOfDay"] = times.Select(t => (object)t.label).ToList(), ["marks"] = markIds, ["cameras"] = cameraIds,
                ["unmappedMaterialSlots"] = unmapped.Count,
            };
        }

        private static void Place(Transform t, Dictionary<string, object> mark)
        {
            Vector3 forward = mark.Vec("forward", Vector3.forward);
            Vector3 up = mark.Vec("up", Vector3.up);
            t.SetPositionAndRotation(mark.Vec("position"),
                forward.sqrMagnitude > 1e-6f && up.sqrMagnitude > 1e-6f ? Quaternion.LookRotation(forward, up) : Quaternion.identity);
        }

        private static void MakeLight(Transform parent, Dictionary<string, object> row)
        {
            string type = row.Str("type");
            float energy = row.Num("energy");
            Transform t = Child(parent, row.Str("name"));
            Vector3 forward = row.Vec("forward", Vector3.down);
            t.SetPositionAndRotation(row.Vec("position"), Quaternion.LookRotation(forward, row.Vec("up", Vector3.forward)));
            var light = t.gameObject.AddComponent<Light>();
            Color c = row.Col("color", Color.white);
            light.color = new Color(c.r, c.g, c.b);
            switch (type)
            {
                case "SUN":
                    light.type = LightType.Directional;
                    light.intensity = energy * .45f;
                    light.shadows = LightShadows.Soft;
                    light.shadowStrength = .85f;
                    break;
                case "SPOT":
                    light.type = LightType.Spot;
                    light.spotAngle = Mathf.Clamp(row.Num("spotAngle", 45f), 1f, 179f);
                    light.intensity = energy / 30f;
                    light.range = Mathf.Clamp(Mathf.Sqrt(Mathf.Max(energy, 1f)) * 1.6f, 4f, 30f);
                    light.shadows = LightShadows.None;
                    break;
                default:
                    light.type = LightType.Point;
                    light.intensity = energy / 30f;
                    light.range = Mathf.Clamp(Mathf.Sqrt(Mathf.Max(energy, 1f)) * 1.4f, 3f, 20f);
                    light.shadows = LightShadows.None;
                    break;
            }
            light.enabled = energy > 0f;
            light.shadowBias = .04f;
            light.shadowNormalBias = .3f;
        }

        private static int CountBrokenMaterials(GameObject root)
        {
            int count = 0;
            foreach (Renderer r in root.GetComponentsInChildren<Renderer>(true))
                foreach (Material m in r.sharedMaterials)
                    if (m == null || m.shader == null || m.shader.name == "Hidden/InternalErrorShader" ||
                        !(m.shader.name.StartsWith("Universal Render Pipeline") || m.shader.name.StartsWith("Vikram/")))
                        count++;
            return count;
        }

        // ------------------------------------------------------------------------------------------ cast

        private static Dictionary<string, object> ImportCharacter(string id, Dictionary<string, object> export)
        {
            string folder = $"{Root}/Cast/{id}";
            var spec = ReadJson($"{folder}/{id}_Materials.json");
            string fbxPath = $"{folder}/{spec.Str("fbx", id + ".fbx")}";
            Reimport(fbxPath);
            ConfigureTextures($"{folder}/Textures");
            var palette = Palette(spec.Items("materials"), $"{folder}/Materials", $"{folder}/Textures", false);
            var model = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath)
                ?? throw new FileNotFoundException("Character FBX did not import", fbxPath);

            var map = export.Items("humanBones").Select(RoughCutJson.Obj).Select(r => (bone: r.Str("bone"), human: r.Str("human"))).ToArray();
            string avatarPath = $"{folder}/{id}_Avatar.asset";
            string failure = null;
            Avatar avatar = null;
            try
            {
                avatar = BuildAvatar(model, map, avatarPath);
            }
            catch (Exception e)
            {
                failure = e.Message;
                Debug.LogWarning($"VIKRAM ROUGHCUT CAST {id}: humanoid avatar failed: {e.Message}");
            }

            var root = new GameObject(id);
            var actor = root.AddComponent<RoughCutActor>();
            actor.castId = id;
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(model, root.transform);
            instance.name = id + "_Model";
            List<string> unmapped = ApplyPalette(instance, palette);
            foreach (var smr in instance.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                smr.updateWhenOffscreen = true;
                smr.skinnedMotionVectors = true;
            }
            var hidden = new HashSet<string>(spec.Items("hidden").Select(v => (string)v));
            var hiddenObjects = new List<GameObject>();
            foreach (Transform child in instance.GetComponentsInChildren<Transform>(true))
                if (hidden.Contains(child.name))
                {
                    child.gameObject.SetActive(false);
                    hiddenObjects.Add(child.gameObject);
                }
            actor.hiddenAtStart = hiddenObjects.ToArray();

            var animator = instance.GetComponent<Animator>();
            if (animator == null) animator = instance.AddComponent<Animator>();
            animator.avatar = avatar;
            animator.applyRootMotion = false;
            animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
            actor.animator = animator;
            actor.humanoid = avatar != null && avatar.isValid && avatar.isHuman;

            // Face +Z with the feet on the root (the FBX should already be, this keeps it true if an export changes).
            Transform[] nodes = instance.GetComponentsInChildren<Transform>(true);
            Transform head = nodes.FirstOrDefault(n => n.name == "head");
            Transform eyeL = nodes.FirstOrDefault(n => n.name == "eye.L");
            Transform eyeR = nodes.FirstOrDefault(n => n.name == "eye.R");
            float yaw = 0f;
            if (head != null && eyeL != null && eyeR != null)
            {
                Vector3 face = (eyeL.position + eyeR.position) / 2f - head.position;
                face.y = 0f;
                if (face.sqrMagnitude > 1e-8f) yaw = Vector3.SignedAngle(face.normalized, Vector3.forward, Vector3.up);
            }
            if (Mathf.Abs(yaw) > 1f) instance.transform.localRotation = Quaternion.AngleAxis(yaw, Vector3.up) * instance.transform.localRotation;
            Bounds bounds = RestBounds(instance);
            instance.transform.localPosition -= new Vector3(0f, bounds.min.y, 0f);
            actor.heightM = bounds.size.y;

            string status = actor.humanoid ? Check(actor, out failure) ? "ok" : "pose check failed" : "generic";
            string prefabPath = $"{Prefabs}/Cast/{id}.prefab";
            ProjectSetup.EnsureFolder($"{Prefabs}/Cast");
            bool humanoid = actor.humanoid;
            string modelName = instance.name;
            List<object> hiddenNames = hiddenObjects.Select(h => (object)h.name).ToList();
            PrefabUtility.SaveAsPrefabAsset(root, prefabPath);
            Object.DestroyImmediate(root);
            int pink = CountBrokenMaterials(AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath));
            Debug.Log($"VIKRAM ROUGHCUT CAST {id}: humanoid={humanoid} ({status}), height {bounds.size.y:F3} m, yaw fix {yaw:F1}, " +
                      $"{palette.Count} materials, {unmapped.Count} unmapped, {pink} non-URP -> {prefabPath}");
            return new Dictionary<string, object>
            {
                ["kind"] = "character", ["prefab"] = prefabPath, ["fbx"] = fbxPath, ["fbxBytes"] = new FileInfo(Disk(fbxPath)).Length,
                ["avatar"] = humanoid ? avatarPath : null, ["humanoid"] = humanoid, ["humanoidCheck"] = status,
                ["failure"] = failure, ["animatorPath"] = modelName, ["heightM"] = Math.Round(bounds.size.y, 3),
                ["humanBones"] = map.ToDictionary(m => m.human, m => (object)m.bone),
                ["rigBones"] = export.Items("bones"), ["shapeKeys"] = export.Items("shapeKeys"),
                ["hiddenAtStart"] = hiddenNames, ["source"] = export.Str("source"),
                ["notes"] = export.Str("notes"), ["unmappedMaterialSlots"] = unmapped.Count,
            };
        }

        private static Bounds RestBounds(GameObject root)
        {
            var renderers = root.GetComponentsInChildren<Renderer>(false);
            if (renderers.Length == 0) return new Bounds(root.transform.position, Vector3.zero);
            Bounds b = default;
            bool first = true;
            foreach (Renderer r in renderers)
            {
                Bounds rb;
                if (r is SkinnedMeshRenderer smr && smr.sharedMesh != null)
                {
                    // Rest-pose mesh bounds in world space (bone-space bounds are not reliable before an update).
                    var mesh = new Mesh();
                    smr.BakeMesh(mesh, false); // renderer-local, unscaled: the same convention BakedSkinning renders with
                    Vector3[] vertices = mesh.vertices;
                    Matrix4x4 toWorld = smr.transform.localToWorldMatrix;
                    rb = vertices.Length > 0 ? new Bounds(toWorld.MultiplyPoint3x4(vertices[0]), Vector3.zero) : TransformBounds(smr.transform, mesh.bounds);
                    foreach (Vector3 v in vertices) rb.Encapsulate(toWorld.MultiplyPoint3x4(v));
                    Object.DestroyImmediate(mesh);
                }
                else rb = r.bounds;
                if (first) { b = rb; first = false; } else b.Encapsulate(rb);
            }
            return b;
        }

        private static Bounds TransformBounds(Transform t, Bounds local)
        {
            var result = new Bounds(t.TransformPoint(local.center), Vector3.zero);
            Vector3 e = local.extents;
            for (int i = 0; i < 8; i++)
                result.Encapsulate(t.TransformPoint(local.center + new Vector3((i & 1) == 0 ? -e.x : e.x, (i & 2) == 0 ? -e.y : e.y, (i & 4) == 0 ? -e.z : e.z)));
            return result;
        }

        /// <summary>
        /// A humanoid avatar from the explicit bone map. Unity reads the avatar skeleton as the T-pose, and these rigs rest
        /// with the arms down, so the arms are straightened out level and the legs straight down first (BuildPerformanceFilm).
        /// </summary>
        private static Avatar BuildAvatar(GameObject model, (string bone, string human)[] map, string assetPath)
        {
            var rig = (GameObject)PrefabUtility.InstantiatePrefab(model);
            try
            {
                rig.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity);
                Transform[] nodes = rig.GetComponentsInChildren<Transform>(true);
                var byName = new Dictionary<string, Transform>(StringComparer.Ordinal);
                foreach (Transform n in nodes) byName.TryAdd(n.name, n);
                string[] missing = map.Where(m => !byName.ContainsKey(m.bone)).Select(m => m.bone).ToArray();
                if (missing.Length > 0) throw new InvalidDataException($"missing rig bones {string.Join(", ", missing)}");
                Transform Bone(string name) => byName.TryGetValue(name, out Transform t) ? t : null;
                void Point(string bone, string toward, Vector3 direction)
                {
                    Transform from = Bone(bone), to = Bone(toward);
                    if (from == null || to == null) return;
                    from.rotation = Quaternion.FromToRotation(to.position - from.position, direction) * from.rotation;
                }

                Transform hips = Bone("hips");
                Transform armature = hips;
                while (armature.parent != null && armature.parent != rig.transform) armature = armature.parent;
                Vector3 face = Bone("eye.L") != null && Bone("eye.R") != null
                    ? (Bone("eye.L").position + Bone("eye.R").position) / 2 - Bone("head").position : Vector3.forward;
                face.y = 0f;
                float yaw = face.sqrMagnitude > 1e-8f ? Vector3.SignedAngle(Vector3.forward, face, Vector3.up) : 0f;
                armature.RotateAround(hips.position, Vector3.up, -yaw);

                Vector3 left = Bone("upper_arm.L").position - Bone("upper_arm.R").position;
                left.y = 0f;
                left.Normalize();
                foreach (var (side, outward) in new[] { ("L", left), ("R", -left) })
                {
                    Point($"upper_arm.{side}", $"forearm.{side}", outward);
                    Point($"forearm.{side}", $"hand.{side}", outward);
                    Point($"hand.{side}", $"finger_02.{side}", outward);
                    Point($"thigh.{side}", $"shin.{side}", Vector3.down);
                    Point($"shin.{side}", $"foot.{side}", Vector3.down);
                }

                var description = new HumanDescription
                {
                    human = map.Select(pair => new HumanBone
                    {
                        boneName = pair.bone, humanName = pair.human, limit = new HumanLimit { useDefaultValues = true },
                    }).ToArray(),
                    skeleton = nodes.Select(node => new SkeletonBone
                    {
                        name = node.name, position = node.localPosition, rotation = node.localRotation, scale = node.localScale,
                    }).ToArray(),
                    upperArmTwist = .5f, lowerArmTwist = .5f, upperLegTwist = .5f, lowerLegTwist = .5f,
                    armStretch = .05f, legStretch = .05f, feetSpacing = 0f, hasTranslationDoF = false,
                };
                Avatar avatar = AvatarBuilder.BuildHumanAvatar(rig, description);
                if (avatar == null || !avatar.isValid || !avatar.isHuman)
                    throw new InvalidDataException("AvatarBuilder returned an invalid humanoid avatar");
                avatar.name = Path.GetFileNameWithoutExtension(assetPath);
                if (AssetDatabase.LoadAssetAtPath<Avatar>(assetPath) != null) AssetDatabase.DeleteAsset(assetPath);
                AssetDatabase.CreateAsset(avatar, assetPath);
                return avatar;
            }
            finally
            {
                Object.DestroyImmediate(rig);
            }
        }

        /// <summary>Stands the character with HumanPoseHandler muscles and checks it is upright with its feet down.</summary>
        internal static bool Check(RoughCutActor actor, out string failure)
        {
            failure = null;
            var handler = new HumanPoseHandler(actor.animator.avatar, actor.animator.transform);
            var pose = new HumanPose();
            handler.GetHumanPose(ref pose);
            HumanPose rest = pose;
            rest.muscles = (float[])pose.muscles.Clone();
            Stand(ref pose);
            handler.SetHumanPose(ref pose);
            Transform hips = actor.animator.GetBoneTransform(HumanBodyBones.Hips);
            Transform head = actor.animator.GetBoneTransform(HumanBodyBones.Head);
            Transform foot = actor.animator.GetBoneTransform(HumanBodyBones.LeftFoot);
            bool upright = head.position.y > hips.position.y + .2f * actor.heightM && hips.position.y > foot.position.y + .2f * actor.heightM;
            handler.SetHumanPose(ref rest);
            handler.Dispose();
            if (!upright)
                failure = $"standing pose is not upright (head {head.position.y:F2}, hips {hips.position.y:F2}, foot {foot.position.y:F2})";
            return upright;
        }

        /// <summary>A relaxed standing pose: every muscle neutral, arms down at the sides, elbows and knees nearly straight.</summary>
        public static void Stand(ref HumanPose pose)
        {
            float[] muscles = pose.muscles;
            string[] names = HumanTrait.MuscleName;
            // A jaw muscle of 0 is a half-open mouth, so the jaw keeps the closed pose of the model.
            for (int i = 0; i < muscles.Length; i++)
                if (!names[i].StartsWith("Jaw", StringComparison.Ordinal)) muscles[i] = 0f;
            void SetMuscle(string name, float value)
            {
                int index = Array.IndexOf(names, name);
                if (index >= 0) muscles[index] = value;
            }
            foreach (string side in new[] { "Left", "Right" })
            {
                SetMuscle($"{side} Arm Down-Up", -.62f);
                SetMuscle($"{side} Arm Front-Back", .25f);
                SetMuscle($"{side} Forearm Stretch", .78f);
                SetMuscle($"{side} Upper Leg In-Out", .05f);
                SetMuscle($"{side} Lower Leg Stretch", .97f);
                SetMuscle($"{side} Upper Leg Front-Back", .02f);
                foreach (string finger in new[] { "Thumb", "Index", "Middle", "Ring", "Little" })
                    for (int j = 1; j <= 3; j++)
                        SetMuscle($"{side} {finger} {j} Stretched", .35f);
            }
        }

        private static Dictionary<string, object> DescribeMpfb(string name)
        {
            string prefabPath = $"{CharacterImport.CharactersRoot}/{name}/{name}.prefab";
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath);
            if (prefab == null)
                return new Dictionary<string, object> { ["kind"] = "character", ["prefab"] = prefabPath, ["humanoid"] = false, ["failure"] = "missing" };
            var animator = prefab.GetComponentInChildren<Animator>();
            Avatar avatar = animator != null ? animator.avatar : null;
            bool human = avatar != null && avatar.isValid && avatar.isHuman;
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            Bounds bounds = RestBounds(instance);
            Object.DestroyImmediate(instance);
            var bones = new Dictionary<string, object>();
            if (human)
                foreach (HumanBone bone in avatar.humanDescription.human)
                    bones[bone.humanName] = bone.boneName;
            return new Dictionary<string, object>
            {
                ["kind"] = "character", ["prefab"] = prefabPath, ["fbx"] = $"{CharacterImport.CharactersRoot}/{name}/{name}.fbx",
                ["avatar"] = avatar != null ? AssetDatabase.GetAssetPath(avatar) : null, ["humanoid"] = human,
                ["humanoidCheck"] = human ? "ok (CharacterImport)" : "generic", ["animatorPath"] = "",
                ["heightM"] = Math.Round(bounds.size.y, 3), ["humanBones"] = bones,
                ["notes"] = "MPFB hero cast (Blender/Characters/" + name + "_MPFB). The Animator is on the prefab root; " +
                            "the root is the model itself, so wrap it before turning it to face a mark.",
            };
        }

        // ------------------------------------------------------------------------------------------ props

        private static Dictionary<string, object> ImportProp(string id, Dictionary<string, object> export)
        {
            string folder = $"{Root}/Props/{id}";
            var spec = ReadJson($"{folder}/{id}_Materials.json");
            string fbxPath = $"{folder}/{spec.Str("fbx", id + ".fbx")}";
            Reimport(fbxPath);
            ConfigureTextures($"{folder}/Textures");
            var palette = Palette(spec.Items("materials"), $"{folder}/Materials", $"{folder}/Textures", false);
            var model = AssetDatabase.LoadAssetAtPath<GameObject>(fbxPath)
                ?? throw new FileNotFoundException("Prop FBX did not import", fbxPath);
            var root = new GameObject(id);
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(model, root.transform);
            instance.name = id + "_Model";
            List<string> unmapped = ApplyPalette(instance, palette);
            string prefabPath = $"{Prefabs}/Props/{id}.prefab";
            ProjectSetup.EnsureFolder($"{Prefabs}/Props");
            PrefabUtility.SaveAsPrefabAsset(root, prefabPath);
            Object.DestroyImmediate(root);
            Debug.Log($"VIKRAM ROUGHCUT PROP {id}: {palette.Count} materials, {unmapped.Count} unmapped -> {prefabPath}");
            return new Dictionary<string, object>
            {
                ["kind"] = "prop", ["prefab"] = prefabPath, ["fbx"] = fbxPath, ["sizeM"] = export.Items("sizeM"),
                ["shapeKeys"] = export.Items("shapeKeys"), ["notes"] = export.Str("notes"),
            };
        }

        // ------------------------------------------------------------------------------------------ misc

        internal static Transform Child(Transform parent, string name)
        {
            var child = new GameObject(name).transform;
            child.SetParent(parent, false);
            return child;
        }
    }
}
