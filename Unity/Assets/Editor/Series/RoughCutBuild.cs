using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using Vikram.Dialogue;
using Vikram.RoughCut;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// Stages and renders the Chapter 1 rough cut from Production/E01/RoughCut/E01_RoughCut_Timeline.json
    /// (written by Production/tools/roughcut_timeline.py). Every shot is built in its own scene: the set prefab and
    /// its time-of-day rig, the cast (simple poses: legs from muscles, arms from hand targets), props placed on the
    /// set, the camera, the lip sync from RoughCut_Visemes.json and the story states (Betal's ankle, props in hand).
    /// A shot with "cuts" is rendered as several setups inside the same stretch of time, so staging never moves the
    /// approved sound. The staging fields are described in Production/Series/STORY_TO_VIDEO.md.
    /// Frames go to Renders/RoughCut/&lt;SC&gt;/frames/frame_%05d.png, numbered from the start of the scene, for
    /// Production/tools/roughcut_assemble.py.
    ///
    /// Batch (graphics required; take the GPU lock):
    ///   -executeMethod Vikram.Editor.Series.RoughCutBuild.RenderScenes [-roughScenes SC01,SC02] [-roughShots SC01_SH03]
    ///   [-roughProof yes] [-roughWidth 1280 -roughHeight 720] [-roughStatic 2] [-roughResume yes]
    ///   [-roughMips 1: halve the textures this many times; 0 for full size]
    ///   [-roughMemory 5: GB of loaded assets to keep between shots; 2 on a busy computer, at the price of more reading]
    /// -roughProof renders one still per setup (its middle frame) into Renders/RoughCut/shot_proofs instead.
    /// ImportPropsAndRenderShotProofs first imports the props of -roughProps (default: exported props without a prefab)
    /// and the sets of -roughSets.
    /// </summary>
    public static class RoughCutBuild
    {
        private const string TimelinePath = "Production/E01/RoughCut/E01_RoughCut_Timeline.json";
        // GB of loaded assets above which the previous shot's cast is dropped before the next one is read (-roughMemory).
        private static long MemoryLimit =>
            (long)(float.Parse(Option("-roughMemory", "5"), CultureInfo.InvariantCulture) * (1L << 30));
        private const string VisemesAsset = RoughCutImport.Root + "/RoughCut_Visemes.json";
        private static string[] Mpfb => RoughCutImport.Mpfb;

        // ------------------------------------------------------------------------------------------ entry points

        [MenuItem("Vikram/Rough Cut/Render Shot Proofs")]
        public static void RenderShotProofs() => Render(true);

        [MenuItem("Vikram/Rough Cut/Render Scenes")]
        public static void RenderScenes() => Render(Option("-roughProof", "no") == "yes");
        /// <summary>One Unity start for both steps: new props, then the proof stills.</summary>
        public static void ImportPropsAndRenderShotProofs()
        {
            RoughCutImport.ImportProps();
            Render(true);
        }

        private static void Render(bool proof)
        {
            if (SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null)
                throw new InvalidOperationException("The rough cut needs graphics (run without -nographics).");
            string timelineFile = Path.Combine(RoughCutImport.RepoRoot, TimelinePath);
            if (!File.Exists(timelineFile))
                throw new FileNotFoundException("Run Production/tools/roughcut_timeline.py first.", timelineFile);
            var timeline = RoughCutJson.Obj(RoughCutJson.Parse(File.ReadAllText(timelineFile)));
            int fps = (int)timeline.Num("fps", 24);
            var manifest = RoughCutImport.ReadJson(RoughCutImport.ManifestPath);
            string visemes = AssetDatabase.LoadAssetAtPath<TextAsset>(VisemesAsset)?.text;
            var onlyScenes = List(Option("-roughScenes", ""));
            var onlyShots = List(Option("-roughShots", ""));
            var settings = new Settings
            {
                width = int.Parse(Option("-roughWidth", "1280"), CultureInfo.InvariantCulture),
                height = int.Parse(Option("-roughHeight", "720"), CultureInfo.InvariantCulture),
                staticStride = Mathf.Max(1, int.Parse(Option("-roughStatic", "2"), CultureInfo.InvariantCulture)),
                resume = Option("-roughResume", "no") == "yes",
                proof = proof,
                fps = fps,
            };

            bool async = ShaderUtil.allowAsyncCompilation;
            ShaderUtil.allowAsyncCompilation = false;
            int pixelLights = QualitySettings.pixelLightCount;
            float shadowDistance = QualitySettings.shadowDistance;
            int mipmapLimit = QualitySettings.globalTextureMipmapLimit;
            // Half-size textures: a full court of characters does not fit in memory at full size.
            QualitySettings.globalTextureMipmapLimit = int.Parse(Option("-roughMips", "1"), CultureInfo.InvariantCulture);
            QualitySettings.pixelLightCount = 8;
            QualitySettings.shadowDistance = 60f;
            try
            {
                foreach (var scene in RoughCutJson.Arr(timeline.Get("scenes")).Select(RoughCutJson.Obj))
                {
                    string sceneId = scene.Str("id");
                    if (onlyScenes.Count > 0 && !onlyScenes.Contains(sceneId)) continue;
                    string cues = SceneCues(visemes, sceneId);
                    string output = Path.Combine(RoughCutImport.RepoRoot, "Renders", "RoughCut",
                        proof ? "shot_proofs" : Path.Combine(sceneId, "frames"));
                    Directory.CreateDirectory(output);
                    int rendered = 0;
                    foreach (var shot in RoughCutJson.Arr(scene.Get("shots")).Select(RoughCutJson.Obj))
                    {
                        if (shot.Get("insert_film") != null) continue;
                        if (onlyShots.Count > 0 && !onlyShots.Contains(shot.Str("id"))) continue;
                        foreach (var setup in Setups(shot, fps))
                        {
                            try
                            {
                                rendered += RenderShot(scene, setup, manifest, cues, output, settings);
                            }
                            catch (Exception error) when (proof)
                            {
                                Debug.LogError($"VIKRAM ROUGHCUT FAILED {setup.Str("id")}: {error}"); // the other stills still help
                            }
                            // Reading the cast again from a slow disk costs a minute a setup, so it stays loaded within a
                            // scene unless RenderShot finds more than MemoryLimit in use.
                        }
                    }
                    EditorUtility.UnloadUnusedAssetsImmediate();
                    Debug.Log($"VIKRAM ROUGHCUT SCENE {sceneId}: {rendered} images -> {output}");
                }
            }
            finally
            {
                ShaderUtil.allowAsyncCompilation = async;
                QualitySettings.pixelLightCount = pixelLights;
                QualitySettings.globalTextureMipmapLimit = mipmapLimit;
                QualitySettings.shadowDistance = shadowDistance;
            }
        }

        private sealed class Settings
        {
            public int width, height, staticStride, fps;
            public bool resume, proof;
        }
        // ------------------------------------------------------------------------------------------ setups

        /// <summary>
        /// Splits a shot at its "cuts": [{"line": 2 | "at_s": 1.5, ...}]. Each cut starts just before that line and
        /// overrides the shot's own fields (camera, actors, set_props, ...); the frames of the shot do not change.
        /// </summary>
        private static List<Dictionary<string, object>> Setups(Dictionary<string, object> shot, int fps)
        {
            int first = (int)shot.Num("start_frame"), end = (int)shot.Num("end_frame_exclusive");
            var lines = shot.Items("lines").Select(RoughCutJson.Obj).ToList();
            var parts = new List<(int frame, Dictionary<string, object> cut)> { (first, new Dictionary<string, object>()) };
            foreach (var cut in shot.Items("cuts").Select(RoughCutJson.Obj))
            {
                int line = (int)cut.Num("line");
                int frame = line >= 1 && line <= lines.Count
                    ? (int)lines[line - 1].Num("start_frame") - 3
                    : first + Mathf.RoundToInt(cut.Num("at_s") * fps);
                if (frame <= parts[parts.Count - 1].frame || frame >= end)
                    throw new InvalidDataException($"{shot.Str("id")}: cut {parts.Count} is out of order or outside the shot");
                parts.Add((frame, cut));
            }
            var result = new List<Dictionary<string, object>>();
            for (int i = 0; i < parts.Count; i++)
            {
                var setup = new Dictionary<string, object>(shot);
                foreach (var pair in parts[i].cut)
                    if (pair.Key != "line" && pair.Key != "at_s") setup[pair.Key] = pair.Value;
                setup["id"] = shot.Str("id") + (i == 0 ? "" : ((char)('a' + i)).ToString());
                setup["start_frame"] = (double)parts[i].frame;
                setup["end_frame_exclusive"] = (double)(i + 1 < parts.Count ? parts[i + 1].frame : end);
                result.Add(setup);
            }
            return result;
        }

        // ------------------------------------------------------------------------------------------ shot

        private sealed class Held
        {
            public Transform item;
            public string prop;
            public bool left;
        }

        private sealed class Actor
        {
            public string id, pose, legs, state, attach;
            public object face, look, pointAt, handL, handR;
            public bool moves;
            public Transform root;      // wrapper: stands at the mark, faces +Z
            public Animator animator;
            public HumanPoseHandler handler;
            public HumanPose human;
            public float[] standMuscles;
            public Vector3 start, end, path;
            public Quaternion facing;
            public Transform mark;
            public readonly Dictionary<string, float> solved = new();
            public readonly List<Held> held = new();
            public readonly List<(int start, int end)> talk = new();
            public float phase, lookYaw, lookPitch;
            public bool looked;
            public readonly Dictionary<bool, (float wrist, float tips)> lap = new(); // cloth above the thigh, by left hand
        }

        private static int RenderShot(Dictionary<string, object> scene, Dictionary<string, object> shot,
            Dictionary<string, object> manifest, string cues, string output, Settings settings)
        {
            string shotId = shot.Str("id");
            string setName = shot.Str("set", scene.Str("set"));
            string time = shot.Str("time", scene.Str("time"));
            int first = (int)shot.Num("start_frame"), end = (int)shot.Num("end_frame_exclusive");
            if (end <= first) return 0;

            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            if (UnityEngine.Profiling.Profiler.GetTotalAllocatedMemoryLong() > MemoryLimit)
                EditorUtility.UnloadUnusedAssetsImmediate();
            RoughCutSet set = Instantiate(setName);
            string rig = set.ApplyTimeOfDay(time) ? time : (time == "dusk" && set.ApplyTimeOfDay("night") ? "night"
                : (set.ApplyTimeOfDay(set.timesOfDay[0].label) ? set.timesOfDay[0].label : time));
            Look(set.transform, time, setName);
            Hide(set, shot);
            if (setName == "Palace")
            {
                // The ghat and the town outside the palace windows come from SET_Town (same world map).
                RoughCutSet town = Instantiate("Town");
                town.lighting.gameObject.SetActive(false);
            }

            // ---- camera
            var cameraSpec = shot.Child("camera");
            Camera camera = SeriesBuildKit.ShotCamera(set.transform, 30f, false);
            camera.backgroundColor = set.Background(rig);
            if (time == "dusk") camera.backgroundColor = new Color(.27f, .18f, .22f);
            Color bg = camera.backgroundColor;
            if (time == "day" && bg.r > .75f && bg.g > .75f && bg.b > .75f) camera.backgroundColor = new Color(.6f, .72f, .86f);
            string setCamera = cameraSpec.Str("set_camera");
            if (setCamera.Length > 0)
            {
                Camera source = set.GetCamera(setCamera);
                if (source == null)
                    Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: no set camera '{setCamera}'");
                else
                {
                    camera.transform.SetPositionAndRotation(source.transform.position, source.transform.rotation);
                    camera.fieldOfView = source.fieldOfView;
                    camera.nearClipPlane = Mathf.Max(.03f, source.nearClipPlane);
                    camera.farClipPlane = Mathf.Max(200f, source.farClipPlane);
                }
            }
            else if (cameraSpec.Items("eye").Count == 3) camera.transform.position = Unity(cameraSpec.Vec("eye"));

            var sight = new Sight(set.transform);
            var rigging = new Rig { shotId = shotId };

            // ---- cast and props
            var castRoot = new GameObject("Cast").transform;
            var actors = new List<Actor>();
            foreach (var spec in shot.Items("actors").Select(RoughCutJson.Obj))
                actors.AddRange(Place(spec, set, manifest, castRoot, shotId));
            var lines = shot.Items("lines").Select(RoughCutJson.Obj).ToList();
            foreach (Actor actor in actors)
            {
                actor.facing = Facing(actor, actor.start, set, actors, camera, setCamera.Length > 0);
                actor.root.SetPositionAndRotation(actor.start, actor.facing);
                ApplyState(actor);
                foreach (var line in lines.Where(l => l.Str("speaker") == actor.id))
                    actor.talk.Add(((int)line.Num("start_frame"), (int)line.Num("end_frame_exclusive")));
            }
            List<Placed> placed = PlaceSetProps(shot, set, castRoot, shotId);

            DialogueLipSync lips = null;
            if (!string.IsNullOrEmpty(cues))
            {
                try { lips = new DialogueLipSync(castRoot.gameObject, cues); }
                catch (ArgumentException) { lips = null; }
            }

            foreach (string key in new[] { "near", "over" })
                if (cameraSpec.Str(key).Length > 0 && actors.All(a => a.id != cameraSpec.Str(key)))
                    Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: camera {key} '{cameraSpec.Str(key)}' is not in the shot");
            Light fill = Fill(camera, time);

            // ---- what moves in this shot decides how often a new frame is drawn
            float push = cameraSpec.Num("push");
            bool follow = cameraSpec.Bool("follow");
            bool speaking = actors.Any(a => a.talk.Any(l => l.start < end && l.end > first));
            bool moving = push != 0f || follow || actors.Any(a => a.moves || a.pose == "gesture" || a.pose == "laugh" || a.pose == "scoop")
                || placed.Any(p => p.to != p.from || p.flicker > 0f || p.lightFrom >= 0f);
            int stride = speaking || moving ? 1 : settings.staticStride;

            var skins = new BakedSkinning(castRoot.gameObject);
            var target = RenderTexture.GetTemporary(settings.width, settings.height, 24, RenderTextureFormat.ARGB32,
                RenderTextureReadWrite.Default, 2);
            var image = new Texture2D(settings.width, settings.height, TextureFormat.RGB24, false);
            int written = 0;
            try
            {
                IEnumerable<int> frames = settings.proof ? new[] { (first + end - 1) / 2 } : Enumerable.Range(first, end - first);
                bool warmed = false;
                string last = null;
                foreach (int frame in frames)
                {
                    string file = settings.proof
                        ? Path.Combine(output, $"{shotId}.png")
                        : Path.Combine(output, $"frame_{frame:D5}.png");
                    if (!settings.proof && settings.resume && File.Exists(file)) { last = file; continue; }
                    if (!settings.proof && last != null && (frame - first) % stride != 0)
                    {
                        File.Copy(last, file, true);
                        continue;
                    }
                    float shotT = (frame - first) / (float)Mathf.Max(1, end - first - 1);
                    float seconds = frame / (float)settings.fps;

                    void PoseAll()
                    {
                        foreach (Actor actor in actors.Where(a => a.attach == null))
                            Animate(actor, shotT, frame, seconds, actors, set, camera);
                        foreach (Actor actor in actors.Where(a => a.attach != null))
                            Animate(actor, shotT, frame, seconds, actors, set, camera);
                        foreach (Actor rider in actors.Where(a => a.attach != null))
                            HookArms(actors.FirstOrDefault(a => a.id == rider.attach), rider);
                    }

                    MoveProps(placed, shotT, seconds);
                    PoseAll();
                    if (!warmed)
                    {
                        // Looks and hands aim at other people and at the lens, so settle everyone twice.
                        Compose(camera, cameraSpec, actors, set, sight, rigging);
                        foreach (Actor actor in actors) actor.looked = false;
                        PoseAll();
                        Compose(camera, cameraSpec, actors, set, sight, rigging);
                        AimFill(fill, rigging, time, setName, actors.Count > 0, cameraSpec.Num("key", 1f));
                    }
                    lips?.Apply(seconds);
                    Vector3 ride = follow && rigging.subject != null ? rigging.subject.path - rigging.subjectPath : Vector3.zero;
                    Vector3 eye = Vector3.LerpUnclamped(rigging.eye, rigging.aim, push * Ease(shotT)) + ride;
                    camera.transform.SetPositionAndRotation(eye, rigging.rotation);
                    skins.UpdateGeometry();
                    if (!warmed)
                    {
                        camera.targetTexture = target;
                        camera.Render(); // shaders and shadows settle on the first draw
                        warmed = true;
                    }
                    Draw(camera, target, image, file);
                    last = file;
                    written++;
                }
            }
            finally
            {
                camera.targetTexture = null;
                skins.Dispose();
                foreach (Actor actor in actors) actor.handler?.Dispose();
                footHeights.Clear();
                RenderTexture.ReleaseTemporary(target);
                Object.DestroyImmediate(image);
            }
            Debug.Log($"VIKRAM ROUGHCUT SHOT {shotId}: {setName}/{rig}, {actors.Count} actors, {placed.Count} set props, " +
                $"frames {first}-{end - 1}, {written} drawn (stride {stride}), in frame: {InFrame(camera, actors)}; " +
                $"camera yaw {rigging.yawOffset:0} side {rigging.side:0}, {sight.CutCount} set meshes cut away");
            return written;
        }

        private static RoughCutSet Instantiate(string setName)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{RoughCutImport.Prefabs}/Sets/SET_{setName}.prefab");
            if (prefab == null) throw new FileNotFoundException($"Import the rough-cut sets first (SET_{setName}.prefab).");
            return ((GameObject)PrefabUtility.InstantiatePrefab(prefab)).GetComponent<RoughCutSet>();
        }

        private static void Draw(Camera camera, RenderTexture target, Texture2D image, string path)
        {
            RenderTexture prior = RenderTexture.active;
            camera.targetTexture = target;
            camera.Render();
            RenderTexture.active = target;
            image.ReadPixels(new Rect(0, 0, target.width, target.height), 0, 0, false);
            RenderTexture.active = prior;
            File.WriteAllBytes(path, image.EncodeToPNG());
        }

        private static void CutAwayForSetCamera(Camera camera, List<Actor> actors, Sight sight)
        {
            Vector3 eye = camera.transform.position;
            foreach (Actor actor in actors.Where(a => !a.id.StartsWith("Crowd", StringComparison.Ordinal)))
            {
                if (actor.animator == null) continue;
                Transform head = actor.animator.GetBoneTransform(HumanBodyBones.Head);
                Transform chest = actor.animator.GetBoneTransform(HumanBodyBones.Chest) ?? actor.animator.GetBoneTransform(HumanBodyBones.Spine);
                foreach (Transform bone in new[] { head, chest })
                {
                    if (bone == null) continue;
                    Vector3 v = camera.WorldToViewportPoint(bone.position);
                    if (v.z <= 0f || v.x < -.1f || v.x > 1.1f || v.y < -.1f || v.y > 1.1f) continue;
                    sight.CutAway(eye, bone.position, bone.position);
                }
            }
        }
        /// <summary>Whose face is inside the picture, for the log (crowds are counted).</summary>
        private static string InFrame(Camera camera, IEnumerable<Actor> actors)
        {
            var seen = new List<string>();
            int crowd = 0;
            foreach (Actor actor in actors)
            {
                Vector3 v = camera.WorldToViewportPoint(Face(actor));
                if (v.z <= 0f || v.x < 0f || v.x > 1f || v.y < 0f || v.y > 1f) continue;
                if (IsCrowd(actor)) crowd++;
                else seen.Add($"{actor.id} ({v.x:0.00}, {v.y:0.00})");
            }
            if (crowd > 0) seen.Add($"{crowd} of the crowd");
            return seen.Count > 0 ? string.Join(", ", seen) : "nobody";
        }

        private static bool IsCrowd(Actor actor) => actor.id.StartsWith("Crowd", StringComparison.Ordinal);

        /// <summary>Hides set meshes by name ("hide" of the shot). The stand-in legs behind the cloth always go: Betal is real now.</summary>
        private static void Hide(RoughCutSet set, Dictionary<string, object> shot)
        {
            var names = shot.Items("hide").OfType<string>().Append("Heels").ToList();
            foreach (MeshRenderer r in set.GetComponentsInChildren<MeshRenderer>())
                if (names.Any(n => r.name.IndexOf(n, StringComparison.OrdinalIgnoreCase) >= 0)) r.enabled = false;
        }

        private static void Look(Transform parent, string time, string setName)
        {
            // The palace interiors (interrogation room, darbar) read too dark at the exterior exposures.
            bool palace = setName == "Palace";
            float exposure = palace ? (time == "morning" ? 1.25f : 1.75f)
                : time switch { "night" => 1.75f, "dusk" => 1.6f, "evening" => .7f, _ => .15f };
            string key = palace ? "palace_" + time : time;
            string folder = RoughCutImport.Root + "/Proofs";
            ProjectSetup.EnsureFolder(folder);
            var profile = SeriesBuildKit.Profile($"{folder}/RoughCut_Look_{key}.asset", p =>
                SeriesBuildKit.FilmLook(p, exposure, 8f, 4f, new Color(.45f, .5f, .6f), new Color(.66f, .56f, .45f), .25f, .2f, .05f,
                    time == "night" ? -6f : time == "dusk" ? 4f : 3f));
            SeriesBuildKit.MakeVolume("Rough-cut look", parent, profile, 10f);
            if (time == "night" || time == "dusk")
            {
                // Rough-cut readability: lift the moonlit ambient so the blockout reads.
                RenderSettings.ambientSkyColor += new Color(.07f, .09f, .14f);
                RenderSettings.ambientEquatorColor += new Color(.05f, .055f, .07f);
            }
            if (time == "dusk")
            {
                RenderSettings.ambientSkyColor += new Color(.12f, .06f, .02f);
                RenderSettings.ambientEquatorColor += new Color(.1f, .05f, .02f);
            }
        }

        // ------------------------------------------------------------------------------------------ placement

        private static readonly Vector2[] CrowdOffsets =
        {
            new(0f, 0f), new(.9f, 1.2f), new(-1f, .8f), new(.3f, -1.1f), new(1.8f, .2f), new(-1.9f, -.3f), new(.8f, 2.3f), new(-.9f, 2.1f),
        };

        private static IEnumerable<Actor> Place(Dictionary<string, object> spec, RoughCutSet set, Dictionary<string, object> manifest,
            Transform parent, string shotId)
        {
            string id = spec.Str("id");
            string markId = spec.Str("mark");
            var character = manifest.Child("characters").Child(id);
            string single = character.Str("default", id);
            var variants = spec.Items("cast").OfType<string>().ToList();
            if (variants.Count == 0) variants = RoughCutJson.Arr(character.Get("variants")).OfType<string>().ToList();
            if (variants.Count == 0) variants.Add(single);
            Vector3 offset = Unity(spec.Vec("offset"));
            Transform mark = markId.Length > 0 ? set.Mark(markId) : null;
            bool attached = spec.Str("attach").Length > 0;
            Vector3? origin = spec.Items("at").Count == 3 ? Unity(spec.Vec("at")) : mark != null ? mark.position + offset
                : attached ? Vector3.zero : (Vector3?)null;

            var placements = new List<(string cast, string name, Vector3 position)>();
            var spots = spec.Items("spots");
            if (spots.Count > 0)
            {
                for (int i = 0; i < spots.Count; i++)
                    placements.Add((variants[i % variants.Count], $"{id}_{i + 1:D2}", Coordinates(spots[i]) ?? Vector3.zero));
            }
            else if (origin == null)
                Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: no place for {id} (mark '{markId}')");
            else if (id == "Crowd")
            {
                for (int i = 0; i < CrowdOffsets.Length; i++)
                    placements.Add((variants[i % variants.Count], $"Crowd_{i + 1:D2}",
                        origin.Value + Unity(new Vector3(CrowdOffsets[i].x, CrowdOffsets[i].y, 0f))));
            }
            else
                placements.Add((spec.Items("cast").Count > 0 ? variants[0] : single, id, origin.Value));

            foreach (var (cast, name, position) in placements)
            {
                GameObject wrapper = Spawn(cast, name, parent);
                if (wrapper == null) continue;
                string pose = spec.Str("pose", "stand");
                var actor = new Actor
                {
                    id = name,
                    pose = pose,
                    legs = spec.Str("legs", pose switch
                    {
                        "sit" or "tie_ankle" or "offer_page" => "sit",
                        "sit_ground" or "kneel" or "carried" or "climb" => pose,
                        _ => "stand",
                    }),
                    state = spec.Str("state"),
                    attach = attached ? spec.Str("attach") : null,
                    face = spec.Get("face"),
                    look = spec.Get("look"),
                    pointAt = spec.Get("point_at"),
                    handL = spec.Get("hand_l"),
                    handR = spec.Get("hand_r"),
                    root = wrapper.transform,
                    animator = wrapper.GetComponentInChildren<Animator>(),
                    mark = mark,
                    start = position,
                    phase = Hash(name) % 1000 / 1000f * Mathf.PI * 2f,
                };
                actor.end = actor.path = actor.start;
                var move = spec.Child("move_to");
                if (move.Count > 0)
                {
                    Vector3? goal = Coordinates(move.Get("at")) ?? set.Mark(move.Str("mark"))?.position;
                    if (goal == null) Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: {name} has nowhere to move to");
                    else actor.end = Vector3.Lerp(actor.start, goal.Value, move.Num("fraction", 1f));
                    actor.moves = (actor.end - actor.start).sqrMagnitude > .01f;
                }
                if (actor.animator != null && actor.animator.avatar != null && actor.animator.avatar.isHuman)
                {
                    actor.handler = new HumanPoseHandler(actor.animator.avatar, actor.animator.transform);
                    actor.human = new HumanPose();
                    actor.handler.GetHumanPose(ref actor.human);
                    RoughCutImport.Stand(ref actor.human);
                    actor.standMuscles = (float[])actor.human.muscles.Clone();
                    foreach (var (key, left) in new[] { ("prop", false), ("prop_l", true) })
                        if (spec.Str(key).Length > 0) AttachProp(actor, spec.Str(key), left);
                }
                yield return actor;
            }
        }

        /// <summary>A name hash that is the same in every run, so a rerendered shot moves like the first one.</summary>
        private static int Hash(string text) => text.Aggregate(17, (h, c) => (h * 31 + c) & 0x7fffffff);

        /// <summary>Blender axes (x east, y north, z up) to Unity (x, z, y).</summary>
        private static Vector3 Unity(Vector3 blender) => new(blender.x, blender.z, blender.y);

        /// <summary>A Blender world position written as [x, y] or [x, y, z].</summary>
        private static Vector3? Coordinates(object value)
        {
            var a = RoughCutJson.Arr(value);
            return a.Count < 2 ? null
                : Unity(new Vector3((float)(double)a[0], (float)(double)a[1], a.Count > 2 ? (float)(double)a[2] : 0f));
        }

        /// <summary>A point in the shot: coordinates, an actor (the face), a mark, the lens, {"at"}, or {"actor", "bone", "offset"}.</summary>
        private static Vector3? Point(object value, List<Actor> actors, RoughCutSet set, Camera camera)
        {
            if (value is string name)
            {
                if (name == "camera") return camera.transform.position;
                Actor actor = actors.FirstOrDefault(a => a.id == name);
                return actor != null ? Face(actor) : set.Mark(name)?.position;
            }
            if (value is Dictionary<string, object> spec)
            {
                if (spec.Get("at") != null) return Coordinates(spec.Get("at"));
                Actor actor = actors.FirstOrDefault(a => a.id == spec.Str("actor"));
                if (actor?.animator == null || !Enum.TryParse(spec.Str("bone"), out HumanBodyBones bone)) return null;
                Transform t = actor.animator.GetBoneTransform(bone);
                return t != null ? t.position + Unity(spec.Vec("offset")) : (Vector3?)null;
            }
            return Coordinates(value);
        }

        /// <summary>The middle of the face; the head bone itself sits at the base of the skull.</summary>
        private static Vector3 Face(Actor actor)
        {
            Transform head = actor.animator != null ? actor.animator.GetBoneTransform(HumanBodyBones.Head) : null;
            return head != null ? head.position + Vector3.up * .1f : actor.root.position + Vector3.up;
        }

        private static GameObject Spawn(string cast, string name, Transform parent)
        {
            GameObject wrapper = RoughCutProofs.Spawn(cast, parent);
            if (wrapper != null) wrapper.name = name;
            return wrapper;
        }
        private static Quaternion Facing(Actor actor, Vector3 from, RoughCutSet set, List<Actor> actors, Camera camera, bool aimed)
        {
            Vector3? target = null;
            switch (actor.face)
            {
                case double yaw: // compass bearing: 0 north (+Y in Blender), 90 east
                    return Quaternion.Euler(0f, (float)yaw, 0f);
                case List<object> point:
                    target = Coordinates(point);
                    break;
                case string name when name == "camera":
                    target = camera.transform.position;
                    break;
                case string name:
                    target = actors.FirstOrDefault(a => a.id == name && a != actor)?.start ?? set.Mark(name)?.position;
                    break;
            }
            if (target == null && actor.moves) target = actor.end + (actor.end - actor.start) * 10f;
            if (target == null && !aimed && actor.mark != null)
            {
                Vector3 f = actor.mark.forward;
                f.y = 0f;
                if (f.sqrMagnitude > 1e-4f) return Quaternion.LookRotation(f, Vector3.up);
            }
            if (target == null)
            {
                // Staging for a set camera: face the nearest principal actor, opened a little towards the lens
                // (crowds simply watch the principals).
                bool crowd = actor.id.StartsWith("Crowd", StringComparison.Ordinal);
                Actor other = actors.Where(a => a != actor && a.attach == null && a.id != "Horse"
                        && !a.id.StartsWith("Crowd", StringComparison.Ordinal) && (a.start - from).sqrMagnitude > .25f)
                    .OrderBy(a => (a.start - from).sqrMagnitude).FirstOrDefault();
                if (other != null)
                {
                    Vector3 toOther = other.start - from, toCamera = camera.transform.position - from;
                    toOther.y = toCamera.y = 0f;
                    Vector3 blend = toOther.normalized + (crowd ? .25f : .6f) * toCamera.normalized;
                    if (blend.sqrMagnitude > 1e-4f) return Quaternion.LookRotation(blend, Vector3.up);
                }
                target = camera.transform.position;
            }
            Vector3 d = target.Value - from;
            d.y = 0f;
            return d.sqrMagnitude > 1e-4f ? Quaternion.LookRotation(d, Vector3.up) : actor.root.rotation;
        }

        private static void ApplyState(Actor actor)
        {
            bool swollen = actor.state == "ankle_swollen" || actor.state == "ankle_wrapped";
            foreach (var skin in actor.root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
            {
                Mesh mesh = skin.sharedMesh;
                if (mesh == null) continue;
                int index = mesh.GetBlendShapeIndex("STATE_RightAnkleSwelling");
                if (index >= 0) skin.SetBlendShapeWeight(index, swollen ? 100f : 0f);
            }
            foreach (Transform node in actor.root.GetComponentsInChildren<Transform>(true))
            {
                if (node.name.IndexOf("ankle_wrap", StringComparison.OrdinalIgnoreCase) >= 0)
                    node.gameObject.SetActive(actor.state == "ankle_wrapped");
                if (node.name.IndexOf("Jute", StringComparison.OrdinalIgnoreCase) >= 0 && actor.id == "Nandu")
                    node.gameObject.SetActive(actor.pose == "hands_bound");
            }
        }

        private static void AttachProp(Actor actor, string prop, bool left)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{RoughCutImport.Prefabs}/Props/{prop}.prefab");
            Transform hand = actor.animator.GetBoneTransform(left ? HumanBodyBones.LeftHand : HumanBodyBones.RightHand);
            if (prefab == null || hand == null)
            {
                Debug.LogWarning($"VIKRAM ROUGHCUT: cannot give prop '{prop}' to {actor.id}");
                return;
            }
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            instance.name = $"{actor.id} prop {prop}";
            instance.transform.SetParent(hand, false); // placed after every pose (PlaceHeld)
            actor.held.Add(new Held { item = instance.transform, prop = prop, left = left });
        }

        // ------------------------------------------------------------------------------------------ set props

        private sealed class Placed
        {
            public Transform item;
            public Vector3 from, to;
            public float start, stop = 1f;
            public bool linear;
            public Light light;
            public float intensity, lightFrom = -1f, flicker;
        }

        /// <summary>
        /// "set_props": [{"prop", "at" | "mark" + "offset", "face" [x, y] | "yaw", "tilt" [pitch, roll], "scale",
        /// "to" [x, y, z], "linear", "window" [t0, t1], "light" {"color", "range", "intensity", "offset", "from", "flicker"}}].
        /// Positions are Blender metres; "prop" may be left out for a light on its own.
        /// </summary>
        private static List<Placed> PlaceSetProps(Dictionary<string, object> shot, RoughCutSet set, Transform parent, string shotId)
        {
            var result = new List<Placed>();
            foreach (var spec in shot.Items("set_props").Select(RoughCutJson.Obj))
            {
                string prop = spec.Str("prop");
                Vector3? at = Coordinates(spec.Get("at")) ?? (set.Mark(spec.Str("mark")) is { } mark ? mark.position + Unity(spec.Vec("offset")) : (Vector3?)null);
                if (at == null)
                {
                    Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: no place for prop '{prop}'");
                    continue;
                }
                var item = new GameObject($"set prop {prop}").transform;
                item.SetParent(parent, false);
                if (prop.Length > 0)
                {
                    var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{RoughCutImport.Prefabs}/Props/{prop}.prefab");
                    if (prefab == null)
                    {
                        Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: no prefab for prop '{prop}'");
                        continue;
                    }
                    ((GameObject)PrefabUtility.InstantiatePrefab(prefab)).transform.SetParent(item, false);
                }
                float yaw = spec.Num("yaw");
                if (Coordinates(spec.Get("face")) is { } goal)
                    yaw = Mathf.Atan2(goal.x - at.Value.x, goal.z - at.Value.z) * Mathf.Rad2Deg;
                var tilt = spec.Items("tilt");
                item.rotation = Quaternion.Euler(tilt.Count > 0 ? (float)(double)tilt[0] : 0f, yaw, tilt.Count > 1 ? (float)(double)tilt[1] : 0f);
                item.localScale = Vector3.one * spec.Num("scale", 1f);
                var placed = new Placed { item = item, from = at.Value, to = Coordinates(spec.Get("to")) ?? at.Value, linear = spec.Bool("linear") };
                var window = spec.Items("window");
                if (window.Count == 2) (placed.start, placed.stop) = ((float)(double)window[0], (float)(double)window[1]);
                var glow = spec.Child("light");
                if (glow.Count > 0)
                {
                    var go = new GameObject("light");
                    go.transform.SetParent(item, false);
                    go.transform.position = item.position + Unity(glow.Vec("offset"));
                    placed.light = go.AddComponent<Light>();
                    placed.light.type = LightType.Point;
                    placed.light.color = glow.Col("color", Color.white);
                    placed.light.range = glow.Num("range", 5f);
                    placed.light.intensity = placed.intensity = glow.Num("intensity", 1f);
                    placed.light.shadows = LightShadows.None;
                    placed.lightFrom = glow.Get("from") != null ? glow.Num("from") : -1f;
                    placed.flicker = glow.Num("flicker");
                }
                item.position = placed.from;
                result.Add(placed);
            }
            return result;
        }

        private static void MoveProps(List<Placed> placed, float shotT, float seconds)
        {
            foreach (Placed p in placed)
            {
                float t = Mathf.Clamp01((shotT - p.start) / Mathf.Max(.001f, p.stop - p.start));
                p.item.position = Vector3.Lerp(p.from, p.to, p.linear ? t : Ease(t));
                if (p.light == null) continue;
                float level = p.lightFrom >= 0f ? Mathf.Lerp(p.lightFrom, p.intensity, Ease(t)) : p.intensity;
                p.light.intensity = level * (1f + p.flicker * (.6f * Mathf.Sin(seconds * 11f) + .4f * Mathf.Sin(seconds * 23.7f + 1f)));
            }
        }

        // ------------------------------------------------------------------------------------------ poses

        // Legs are joint angles in degrees (thigh pitch forward from straight down, knee bend), solved to muscle values
        // per actor. Arms are hand targets, measured from the shoulder in arm lengths: x outwards, y up, z forward; null
        // keeps the arm hanging. So a pose looks the same on every body.
        private sealed class Pose
        {
            public float thighL, thighR, kneeL = 3f, kneeR = 3f, spread;
            public Vector3? handL, handR;
            public float lean, headPitch, headTilt; // degrees; forward and down are positive
            public float bounce;
            public bool pointing, onKnees;
            public string ground = "feet";  // feet, seat, floor, knees, none
        }

        private static Pose PoseFor(Actor actor, float seconds, float travelled)
        {
            var p = new Pose();
            float wave = Mathf.Sin(seconds * 2.3f + actor.phase), slow = Mathf.Sin(seconds * 1.1f + actor.phase);
            switch (actor.legs)
            {
                case "sit": p.thighL = 80f; p.thighR = 84f; p.kneeL = 82f; p.kneeR = 74f; p.spread = .15f; p.ground = "seat"; break;
                case "sit_ground": p.thighL = p.thighR = 70f; p.kneeL = p.kneeR = 140f; p.spread = .75f; p.ground = "floor"; p.lean = 6f; break;
                case "kneel": p.thighL = p.thighR = 8f; p.kneeL = p.kneeR = 95f; p.ground = "knees"; break;
                case "ride": p.thighL = p.thighR = 48f; p.kneeL = p.kneeR = 62f; p.spread = .62f; p.ground = "seat"; break;
                case "carried": p.thighL = p.thighR = 74f; p.kneeL = p.kneeR = 86f; p.spread = .5f; p.ground = "none"; break;
                case "climb": p.thighR = 65f; p.kneeR = 85f; break;
            }
            switch (actor.pose)
            {
                case "sit": case "sit_ground": p.onKnees = true; break;
                case "kneel": p.handL = p.handR = new Vector3(.02f, -.72f, .5f); p.lean += 12f; break;
                case "read": p.handL = p.handR = new Vector3(-.09f, -.48f, .62f); p.headPitch = 26f; p.lean += 3f; break;
                case "write":
                    p.handL = new Vector3(-.12f, -.55f, .60f);
                    p.handR = new Vector3(-.20f + .03f * Mathf.Sin(seconds * 6f), -.44f, .64f);
                    p.headPitch = 30f; p.lean += 7f;
                    break;
                case "hold": p.handL = p.handR = new Vector3(-.20f, -.50f, .58f); break;       // something in both hands
                case "hold_one": p.handR = new Vector3(-.02f, -.55f, .60f); break;             // something in the right hand
                case "show": p.handR = new Vector3(.05f, -.08f, .78f); break;                  // holds a prop up for the court
                case "point": p.handR = new Vector3(.10f, -.04f, .98f); p.pointing = true; break;
                case "gesture": p.handR = new Vector3(.24f + .05f * wave, -.34f + .10f * slow, .66f); break;
                case "preach":                                                                  // both arms open to the crowd
                    p.handL = new Vector3(.50f, -.18f + .08f * wave, .52f); p.handR = new Vector3(.50f, -.12f + .08f * slow, .52f);
                    p.headPitch = -5f;
                    break;
                case "plead": p.handL = p.handR = new Vector3(-.31f, -.36f, .52f); p.headPitch = 6f; p.lean += 5f; break;
                case "hide_wrist": p.handR = new Vector3(-.16f, -.55f, .52f); p.headPitch = 14f; break; // left hand: HoldWrist
                case "reach_up": p.handL = p.handR = new Vector3(0f, .80f, .45f); p.headPitch = -20f; break;
                case "touch": p.handR = new Vector3(-.05f, -.10f, .92f); p.lean += 5f; break;
                case "climb": p.handL = new Vector3(0f, .70f, .50f); p.handR = new Vector3(0f, .88f, .35f); p.headPitch = -18f; break;
                case "scoop": p.handR = new Vector3(-.05f, -.80f + .16f * wave, .52f + .10f * slow); p.lean += 16f; p.headPitch = 16f; break;
                case "tie_ankle": p.lean += 30f; p.headPitch = 18f; break;
                case "offer_page": p.handR = new Vector3(-.05f, -.24f, .90f); p.lean += 4f; break;
                case "laugh":
                    p.handL = p.handR = new Vector3(-.22f, -.66f, .42f);
                    p.lean += 4f + 5f * Mathf.Sin(seconds * 7f + actor.phase); p.headPitch = -9f;
                    p.bounce = .012f * Mathf.Abs(Mathf.Sin(seconds * 7f + actor.phase));
                    break;
                case "carry": p.lean += 20f; break;
            }
            if (actor.moves && actor.legs == "stand") Gait(actor, p, seconds, travelled);
            // Breathing and a slow weight shift keep held poses alive.
            p.lean += .7f * Mathf.Sin(seconds * 1.6f + actor.phase);
            p.headTilt += 1.6f * Mathf.Sin(seconds * .5f + actor.phase);
            return p;
        }

        /// <summary>Steps matched to the distance covered, so the feet do not skate.</summary>
        private static void Gait(Actor actor, Pose p, float seconds, float travelled)
        {
            const float turn = Mathf.PI * 2f;
            switch (actor.pose)
            {
                case "run":
                {
                    float step = travelled / 2.3f * turn + actor.phase;
                    p.thighL = 12f + 42f * Mathf.Sin(step); p.thighR = 12f - 42f * Mathf.Sin(step);
                    p.kneeL = 22f + 75f * Mathf.Max(0f, Mathf.Cos(step)); p.kneeR = 22f + 75f * Mathf.Max(0f, -Mathf.Cos(step));
                    p.handL = new Vector3(.06f, -.62f, .30f - .42f * Mathf.Sin(step));
                    p.handR = new Vector3(.06f, -.62f, .30f + .42f * Mathf.Sin(step));
                    p.lean = 14f; p.bounce = .05f * Mathf.Abs(Mathf.Sin(step));
                    break;
                }
                case "hop": // on the good left foot
                {
                    float beat = Mathf.Abs(Mathf.Sin(travelled / .55f * Mathf.PI));
                    p.thighL = 6f + 12f * (1f - beat); p.kneeL = 10f + 26f * (1f - beat);
                    p.thighR = 38f; p.kneeR = 82f; p.bounce = .11f * beat; p.lean = 6f;
                    p.handL = new Vector3(.62f, -.30f + .14f * beat, .30f); p.handR = new Vector3(.62f, -.22f - .12f * beat, .30f);
                    break;
                }
                default:
                {
                    float step = travelled / 1.35f * turn + actor.phase;
                    p.thighL = 4f + 21f * Mathf.Sin(step); p.thighR = 4f - 21f * Mathf.Sin(step);
                    p.kneeL = 7f + 38f * Mathf.Max(0f, Mathf.Cos(step)); p.kneeR = 7f + 38f * Mathf.Max(0f, -Mathf.Cos(step));
                    p.bounce = .015f * Mathf.Abs(Mathf.Cos(step));
                    p.handL ??= new Vector3(.10f, -.93f, .06f - .26f * Mathf.Sin(step));
                    p.handR ??= new Vector3(.10f, -.93f, .06f + .26f * Mathf.Sin(step));
                    break;
                }
            }
        }

        private static void Animate(Actor actor, float shotT, int frame, float seconds, List<Actor> actors, RoughCutSet set, Camera camera)
        {
            float t = !actor.moves ? 0f : actor.pose is "run" or "hop" || actor.legs != "stand" ? shotT : Mathf.Lerp(shotT, Ease(shotT), .35f);
            Vector3 position = actor.path = Vector3.Lerp(actor.start, actor.end, t);
            if (actor.handler == null)
            {
                actor.root.position = position;
                return;
            }
            Pose p = PoseFor(actor, seconds, (actor.end - actor.start).magnitude * t);
            actor.root.SetPositionAndRotation(position, actor.facing);

            float[] m = actor.human.muscles;
            Array.Copy(actor.standMuscles, m, m.Length);
            Set(m, "Left Upper Leg In-Out", .05f + p.spread);
            Set(m, "Right Upper Leg In-Out", .05f + p.spread);
            Set(m, "Left Upper Leg Front-Back", Solve(actor, "Left Upper Leg Front-Back", Thigh, HumanBodyBones.LeftUpperLeg, p.thighL));
            Set(m, "Right Upper Leg Front-Back", Solve(actor, "Right Upper Leg Front-Back", Thigh, HumanBodyBones.RightUpperLeg, p.thighR));
            Set(m, "Left Lower Leg Stretch", Solve(actor, "Left Lower Leg Stretch", Bend, HumanBodyBones.LeftLowerLeg, p.kneeL));
            Set(m, "Right Lower Leg Stretch", Solve(actor, "Right Lower Leg Stretch", Bend, HumanBodyBones.RightLowerLeg, p.kneeR));
            if (p.pointing)
                foreach (string finger in new[] { "Index", "Middle", "Ring", "Little" })
                    for (int j = 1; j <= 3; j++)
                        Set(m, $"Right {finger} {j} Stretched", finger == "Index" ? .85f : -.75f);
            actor.handler.SetHumanPose(ref actor.human);

            Animator an = actor.animator;
            Quaternion turn = actor.root.rotation;
            foreach (HumanBodyBones bone in new[] { HumanBodyBones.Spine, HumanBodyBones.Chest })
            {
                Transform b = an.GetBoneTransform(bone);
                if (b != null) b.rotation = turn * Quaternion.Euler(p.lean * .5f, 0f, 0f) * Quaternion.Inverse(turn) * b.rotation;
            }
            Ground(actor, p, actors);
            Arms(actor, p, frame, seconds, actors, set, camera);
            LookAround(actor, p, frame, seconds, actors, set, camera);
            PlaceHeld(actor);
        }

        // ------------------------------------------------------------------------------------------ arms

        /// <summary>0..1 while the actor speaks, eased at both ends.</summary>
        private static float Talking(Actor actor, int frame)
        {
            float best = 0f;
            foreach (var (start, end) in actor.talk)
                best = Mathf.Max(best, Mathf.Min(Mathf.Clamp01((frame - start + 5) / 9f), Mathf.Clamp01((end + 7 - frame) / 9f)));
            return Ease(best);
        }

        private static Transform Hand(Actor actor, bool left) =>
            actor.animator.GetBoneTransform(left ? HumanBodyBones.LeftHand : HumanBodyBones.RightHand);

        private static void Arms(Actor actor, Pose p, int frame, float seconds, List<Actor> actors, RoughCutSet set, Camera camera)
        {
            Animator an = actor.animator;
            Actor carrier = actor.attach != null ? actors.FirstOrDefault(a => a.id == actor.attach) : null;
            foreach (bool left in new[] { false, true })
            {
                Transform upper = an.GetBoneTransform(left ? HumanBodyBones.LeftUpperArm : HumanBodyBones.RightUpperArm);
                Transform lower = an.GetBoneTransform(left ? HumanBodyBones.LeftLowerArm : HumanBodyBones.RightLowerArm);
                Transform hand = Hand(actor, left);
                if (upper == null || lower == null || hand == null) continue;
                float length = Vector3.Distance(upper.position, lower.position) + Vector3.Distance(lower.position, hand.position);
                Vector3 side = actor.root.right * (left ? -1f : 1f), forward = actor.root.forward;
                Vector3 World(Vector3 v) => upper.position + length * (side * v.x + Vector3.up * v.y + forward * v.z);

                Vector3? goal = null, thigh = null;
                object asked = left ? actor.handL : actor.handR;
                Vector3? preset = left ? p.handL : p.handR;
                if (asked is List<object> own && own.Count == 3)
                    goal = World(new Vector3((float)(double)own[0], (float)(double)own[1], (float)(double)own[2]));
                else if (asked != null) goal = Point(asked, actors, set, camera);
                else if (p.pointing && !left && actor.pointAt != null && Point(actor.pointAt, actors, set, camera) is { } spot)
                    goal = upper.position + (spot - upper.position).normalized * length * .97f;
                else if (carrier?.animator != null)
                {
                    Transform chest = carrier.animator.GetBoneTransform(HumanBodyBones.Chest) ?? carrier.animator.GetBoneTransform(HumanBodyBones.Spine);
                    goal = actor.held.Any(h => h.left == left)
                        ? Face(carrier) + side * .30f + forward * .34f - Vector3.up * .10f
                        : chest.position + forward * .20f + side * .06f + Vector3.up * .10f;
                }
                else if (preset != null) goal = World(preset.Value);
                else if (p.onKnees || actor.legs is "sit" or "ride" && actor.pose != "tie_ankle")
                {
                    Transform knee = an.GetBoneTransform(left ? HumanBodyBones.LeftLowerLeg : HumanBodyBones.RightLowerLeg);
                    Transform hip = an.GetBoneTransform(left ? HumanBodyBones.LeftUpperLeg : HumanBodyBones.RightUpperLeg);
                    var (wrist, tips) = ClothTop(actor, left, hip.position, knee.position);
                    goal = Vector3.Lerp(hip.position, knee.position, .60f) + Vector3.up * (wrist + .04f);
                    thigh = knee.position + Vector3.up * (tips + .045f) - goal.Value;
                }
                if (actor.pose == "tie_ankle")
                    goal = an.GetBoneTransform(HumanBodyBones.RightFoot).position + Vector3.up * .10f + side * .05f;
                if (actor.pose == "hide_wrist" && left)
                {
                    Transform wrist = Hand(actor, false), forearm = an.GetBoneTransform(HumanBodyBones.RightLowerArm);
                    goal = Vector3.Lerp(wrist.position, forearm.position, .25f) + forward * .055f + Vector3.up * .02f;
                }

                // People talk with their hands: one free hand rises with each line.
                float talk = Talking(actor, frame), lifted = 0f;
                bool free = asked == null && carrier == null && !actor.moves && actor.held.All(h => h.left != left)
                    && actor.pose is "stand" or "stand_listen" or "sit" or "sit_ground" or "hold_one";
                if (free && talk > 0f && left == (actor.talk.Count(l => l.start <= frame) % 2 == 0))
                {
                    var lift = new Vector3(.20f + .06f * Mathf.Sin(seconds * 2.9f + actor.phase),
                        -.40f + .09f * Mathf.Sin(seconds * 4.1f + actor.phase), .60f + .06f * Mathf.Sin(seconds * 1.9f));
                    goal = Vector3.Lerp(goal ?? hand.position, World(lift), talk);
                    lifted = talk;
                }
                if (goal != null) Reach(actor, left, goal.Value);
                if (thigh != null && actor.pose != "tie_ankle" && !(actor.pose == "hide_wrist" && left))
                    LayHand(actor, left, thigh.Value, 1f - lifted);
            }
        }

        /// <summary>
        /// How high the clothes stand above the line from hip to knee where a resting hand lies: under the wrist and
        /// under the fingers. Loose cloth spans the gap between the legs, so the leg alone says too little.
        /// </summary>
        private static (float wrist, float tips) ClothTop(Actor actor, bool left, Vector3 hip, Vector3 knee)
        {
            if (actor.lap.TryGetValue(left, out var known)) return known;
            Vector3 line = knee - hip, level = new Vector3(line.x, 0f, line.z);
            float length = level.magnitude, wrist = .085f, tips = .085f;
            if (length > .2f)
            {
                level /= length;
                Vector3 across = Vector3.Cross(Vector3.up, level);
                Transform[] arms = new[] { HumanBodyBones.LeftUpperArm, HumanBodyBones.RightUpperArm }
                    .Select(b => actor.animator.GetBoneTransform(b)).Where(b => b != null).ToArray();
                var baked = new Mesh();
                foreach (var skin in actor.root.GetComponentsInChildren<SkinnedMeshRenderer>())
                {
                    if (skin.sharedMesh == null) continue;
                    BoneWeight[] weights = skin.sharedMesh.boneWeights;
                    bool[] arm = skin.bones.Select(b => b != null && arms.Any(b.IsChildOf)).ToArray();
                    skin.BakeMesh(baked, true);
                    Matrix4x4 world = skin.transform.localToWorldMatrix;
                    Vector3[] vertices = baked.vertices;
                    for (int i = 0; i < vertices.Length; i++)
                    {
                        if (weights.Length == vertices.Length && arm[weights[i].boneIndex0]) continue; // sleeves and hands
                        Vector3 d = world.MultiplyPoint3x4(vertices[i]) - hip;
                        float along = Vector3.Dot(d, level) / length, above = d.y - line.y * along;
                        if (along < .5f || along > 1.1f || above > .24f || Mathf.Abs(Vector3.Dot(d, across)) > .07f) continue;
                        if (along < .75f) wrist = Mathf.Max(wrist, above);
                        else tips = Mathf.Max(tips, above);
                    }
                }
                Object.DestroyImmediate(baked);
                Debug.Log($"VIKRAM ROUGHCUT LAP {actor.id} {(left ? "left" : "right")}: cloth {wrist:F3} m above the thigh line at the wrist, {tips:F3} m at the fingers");
            }
            return actor.lap[left] = (wrist, tips);
        }

        /// <summary>
        /// Lays the hand flat on the thigh, palm down and fingers toward the knee. Left as the forearm points it, the
        /// fingers go down into the cloth.
        /// </summary>
        private static void LayHand(Actor actor, bool left, Vector3 along, float weight)
        {
            Transform hand = Hand(actor, left);
            Transform middle = actor.animator.GetBoneTransform(left ? HumanBodyBones.LeftMiddleProximal : HumanBodyBones.RightMiddleProximal);
            Transform index = actor.animator.GetBoneTransform(left ? HumanBodyBones.LeftIndexProximal : HumanBodyBones.RightIndexProximal);
            Transform little = actor.animator.GetBoneTransform(left ? HumanBodyBones.LeftLittleProximal : HumanBodyBones.RightLittleProximal);
            if (hand == null || middle == null || index == null || little == null || weight <= 0f) return;
            // "Up" of both frames is fingers x across, with across from the little finger to the index finger.
            Vector3 fingers = middle.position - hand.position, across = index.position - little.position;
            if (Vector3.Cross(Vector3.up, along).sqrMagnitude < 1e-4f) return; // the thigh hangs straight down
            Quaternion now = Quaternion.LookRotation(fingers, Vector3.Cross(fingers, across));
            Vector3 inward = Vector3.Cross(Vector3.up, along) * (left ? 1f : -1f); // level, toward the other leg
            Quaternion flat = Quaternion.LookRotation(along, Vector3.Cross(along, inward));
            hand.rotation = Quaternion.Slerp(Quaternion.identity, flat * Quaternion.Inverse(now), weight) * hand.rotation;
        }

        /// <summary>The carrier's hands go under the rider's thighs.</summary>
        private static void HookArms(Actor carrier, Actor rider)
        {
            if (carrier?.animator == null || rider.animator == null) return;
            foreach (bool left in new[] { false, true })
            {
                Transform hip = rider.animator.GetBoneTransform(left ? HumanBodyBones.LeftUpperLeg : HumanBodyBones.RightUpperLeg);
                Transform knee = rider.animator.GetBoneTransform(left ? HumanBodyBones.LeftLowerLeg : HumanBodyBones.RightLowerLeg);
                if (hip != null && knee != null)
                    Reach(carrier, left, Vector3.Lerp(hip.position, knee.position, .78f) - Vector3.up * .085f);
            }
            PlaceHeld(carrier);
        }

        /// <summary>Two-bone reach: puts the hand on a point with the elbow down, close to the body and a little back.</summary>
        private static void Reach(Actor actor, bool left, Vector3 target)
        {
            Animator an = actor.animator;
            Transform upper = an.GetBoneTransform(left ? HumanBodyBones.LeftUpperArm : HumanBodyBones.RightUpperArm);
            Transform lower = an.GetBoneTransform(left ? HumanBodyBones.LeftLowerArm : HumanBodyBones.RightLowerArm);
            Transform hand = Hand(actor, left);
            if (upper == null || lower == null || hand == null) return;
            float a = Vector3.Distance(upper.position, lower.position), b = Vector3.Distance(lower.position, hand.position);
            Vector3 delta = target - upper.position;
            if (delta.sqrMagnitude < 1e-6f) return;
            Vector3 direction = delta.normalized;
            float distance = Mathf.Clamp(delta.magnitude, Mathf.Abs(a - b) + .02f, (a + b) * .985f);
            Vector3 side = actor.root.right * (left ? -1f : 1f);
            Vector3 pole = Vector3.ProjectOnPlane(Vector3.down * .8f + side * .25f - actor.root.forward * .35f, direction);
            if (pole.sqrMagnitude < 1e-4f) pole = Vector3.ProjectOnPlane(side, direction);
            float along = (a * a + distance * distance - b * b) / (2f * distance);
            float off = Mathf.Sqrt(Mathf.Max(0f, a * a - along * along));
            Vector3 origin = upper.position, elbow = origin + direction * along + pole.normalized * off;
            upper.rotation = Quaternion.FromToRotation(lower.position - origin, elbow - origin) * upper.rotation;
            lower.rotation = Quaternion.FromToRotation(hand.position - lower.position, origin + direction * distance - lower.position) * lower.rotation;
        }

        // ------------------------------------------------------------------------------------------ looks

        /// <summary>
        /// Turns neck and head: to "look" if the shot asks for it, else to whoever speaks, else to the person the actor
        /// faces. Reading and writing keep the eyes on the page, with glances up while speaking.
        /// </summary>
        private static void LookAround(Actor actor, Pose p, int frame, float seconds, List<Actor> actors, RoughCutSet set, Camera camera)
        {
            Transform head = actor.animator.GetBoneTransform(HumanBodyBones.Head), neck = actor.animator.GetBoneTransform(HumanBodyBones.Neck);
            if (head == null) return;
            float talk = Talking(actor, frame);
            Vector3? target = null;
            bool busy = actor.pose is "read" or "write" or "tie_ankle" or "scoop";
            if (actor.look != null) target = actor.look is "none" ? null : Point(actor.look, actors, set, camera);
            else if (!busy || talk > .5f && Mathf.Sin(seconds * 1.7f + actor.phase) > .1f)
            {
                Actor speaker = actors.FirstOrDefault(a => a != actor && !IsCrowd(a) && a.talk.Any(l => l.start - 6 <= frame && frame < l.end + 6));
                if (speaker != null) target = Face(speaker);
                else if (actor.face is string name && actors.FirstOrDefault(a => a.id == name && a != actor) is { } partner) target = Face(partner);
                else if (actor.face is "camera") target = camera.transform.position;
            }
            float yaw = 0f, pitch = p.headPitch;
            if (target != null)
            {
                Vector3 d = actor.root.InverseTransformDirection(target.Value - (head.position + Vector3.up * .1f));
                yaw = Mathf.Atan2(d.x, d.z) * Mathf.Rad2Deg;
                if (Mathf.Abs(yaw) > 130f) yaw = 0f; // behind the back: do not twist
                yaw = Mathf.Clamp(yaw, -62f, 62f);
                pitch = Mathf.Clamp(-Mathf.Atan2(d.y, new Vector2(d.x, d.z).magnitude) * Mathf.Rad2Deg, -35f, 40f);
            }
            pitch += talk * (2.2f * Mathf.Sin(seconds * 5.3f + actor.phase) + 1.5f * Mathf.Sin(seconds * 3.1f)) - p.lean * .8f;
            if (!actor.looked) (actor.lookYaw, actor.lookPitch, actor.looked) = (yaw, pitch, true);
            actor.lookYaw = Mathf.Lerp(actor.lookYaw, yaw, .16f);
            actor.lookPitch = Mathf.Lerp(actor.lookPitch, pitch, .16f);
            Quaternion turn = actor.root.rotation;
            void Turn(Transform bone, float share)
            {
                bone.rotation = turn * Quaternion.Euler(actor.lookPitch * share, actor.lookYaw * share, p.headTilt * share) * Quaternion.Inverse(turn) * bone.rotation;
            }
            if (neck != null) Turn(neck, .4f);
            Turn(head, neck != null ? .6f : 1f);
        }

        private static float Ease(float t) => t * t * (3f - 2f * t);

        private static void Set(float[] muscles, string name, float value)
        {
            int index = Array.IndexOf(HumanTrait.MuscleName, name);
            if (index >= 0) muscles[index] = Mathf.Clamp(value, -1f, 1f);
        }

        private delegate float Measure(Actor actor, HumanBodyBones bone);

        /// <summary>Finds the muscle value that gives a joint angle on this rig (bisection on the standing pose).</summary>
        private static float Solve(Actor actor, string key, Measure measure, HumanBodyBones bone, float degrees)
        {
            string cacheKey = $"{key}|{Mathf.Round(degrees * 2f) / 2f:0.0}";
            if (actor.solved.TryGetValue(cacheKey, out float cached)) return cached;
            string muscle = key.Split('|')[0];
            int index = Array.IndexOf(HumanTrait.MuscleName, muscle);
            if (index < 0) return 0f;
            float fixedFwd = key.Contains('|') ? float.Parse(key.Split('|')[1], CultureInfo.InvariantCulture) : float.NaN;
            var pose = new HumanPose();
            actor.handler.GetHumanPose(ref pose);
            Vector3 bodyPosition = pose.bodyPosition;
            Quaternion bodyRotation = pose.bodyRotation;
            float Sample(float value)
            {
                Array.Copy(actor.standMuscles, pose.muscles, pose.muscles.Length);
                if (!float.IsNaN(fixedFwd))
                    pose.muscles[Array.IndexOf(HumanTrait.MuscleName, muscle.Replace("Down-Up", "Front-Back"))] = fixedFwd;
                pose.muscles[index] = value;
                pose.bodyPosition = bodyPosition;
                pose.bodyRotation = bodyRotation;
                actor.handler.SetHumanPose(ref pose);
                return measure(actor, bone);
            }
            float lo = -1f, hi = 1f, a = Sample(lo), b = Sample(hi);
            float result;
            if (Mathf.Abs(b - a) < 1f) result = 0f;
            else
            {
                bool rising = b > a;
                float min = Mathf.Min(a, b), max = Mathf.Max(a, b);
                float goal = Mathf.Clamp(degrees, min, max);
                for (int i = 0; i < 18; i++)
                {
                    float mid = (lo + hi) / 2f, v = Sample(mid);
                    if ((v < goal) == rising) lo = mid; else hi = mid;
                }
                result = (lo + hi) / 2f;
            }
            Array.Copy(actor.standMuscles, pose.muscles, pose.muscles.Length);
            actor.handler.SetHumanPose(ref pose);
            actor.solved[cacheKey] = result;
            return result;
        }

        private static Vector3 Local(Actor actor, Vector3 world) => actor.root.InverseTransformDirection(world);

        private static Transform Child(Actor actor, HumanBodyBones bone) => bone switch
        {
            HumanBodyBones.LeftUpperLeg => actor.animator.GetBoneTransform(HumanBodyBones.LeftLowerLeg),
            HumanBodyBones.RightUpperLeg => actor.animator.GetBoneTransform(HumanBodyBones.RightLowerLeg),
            HumanBodyBones.LeftLowerLeg => actor.animator.GetBoneTransform(HumanBodyBones.LeftFoot),
            HumanBodyBones.RightLowerLeg => actor.animator.GetBoneTransform(HumanBodyBones.RightFoot),
            HumanBodyBones.LeftUpperArm => actor.animator.GetBoneTransform(HumanBodyBones.LeftLowerArm),
            HumanBodyBones.RightUpperArm => actor.animator.GetBoneTransform(HumanBodyBones.RightLowerArm),
            HumanBodyBones.LeftLowerArm => actor.animator.GetBoneTransform(HumanBodyBones.LeftHand),
            HumanBodyBones.RightLowerArm => actor.animator.GetBoneTransform(HumanBodyBones.RightHand),
            _ => null,
        };

        private static Transform Parent(Actor actor, HumanBodyBones bone) => bone switch
        {
            HumanBodyBones.LeftLowerLeg => actor.animator.GetBoneTransform(HumanBodyBones.LeftUpperLeg),
            HumanBodyBones.RightLowerLeg => actor.animator.GetBoneTransform(HumanBodyBones.RightUpperLeg),
            HumanBodyBones.LeftLowerArm => actor.animator.GetBoneTransform(HumanBodyBones.LeftUpperArm),
            HumanBodyBones.RightLowerArm => actor.animator.GetBoneTransform(HumanBodyBones.RightUpperArm),
            _ => null,
        };

        /// <summary>Thigh pitch: forward of straight down, in the actor's own frame (+Z forward).</summary>
        private static float Thigh(Actor actor, HumanBodyBones bone)
        {
            Transform hip = actor.animator.GetBoneTransform(bone), knee = Child(actor, bone);
            Vector3 v = Local(actor, knee.position - hip.position);
            return Mathf.Atan2(v.z, -v.y) * Mathf.Rad2Deg;
        }

        /// <summary>Bend at the knee or elbow: 0 straight.</summary>
        private static float Bend(Actor actor, HumanBodyBones bone)
        {
            Transform upper = Parent(actor, bone), joint = actor.animator.GetBoneTransform(bone), end = Child(actor, bone);
            return Vector3.Angle(joint.position - upper.position, end.position - joint.position);
        }

        private static void Ground(Actor actor, Pose p, List<Actor> actors)
        {
            Animator an = actor.animator;
            Vector3 shift = Vector3.zero;
            float floor = actor.root.position.y;
            switch (p.ground)
            {
                case "feet":
                {
                    float feet = Lowest(an, HumanBodyBones.LeftFoot, HumanBodyBones.RightFoot, HumanBodyBones.LeftToes, HumanBodyBones.RightToes);
                    shift.y = floor + FootHeight(actor) - feet + p.bounce;
                    break;
                }
                case "knees":
                {
                    float knees = Lowest(an, HumanBodyBones.LeftLowerLeg, HumanBodyBones.RightLowerLeg);
                    shift.y = floor + .07f - knees;
                    break;
                }
                case "seat":
                case "floor":
                {
                    Transform hips = an.GetBoneTransform(HumanBodyBones.Hips);
                    float lift = p.ground == "seat" ? .1f : .13f;
                    Vector3 want = actor.root.position + Vector3.up * lift - actor.root.forward * .06f;
                    shift = want - hips.position;
                    break;
                }
                case "none":
                {
                    // On the carrier's back, tipped forward with it.
                    Actor carrier = actors.FirstOrDefault(a => a.id == actor.attach);
                    if (carrier?.animator == null) break;
                    Transform chest = carrier.animator.GetBoneTransform(HumanBodyBones.Chest) ?? carrier.animator.GetBoneTransform(HumanBodyBones.Spine);
                    Transform cHips = carrier.animator.GetBoneTransform(HumanBodyBones.Hips);
                    actor.root.rotation = carrier.root.rotation * Quaternion.Euler(14f, 0f, 0f);
                    Transform hips = an.GetBoneTransform(HumanBodyBones.Hips);
                    Vector3 want = Vector3.Lerp(cHips.position, chest.position, .42f) - carrier.root.forward * .25f;
                    shift = want - hips.position;
                    break;
                }
            }
            actor.root.position += shift;
        }

        private static readonly Dictionary<Actor, float> footHeights = new();

        /// <summary>Height of the lowest foot bone above the floor in the standing pose (prefab rest).</summary>
        private static float FootHeight(Actor actor)
        {
            if (footHeights.TryGetValue(actor, out float h)) return h;
            var pose = new HumanPose();
            actor.handler.GetHumanPose(ref pose);
            var keep = (float[])pose.muscles.Clone();
            Vector3 keepPos = actor.root.position;
            Array.Copy(actor.standMuscles, pose.muscles, pose.muscles.Length);
            actor.handler.SetHumanPose(ref pose);
            h = Lowest(actor.animator, HumanBodyBones.LeftFoot, HumanBodyBones.RightFoot, HumanBodyBones.LeftToes, HumanBodyBones.RightToes)
                - LowestVertex(actor);
            Array.Copy(keep, pose.muscles, keep.Length);
            actor.handler.SetHumanPose(ref pose);
            actor.root.position = keepPos;
            footHeights[actor] = h;
            return h;
        }

        private static float LowestVertex(Actor actor)
        {
            float low = float.MaxValue;
            var baked = new Mesh();
            foreach (var skin in actor.root.GetComponentsInChildren<SkinnedMeshRenderer>())
            {
                if (skin.sharedMesh == null) continue;
                skin.BakeMesh(baked, true);
                Matrix4x4 world = skin.transform.localToWorldMatrix;
                foreach (Vector3 v in baked.vertices) low = Mathf.Min(low, world.MultiplyPoint3x4(v).y);
            }
            Object.DestroyImmediate(baked);
            return low == float.MaxValue ? actor.root.position.y : low;
        }

        private static float Lowest(Animator animator, params HumanBodyBones[] bones)
        {
            float y = float.MaxValue;
            foreach (var bone in bones)
            {
                Transform t = animator.GetBoneTransform(bone);
                if (t != null) y = Mathf.Min(y, t.position.y);
            }
            return y == float.MaxValue ? 0f : y;
        }

        /// <summary>
        /// Puts what an actor holds into the palm. Pages and the ledger lie between both hands and face the reader when
        /// the pose reads or writes, and are shown forward otherwise; everything else stands upright in the hand.
        /// </summary>
        private static void PlaceHeld(Actor actor)
        {
            if (actor.held.Count == 0) return;
            Vector3 Palm(bool left)
            {
                Transform hand = Hand(actor, left);
                Transform middle = actor.animator.GetBoneTransform(left ? HumanBodyBones.LeftMiddleProximal : HumanBodyBones.RightMiddleProximal);
                return middle != null ? Vector3.Lerp(hand.position, middle.position, .7f) : hand.position;
            }
            Vector3 forward = actor.root.forward;
            foreach (Held held in actor.held)
            {
                bool sheet = held.prop is "ledger" or "order" or "order_returned" or "list" || held.prop.StartsWith("page_", StringComparison.Ordinal)
                    || held.prop.StartsWith("statement_", StringComparison.Ordinal);
                Vector3 palm = Palm(held.left);
                if (!sheet)
                {
                    float drop = held.prop == "family_bundle" ? -.35f : held.prop == "royal_seal" ? -.02f : .015f;
                    held.item.SetPositionAndRotation(palm + Vector3.up * drop + forward * .02f, Quaternion.LookRotation(forward, Vector3.up));
                    continue;
                }
                bool both = actor.pose is "read" or "write";
                Vector3 centre = both ? (Palm(false) + Palm(true)) / 2f : palm;
                Vector3 normal = both ? (Face(actor) - centre).normalized : (forward * .72f + Vector3.up * .55f).normalized;
                Vector3 top = Vector3.ProjectOnPlane(both ? forward + Vector3.up * .6f : Vector3.up, normal).normalized;
                held.item.SetPositionAndRotation(centre + normal * .02f + top * (!both ? .11f : held.prop == "page_mohalla" ? .125f : .05f), Quaternion.LookRotation(-top, normal));
            }
        }

        // ------------------------------------------------------------------------------------------ cameras

        /// <summary>The camera a setup settled on (searched once per setup, then kept).</summary>
        private sealed class Rig
        {
            public string shotId;
            public bool chosen;
            public float yawOffset, scale = 1f, side = 1f;
            public Vector3 eye, aim, subjectPath;
            public Quaternion rotation = Quaternion.identity;
            public Actor subject;
        }

        /// <summary>
        /// The camera of a setup: {"near": actor, "framing", "from" | "yaw"}, {"over": actor, "near": actor} (over the
        /// shoulder), {"two": [actors]}, {"eye": [x, y, z], "look": point} or {"set_camera": name}. All take "fov",
        /// "height", "push" (part of the way to the subject covered during the setup), "follow" and "key" (strength of the fill); "over" also "dist" and "shift" (behind and beside the shoulder).
        /// </summary>
        private static void Compose(Camera camera, Dictionary<string, object> spec, List<Actor> actors, RoughCutSet set, Sight sight, Rig rig)
        {
            Actor Find(string key) => actors.FirstOrDefault(a => a.id == spec.Str(key));
            Actor near = Find("near"), over = Find("over");
            var group = spec.Items("two").OfType<string>().Select(n => actors.FirstOrDefault(a => a.id == n)).Where(a => a != null).ToList();
            float fov = spec.Num("fov", 30f);
            rig.subject = near ?? group.FirstOrDefault();
            if (rig.subject != null) rig.subjectPath = rig.subject.path;
            if (spec.Get("eye") != null)
            {
                rig.eye = Point(spec.Get("eye"), actors, set, camera) ?? camera.transform.position;
                rig.aim = Point(spec.Get("look"), actors, set, camera) ?? rig.eye + Vector3.forward;
                camera.fieldOfView = fov;
            }
            else if (group.Count >= 2) FrameTwo(camera, group, spec, fov, sight, rig);
            else if (near != null && over != null) FrameOver(near, over, spec, sight, rig);
            else if (near != null) FrameNear(near, spec, fov, sight, rig);
            else
            {
                rig.eye = camera.transform.position;
                rig.aim = rig.eye + camera.transform.forward * 6f;
                if (spec.Get("fov") != null) camera.fieldOfView = fov;
            }
            if (near != null || group.Count >= 2) camera.fieldOfView = over != null ? spec.Num("fov", 34f) : fov;
            camera.nearClipPlane = .05f;
            rig.rotation = Quaternion.LookRotation(rig.aim - rig.eye, Vector3.up);
            camera.transform.SetPositionAndRotation(rig.eye, rig.rotation);
            if (near == null || over != null) CutAwayForSetCamera(camera, actors, sight);
        }

        private static readonly float[] YawTries = { 0f, 15f, -15f, 30f, -30f, 48f, -48f };

        private static Transform ChestOf(Actor actor) => actor.animator != null
            ? actor.animator.GetBoneTransform(HumanBodyBones.Chest) ?? actor.animator.GetBoneTransform(HumanBodyBones.Spine) : actor.root;

        private static void FrameNear(Actor actor, Dictionary<string, object> spec, float fov, Sight sight, Rig rig)
        {
            Vector3 face = Face(actor), chest = ChestOf(actor).position;
            Transform hips = actor.animator != null ? actor.animator.GetBoneTransform(HumanBodyBones.Hips) : actor.root;
            (Vector3 aim, float distance) = spec.Str("framing", "medium") switch
            {
                "close" => (face + Vector3.up * .01f, 1.15f),
                "medium close" => (face - Vector3.up * .12f, 1.7f),
                "medium wide" => (Vector3.Lerp(chest, hips.position, .3f), 3.8f),
                "wide" => (hips.position, 5.5f),
                "hands" => ((Hand(actor, true).position + Hand(actor, false).position) / 2f, 1.25f),
                _ => (face - Vector3.up * .32f, 2.5f),
            };
            distance *= Mathf.Tan(15f * Mathf.Deg2Rad) / Mathf.Tan(fov * .5f * Mathf.Deg2Rad);
            string from = spec.Str("from", "front");
            float yaw = spec.Num("yaw", from switch
            {
                "front-left" => -35f, "front-right" => 35f, "left" => -80f, "right" => 80f, "back" => 180f, _ => 0f,
            });
            Vector3 forward = actor.root.forward;
            forward.y = 0f;
            forward.Normalize();

            Vector3 Place(float extraYaw, float scale)
            {
                float d = distance * scale;
                return aim + Quaternion.Euler(0f, yaw + extraYaw, 0f) * forward * d
                    + Vector3.up * (from == "below" ? -Mathf.Min(.7f, d * .45f) : .05f * d + spec.Num("height"));
            }

            if (!rig.chosen)
            {
                // Swing a little round the actor (then step in) until the set hides neither the face nor the chest.
                rig.chosen = true;
                foreach (float scale in new[] { 1f, .8f })
                    foreach (float tryYaw in YawTries)
                    {
                        if (!sight.Clear(Place(tryYaw, scale), face, chest)) continue;
                        (rig.yawOffset, rig.scale) = (tryYaw, scale);
                        goto placed;
                    }
                sight.CutAway(Place(0f, 1f), face, face);
                sight.CutAway(Place(0f, 1f), chest, chest);
            }
            placed:
            rig.aim = aim;
            rig.eye = Place(rig.yawOffset, rig.scale);
        }

        private static void FrameOver(Actor near, Actor over, Dictionary<string, object> spec, Sight sight, Rig rig)
        {
            Vector3 back = Face(over), face = Face(near), line = face - back;
            line.y = 0f;
            float gap = line.magnitude;
            Vector3 direction = line / Mathf.Max(.01f, gap), right = Vector3.Cross(Vector3.up, direction);
            Vector3 Eye(float side) => back - direction * spec.Num("dist", .85f) + right * side * spec.Num("shift", .46f) + Vector3.up * (.08f + spec.Num("height"));
            if (!rig.chosen)
            {
                rig.chosen = true;
                rig.side = spec.Num("side", 1f) < 0f ? -1f : 1f;
                if (!sight.Clear(Eye(rig.side), face) && sight.Clear(Eye(-rig.side), face)) rig.side = -rig.side;
            }
            rig.eye = Eye(rig.side);
            rig.aim = face - Vector3.up * .10f - right * rig.side * gap * .10f;
        }

        private static void FrameTwo(Camera camera, List<Actor> group, Dictionary<string, object> spec, float fov, Sight sight, Rig rig)
        {
            var faces = group.Select(Face).ToList();
            Vector3 axis = faces[faces.Count - 1] - faces[0];
            axis.y = 0f;
            if (axis.sqrMagnitude < .04f) axis = group[0].root.right;
            axis.Normalize();
            Vector3 middle = faces.Aggregate(Vector3.zero, (sum, f) => sum + f) / faces.Count;
            bool wide = spec.Str("framing", "medium") == "wide";
            float top = faces.Max(f => f.y) + .30f, bottom = wide ? group.Min(a => a.root.position.y) - .1f : faces.Min(f => f.y) - .62f;
            float tan = Mathf.Tan(fov * .5f * Mathf.Deg2Rad), aspect = 16f / 9f;

            Vector3 Eye(float side, out Vector3 aim)
            {
                Vector3 look = Quaternion.Euler(0f, spec.Num("yaw") * side, 0f) * (Vector3.Cross(Vector3.up, axis) * side);
                Vector3 across = Vector3.Cross(Vector3.up, look);
                float reach = faces.Max(f => Mathf.Abs(Vector3.Dot(f - middle, across))) + .45f;
                float depth = faces.Max(f => Vector3.Dot(f - middle, look));
                float distance = (Mathf.Max(reach / (tan * aspect), (top - bottom) * .5f / tan) + depth) * spec.Num("dist", 1f);
                aim = new Vector3(middle.x, (top + bottom) * .5f, middle.z);
                return aim + look * distance + Vector3.up * (.06f * distance + spec.Num("height"));
            }

            if (!rig.chosen)
            {
                rig.chosen = true;
                rig.side = spec.Num("side", 1f) < 0f ? -1f : 1f;
                Vector3[] all = faces.ToArray();
                if (!sight.Clear(Eye(rig.side, out _), all) && sight.Clear(Eye(-rig.side, out _), all)) rig.side = -rig.side;
            }
            rig.eye = Eye(rig.side, out rig.aim);
        }

        /// <summary>
        /// Line of sight against the set. Mesh colliders are added lazily, only to set meshes whose bounds a tested
        /// ray crosses, so a shot cooks a handful of meshes instead of the whole set.
        /// </summary>
        private sealed class Sight
        {
            private readonly List<MeshRenderer> renderers;
            private readonly Dictionary<Collider, Renderer> owners = new();
            private readonly HashSet<Renderer> cooked = new();

            public Sight(Transform setRoot)
            {
                renderers = setRoot.GetComponentsInChildren<MeshRenderer>()
                    .Where(r => r.enabled && r.GetComponent<MeshFilter>() is { sharedMesh: not null }).ToList();
            }

            public int CutCount { get; private set; }

            private Renderer FirstBlock(Vector3 from, Vector3 to)
            {
                Vector3 delta = to - from;
                float length = delta.magnitude;
                if (length < .05f) return null;
                var ray = new Ray(from, delta / length);
                bool added = false;
                foreach (MeshRenderer r in renderers)
                {
                    if (cooked.Contains(r) || !r.bounds.IntersectRay(ray, out float t) || t > length) continue;
                    cooked.Add(r);
                    var collider = r.gameObject.AddComponent<MeshCollider>();
                    collider.sharedMesh = r.GetComponent<MeshFilter>().sharedMesh;
                    owners[collider] = r;
                    added = true;
                }
                if (added) Physics.SyncTransforms();
                Renderer best = null;
                float nearest = float.MaxValue;
                foreach (RaycastHit hit in Physics.RaycastAll(ray, length - .08f))
                {
                    if (!owners.TryGetValue(hit.collider, out Renderer r) || r.shadowCastingMode == ShadowCastingMode.ShadowsOnly) continue;
                    if (hit.distance < nearest) (best, nearest) = (r, hit.distance);
                }
                return best;
            }

            public bool Clear(Vector3 from, params Vector3[] targets) => targets.All(t => FirstBlock(from, t) == null);

            /// <summary>Hide (shadows only) what stands between the camera and a target, like a cutaway set wall.</summary>
            public void CutAway(Vector3 from, Vector3 target, Vector3 keep)
            {
                for (int i = 0; i < 8; i++)
                {
                    Renderer r = FirstBlock(from, target);
                    if (r == null) return;
                    Bounds b = r.bounds;
                    b.Expand(.3f);
                    if (b.Contains(keep) && b.size.magnitude > 30f) return; // the hall or ground the actor stands in
                    r.shadowCastingMode = ShadowCastingMode.ShadowsOnly;
                    CutCount++;
                }
            }
        }

        /// <summary>A soft light near the lens so faces read in the blockout (no shadows).</summary>
        private static Light Fill(Camera camera, string time)
        {
            var go = new GameObject("Rough-cut fill");
            go.transform.SetParent(camera.transform, false);
            var light = go.AddComponent<Light>();
            light.type = LightType.Point;
            light.shadows = LightShadows.None;
            light.intensity = 0f;
            light.color = time switch
            {
                "night" => new Color(.72f, .8f, 1f),
                "dusk" => new Color(1f, .78f, .62f),
                _ => new Color(1f, .9f, .78f),
            };
            return light;
        }

        /// <summary>
        /// Puts the fill on the lens side of the subject, a little to one side and above, and scales it with the square of
        /// its distance, so a face gets the same light in a close-up and in a wide shot. "key" in the camera scales it.
        /// </summary>
        private static void AimFill(Light fill, Rig rig, string time, string setName, bool people, float strength)
        {
            float level = time switch { "night" => .42f, "dusk" => .6f, _ => setName == "Palace" ? .85f : .55f };
            if (!people) level *= .4f;
            Vector3 toLens = rig.eye - rig.aim;
            level *= Mathf.Min(1f, 4f / toLens.magnitude); // a wide shot keeps the light of the set
            float reach = toLens.magnitude < 3.5f ? Mathf.Max(1f, toLens.magnitude * .8f) : toLens.magnitude * .6f;
            fill.transform.position = rig.aim + Quaternion.Euler(0f, 28f * rig.side, 0f) * toLens.normalized * reach + Vector3.up * (.22f * reach);
            fill.range = reach * 4f;
            fill.intensity = level * strength * reach * reach;
        }

        // ------------------------------------------------------------------------------------------ helpers

        /// <summary>The viseme track for one scene, as JSON in the DialogueLipSync format (cue start from scene start).</summary>
        private static string SceneCues(string json, string sceneId)
        {
            if (string.IsNullOrEmpty(json)) return null;
            var root = RoughCutJson.Obj(RoughCutJson.Parse(json));
            var cues = RoughCutJson.Arr(root.Get("cues")).Select(RoughCutJson.Obj).Where(c => c.Str("scene") == sceneId).Cast<object>().ToList();
            return cues.Count == 0 ? null : RoughCutJson.Write(new Dictionary<string, object> { ["cues"] = cues });
        }

        private static List<string> List(string text) =>
            text.Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries).Select(s => s.Trim()).ToList();

        private static string Option(string option, string fallback)
        {
            string[] args = Environment.GetCommandLineArgs();
            int index = Array.IndexOf(args, option);
            return index >= 0 && index < args.Length - 1 ? args[index + 1] : fallback;
        }
    }
}
