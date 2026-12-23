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
    /// its time-of-day rig, the cast at their marks with simple muscle poses (stand, sit, read, point, carry, ...),
    /// the camera (a set camera or a "near" framing on an actor), the lip sync from RoughCut_Visemes.json and the
    /// story states (Betal's ankle, Nandu's rope, props in hand). Frames go to Renders/RoughCut/&lt;SC&gt;/frames/
    /// frame_%05d.png, numbered from the start of the scene, for Production/tools/roughcut_assemble.py.
    ///
    /// Batch (graphics required; take the GPU lock):
    ///   -executeMethod Vikram.Editor.Series.RoughCutBuild.RenderScenes [-roughScenes SC01,SC02] [-roughShots SC01_SH03]
    ///   [-roughProof yes] [-roughWidth 1280 -roughHeight 720] [-roughStatic 2] [-roughResume yes]
    /// -roughProof renders one still per shot (its middle frame) into Renders/RoughCut/shot_proofs instead.
    /// </summary>
    public static class RoughCutBuild
    {
        private const string TimelinePath = "Production/E01/RoughCut/E01_RoughCut_Timeline.json";
        private const string VisemesAsset = RoughCutImport.Root + "/RoughCut_Visemes.json";
        private static string[] Mpfb => RoughCutImport.Mpfb;

        // ------------------------------------------------------------------------------------------ entry points

        [MenuItem("Vikram/Rough Cut/Render Shot Proofs")]
        public static void RenderShotProofs() => Render(true);

        [MenuItem("Vikram/Rough Cut/Render Scenes")]
        public static void RenderScenes() => Render(Option("-roughProof", "no") == "yes");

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
                        rendered += RenderShot(scene, shot, manifest, cues, output, settings);
                        EditorUtility.UnloadUnusedAssetsImmediate();
                    }
                    Debug.Log($"VIKRAM ROUGHCUT SCENE {sceneId}: {rendered} images -> {output}");
                }
            }
            finally
            {
                ShaderUtil.allowAsyncCompilation = async;
                QualitySettings.pixelLightCount = pixelLights;
                QualitySettings.shadowDistance = shadowDistance;
            }
        }

        private sealed class Settings
        {
            public int width, height, staticStride, fps;
            public bool resume, proof;
        }

        // ------------------------------------------------------------------------------------------ shot

        private sealed class Actor
        {
            public string id, pose, state, attach, prop, moveMark;
            public object face;
            public float moveFraction;
            public Transform root;      // wrapper: stands at the mark, faces +Z
            public Animator animator;
            public HumanPoseHandler handler;
            public HumanPose human;
            public float[] standMuscles;
            public Vector3 start, end;
            public Quaternion facing;
            public Transform mark;
            public bool seatedOnHeels;
            public readonly Dictionary<string, float> solved = new();
            public float phase;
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
            RoughCutSet set = Instantiate(setName);
            string rig = set.ApplyTimeOfDay(time) ? time : (time == "dusk" && set.ApplyTimeOfDay("night") ? "night"
                : (set.ApplyTimeOfDay(set.timesOfDay[0].label) ? set.timesOfDay[0].label : time));
            Look(set.transform, time, setName);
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
            if (time == "dusk") camera.backgroundColor = new Color(.19f, .12f, .1f);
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

            var sight = new Sight(set.transform);
            var nearChoice = new NearChoice();

            // ---- cast
            var castRoot = new GameObject("Cast").transform;
            var actors = new List<Actor>();
            foreach (var spec in RoughCutJson.Arr(shot.Get("actors")).Select(RoughCutJson.Obj))
                actors.AddRange(Place(spec, set, manifest, castRoot, shotId));
            foreach (Actor actor in actors)
            {
                Quaternion turn = Facing(actor, actor.start, set, actors, camera, setCamera.Length > 0);
                actor.facing = turn;
                actor.root.SetPositionAndRotation(actor.start, turn);
                ApplyState(actor);
                if (!string.IsNullOrEmpty(actor.prop)) AttachProp(actor);
            }

            DialogueLipSync lips = null;
            if (!string.IsNullOrEmpty(cues))
            {
                try { lips = new DialogueLipSync(castRoot.gameObject, cues); }
                catch (ArgumentException) { lips = null; }
            }

            Actor near = null;
            string nearId = cameraSpec.Str("near");
            if (nearId.Length > 0)
            {
                near = actors.FirstOrDefault(a => a.id == nearId);
                if (near == null) Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: camera near '{nearId}' is not in the shot");
            }
            Fill(camera, time, setName, near != null);

            // ---- what moves in this shot decides how often a new frame is drawn
            var lines = RoughCutJson.Arr(shot.Get("lines")).Select(RoughCutJson.Obj).ToList();
            bool speaking = lines.Any(l => l.Str("speaker") != "Narrator" && actors.Any(a => a.id == l.Str("speaker")));
            bool moving = actors.Any(a => a.moveMark != null || a.pose == "gesture" || a.pose == "walk");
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
                    foreach (Actor actor in actors.Where(a => a.attach == null))
                        Animate(actor, shotT, seconds, actors, set, camera);
                    foreach (Actor actor in actors.Where(a => a.attach != null))
                        Animate(actor, shotT, seconds, actors, set, camera);
                    lips?.Apply(seconds);
                    if (near != null && (cameraSpec.Bool("follow") || !warmed))
                        Frame(camera, near, cameraSpec, sight, nearChoice);
                    if (near == null && !warmed) CutAwayForSetCamera(camera, actors, sight);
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
                propOffsets.Clear();
                RenderTexture.ReleaseTemporary(target);
                Object.DestroyImmediate(image);
            }
            Debug.Log($"VIKRAM ROUGHCUT SHOT {shotId}: {setName}/{rig}, {actors.Count} actors, frames {first}-{end - 1}, " +
                $"{written} drawn (stride {stride}), {CountVisible(camera, actors)} actors in view, " +
                $"near yaw {nearChoice.yawOffset:0} x{nearChoice.scale:0.00}, {sight.CutCount} set meshes cut away");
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

        private static int CountVisible(Camera camera, IEnumerable<Actor> actors)
        {
            Plane[] planes = GeometryUtility.CalculateFrustumPlanes(camera);
            return actors.Count(a => a.root.GetComponentsInChildren<Renderer>().Any(r => GeometryUtility.TestPlanesAABB(planes, r.bounds)));
        }

        private static void Look(Transform parent, string time, string setName)
        {
            // The palace interiors (interrogation room, darbar) read too dark at the exterior morning exposure.
            bool interior = setName == "Palace" && time == "morning";
            float exposure = interior ? .65f : time switch { "night" => 1.6f, "dusk" => 1.5f, "evening" => .7f, _ => .15f };
            string key = interior ? "palace_morning" : time;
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
            var variants = RoughCutJson.Arr(character.Get("variants")).OfType<string>().ToList();
            if (variants.Count == 0) variants.Add(single);
            Vector3 offset = Unity(spec.Vec("offset"));

            var placements = new List<(string cast, string name, Transform mark, Vector3 offset, string pose)>();
            string pose = spec.Str("pose", "stand");
            if (id == "Crowd" && markId == "seats")
            {
                var seats = Enumerable.Range(1, 14).Select(n => $"seat_{n:D2}").Where(s => s != "seat_03").ToList();
                for (int i = 0; i < seats.Count; i++)
                    placements.Add((variants[i % variants.Count], $"Crowd_{i + 1:D2}", set.Mark(seats[i]), Vector3.zero, pose));
            }
            else if (id == "Crowd")
            {
                for (int i = 0; i < CrowdOffsets.Length; i++)
                    placements.Add((variants[i % variants.Count], $"Crowd_{i + 1:D2}", set.Mark(markId),
                        offset + Unity(new Vector3(CrowdOffsets[i].x, CrowdOffsets[i].y, 0f)), pose));
            }
            else if (id == "Sailors")
            {
                placements.Add(("SailorA", "SailorA", set.Mark("sailor_a") ?? set.Mark(markId), Vector3.zero, pose));
                placements.Add(("SailorB", "SailorB", set.Mark("sailor_b") ?? set.Mark(markId), set.Mark("sailor_b") != null ? Vector3.zero : Vector3.right, pose));
            }
            else
                placements.Add((single, id, markId.Length > 0 ? set.Mark(markId) : null, offset, pose));

            foreach (var (cast, name, mark, extra, p) in placements)
            {
                if (mark == null && spec.Str("attach").Length == 0)
                {
                    Debug.LogWarning($"VIKRAM ROUGHCUT {shotId}: no mark '{markId}' for {name}");
                    continue;
                }
                GameObject wrapper = Spawn(cast, name, parent);
                if (wrapper == null) continue;
                var actor = new Actor
                {
                    id = name,
                    pose = p,
                    state = spec.Str("state"),
                    attach = spec.Str("attach").Length > 0 ? spec.Str("attach") : null,
                    prop = spec.Str("prop"),
                    face = spec.Get("face") ?? (id == "Crowd" && markId == "seats" ? "board" : id == "Sailors" ? "board" : null),
                    root = wrapper.transform,
                    animator = wrapper.GetComponentInChildren<Animator>(),
                    mark = mark,
                    seatedOnHeels = markId == "heels",
                    phase = name.GetHashCode() % 1000 / 1000f * Mathf.PI * 2f,
                };
                actor.start = mark != null ? mark.position + extra : Vector3.zero;
                actor.end = actor.start;
                var move = spec.Child("move_to");
                if (move.Count > 0 && set.Mark(move.Str("mark")) != null)
                {
                    actor.moveMark = move.Str("mark");
                    actor.moveFraction = move.Num("fraction", 1f);
                    actor.end = Vector3.Lerp(actor.start, set.Mark(actor.moveMark).position, actor.moveFraction);
                }
                if (actor.animator != null && actor.animator.avatar != null && actor.animator.avatar.isHuman)
                {
                    actor.handler = new HumanPoseHandler(actor.animator.avatar, actor.animator.transform);
                    actor.human = new HumanPose();
                    actor.handler.GetHumanPose(ref actor.human);
                    RoughCutImport.Stand(ref actor.human);
                    actor.standMuscles = (float[])actor.human.muscles.Clone();
                }
                yield return actor;
            }
        }

        /// <summary>Blender axes (x east, y north, z up) to Unity (x, z, y).</summary>
        private static Vector3 Unity(Vector3 blender) => new(blender.x, blender.z, blender.y);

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
                case double yaw:
                    return Quaternion.Euler(0f, (float)yaw, 0f);
                case string name when name == "camera":
                    target = camera.transform.position;
                    break;
                case string name when name == "none":
                    return actor.root.rotation;
                case string name:
                    target = actors.FirstOrDefault(a => a.id == name && a != actor)?.start ?? set.Mark(name)?.position;
                    break;
            }
            if (target == null && actor.moveMark != null) target = actor.end + (actor.end - actor.start) * 10f;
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

        private static void AttachProp(Actor actor)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{RoughCutImport.Prefabs}/Props/{actor.prop}.prefab");
            Transform hand = actor.animator != null ? actor.animator.GetBoneTransform(HumanBodyBones.RightHand) : null;
            if (prefab == null || hand == null)
            {
                Debug.LogWarning($"VIKRAM ROUGHCUT: cannot give prop '{actor.prop}' to {actor.id}");
                return;
            }
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            instance.name = $"{actor.id} prop {actor.prop}";
            // Placed after the first pose (Animate) at the palm; parented so it follows the hand.
            instance.transform.SetParent(hand, false);
            instance.transform.localPosition = Vector3.zero;
            instance.transform.localRotation = Quaternion.identity;
            propOffsets[instance.transform] = actor;
        }

        private static readonly Dictionary<Transform, Actor> propOffsets = new();

        // ------------------------------------------------------------------------------------------ poses

        // Joint angles in degrees: thigh pitch forward from straight down, knee bend, arm elevation from hanging,
        // elbow bend. Muscle values are solved per actor so every rig reaches the same angles.
        private sealed class Pose
        {
            public float thighL, thighR, kneeL = 3f, kneeR = 3f, spread;
            public float? armL, armR;      // elevation (null keeps the standing arm)
            public float armFwdL = 1f, armFwdR = 1f; // Arm Front-Back muscle while raised
            public float elbowL = 20f, elbowR = 20f;
            public float spine, chest, head, headTilt;
            public string ground = "feet";  // feet, seat, floor, knees, none
        }

        private static Pose PoseFor(Actor actor, float seconds)
        {
            var p = new Pose();
            float wave = Mathf.Sin(seconds * 2.3f + actor.phase);
            switch (actor.pose)
            {
                case "stand_listen":
                    p.head = -.12f; p.headTilt = .12f;
                    break;
                case "sit":
                    p.thighL = p.thighR = 82f; p.kneeL = p.kneeR = 85f; p.spread = .15f; p.ground = "seat";
                    p.armL = p.armR = 22f; p.elbowL = p.elbowR = 55f; p.armFwdL = p.armFwdR = .7f;
                    break;
                case "sit_ground":
                    p.thighL = p.thighR = 70f; p.kneeL = p.kneeR = 140f; p.spread = .75f; p.ground = "floor";
                    p.armL = p.armR = 25f; p.elbowL = p.elbowR = 70f; p.armFwdL = p.armFwdR = .8f; p.spine = .15f;
                    break;
                case "kneel":
                    p.thighL = p.thighR = 8f; p.kneeL = p.kneeR = 95f; p.ground = "knees";
                    p.armL = p.armR = 45f; p.elbowL = p.elbowR = 30f; p.spine = .2f; p.head = -.2f;
                    break;
                case "read":
                    p.armL = p.armR = 32f; p.elbowL = p.elbowR = 100f; p.head = -.35f; p.chest = .1f;
                    break;
                case "write":
                    p.armL = 30f; p.armR = 38f; p.elbowL = 100f; p.elbowR = 92f; p.spine = .3f; p.head = -.4f;
                    break;
                case "point":
                    p.armR = 82f; p.elbowR = 6f; p.headTilt = .05f;
                    break;
                case "gesture":
                    p.armR = 40f + 8f * wave; p.elbowR = 75f + 15f * Mathf.Sin(seconds * 1.7f + actor.phase); p.armFwdR = .9f;
                    p.head = .03f * wave;
                    break;
                case "hands_bound":
                    p.armL = p.armR = 26f; p.elbowL = p.elbowR = 72f; p.head = -.15f;
                    break;
                case "reach_up":
                    p.armL = p.armR = 160f; p.elbowL = p.elbowR = 10f; p.armFwdL = p.armFwdR = .5f; p.head = .3f;
                    break;
                case "carry":
                    p.spine = .35f; p.armL = p.armR = 18f; p.armFwdL = p.armFwdR = -.6f; p.elbowL = p.elbowR = 80f;
                    break;
                case "carried":
                    p.thighL = p.thighR = 80f; p.kneeL = p.kneeR = 90f; p.spread = .55f; p.ground = "none";
                    p.armL = p.armR = 75f; p.elbowL = p.elbowR = 65f; p.head = -.1f;
                    break;
                case "climb":
                    p.armL = 125f; p.armR = 150f; p.elbowL = 35f; p.elbowR = 20f; p.armFwdL = p.armFwdR = .6f;
                    p.thighR = 65f; p.kneeR = 85f; p.head = .3f;
                    break;
                case "tie_ankle":
                    p.thighL = p.thighR = 82f; p.kneeL = p.kneeR = 85f; p.ground = "seat"; p.spread = .3f;
                    p.spine = .55f; p.chest = .3f; p.head = -.35f;
                    p.armL = p.armR = 62f; p.elbowL = p.elbowR = 25f;
                    break;
                case "offer_page":
                    p.thighL = p.thighR = 82f; p.kneeL = p.kneeR = 85f; p.ground = "seat"; p.spread = .15f;
                    p.armR = 62f; p.elbowR = 28f; p.armL = 20f; p.elbowL = 50f; p.armFwdL = .7f;
                    break;
            }
            if (actor.seatedOnHeels && p.ground == "seat") p.ground = "heels";
            if (actor.moveMark != null || actor.pose == "walk")
            {
                // Walk cycle on the legs; arms swing unless the pose holds them.
                float step = seconds * Mathf.PI * 2f * .9f + actor.phase;
                p.thighL = 22f * Mathf.Sin(step); p.thighR = -22f * Mathf.Sin(step);
                p.kneeL = 8f + 35f * Mathf.Max(0f, Mathf.Sin(step + 1.2f));
                p.kneeR = 8f + 35f * Mathf.Max(0f, Mathf.Sin(step + 1.2f + Mathf.PI));
                if (actor.pose == "walk") { p.armL = 12f + 10f * Mathf.Sin(step); p.armR = 12f - 10f * Mathf.Sin(step); }
            }
            // Breathing and a slow weight shift keep held poses alive.
            p.chest += .025f * Mathf.Sin(seconds * 1.6f + actor.phase);
            p.headTilt += .02f * Mathf.Sin(seconds * .5f + actor.phase);
            return p;
        }

        private static void Animate(Actor actor, float shotT, float seconds, List<Actor> actors, RoughCutSet set, Camera camera)
        {
            if (actor.handler == null)
            {
                actor.root.position = Vector3.Lerp(actor.start, actor.end, Ease(shotT));
                return;
            }
            Pose p = PoseFor(actor, seconds);
            Vector3 position = Vector3.Lerp(actor.start, actor.end, Ease(shotT));
            actor.root.SetPositionAndRotation(position, actor.facing);

            float[] m = actor.human.muscles;
            Array.Copy(actor.standMuscles, m, m.Length);
            Set(m, "Left Upper Leg In-Out", .05f + p.spread);
            Set(m, "Right Upper Leg In-Out", .05f + p.spread);
            Set(m, "Spine Front-Back", p.spine);
            Set(m, "Chest Front-Back", p.chest);
            Set(m, "Head Nod Down-Up", p.head);
            Set(m, "Head Tilt Left-Right", p.headTilt);
            Set(m, "Left Upper Leg Front-Back", Solve(actor, "Left Upper Leg Front-Back", Thigh, HumanBodyBones.LeftUpperLeg, p.thighL));
            Set(m, "Right Upper Leg Front-Back", Solve(actor, "Right Upper Leg Front-Back", Thigh, HumanBodyBones.RightUpperLeg, p.thighR));
            Set(m, "Left Lower Leg Stretch", Solve(actor, "Left Lower Leg Stretch", Bend, HumanBodyBones.LeftLowerLeg, p.kneeL));
            Set(m, "Right Lower Leg Stretch", Solve(actor, "Right Lower Leg Stretch", Bend, HumanBodyBones.RightLowerLeg, p.kneeR));
            foreach (var (side, arm, fwd, elbow, upper, lower) in new[]
                     {
                         ("Left", p.armL, p.armFwdL, p.elbowL, HumanBodyBones.LeftUpperArm, HumanBodyBones.LeftLowerArm),
                         ("Right", p.armR, p.armFwdR, p.elbowR, HumanBodyBones.RightUpperArm, HumanBodyBones.RightLowerArm),
                     })
            {
                if (arm == null) continue;
                Set(m, $"{side} Arm Front-Back", fwd);
                Set(m, $"{side} Arm Down-Up", Solve(actor, $"{side} Arm Down-Up|" + fwd.ToString("0.00", CultureInfo.InvariantCulture), Elevation, upper, arm.Value));
                Set(m, $"{side} Forearm Stretch", Solve(actor, $"{side} Forearm Stretch", Bend, lower, elbow));
            }
            actor.handler.SetHumanPose(ref actor.human);
            Ground(actor, p.ground, actors);
            PlaceProps(actor);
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

        /// <summary>Upper-arm elevation from hanging straight down (0) to straight up (180).</summary>
        private static float Elevation(Actor actor, HumanBodyBones bone)
        {
            Transform shoulder = actor.animator.GetBoneTransform(bone), elbow = Child(actor, bone);
            return Vector3.Angle(elbow.position - shoulder.position, Vector3.down);
        }

        /// <summary>Bend at the knee or elbow: 0 straight.</summary>
        private static float Bend(Actor actor, HumanBodyBones bone)
        {
            Transform upper = Parent(actor, bone), joint = actor.animator.GetBoneTransform(bone), end = Child(actor, bone);
            return Vector3.Angle(joint.position - upper.position, end.position - joint.position);
        }

        private static void Ground(Actor actor, string ground, List<Actor> actors)
        {
            Animator an = actor.animator;
            Vector3 shift = Vector3.zero;
            float floor = actor.root.position.y;
            switch (ground)
            {
                case "feet":
                {
                    float feet = Lowest(an, HumanBodyBones.LeftFoot, HumanBodyBones.RightFoot, HumanBodyBones.LeftToes, HumanBodyBones.RightToes);
                    shift.y = floor + FootHeight(actor) - feet;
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
                    float lift = ground == "seat" ? .1f : .13f;
                    Vector3 want = actor.root.position + Vector3.up * lift - actor.root.forward * .06f;
                    shift = want - hips.position;
                    break;
                }
                case "heels":
                {
                    // Sitting on the branch: the heels hang at the mark.
                    Transform l = an.GetBoneTransform(HumanBodyBones.LeftFoot), r = an.GetBoneTransform(HumanBodyBones.RightFoot);
                    Vector3 heels = (l.position + r.position) / 2f;
                    shift = actor.root.position + Vector3.up * .06f - heels;
                    break;
                }
                case "none":
                {
                    Actor carrier = actors.FirstOrDefault(a => a.id == actor.attach);
                    if (carrier?.animator == null) break;
                    Transform back = carrier.animator.GetBoneTransform(HumanBodyBones.Chest) ?? carrier.animator.GetBoneTransform(HumanBodyBones.Spine);
                    Transform cHips = carrier.animator.GetBoneTransform(HumanBodyBones.Hips);
                    actor.root.rotation = carrier.root.rotation;
                    Transform hips = an.GetBoneTransform(HumanBodyBones.Hips);
                    Vector3 want = cHips.position + (back.position - cHips.position) * .45f - carrier.root.forward * .3f;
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

        private static void PlaceProps(Actor actor)
        {
            foreach (var entry in propOffsets.Where(e => e.Value == actor && e.Key != null))
            {
                Transform hand = entry.Key.parent;
                Transform middle = actor.animator.GetBoneTransform(HumanBodyBones.RightMiddleProximal);
                Vector3 palm = middle != null ? Vector3.Lerp(hand.position, middle.position, .7f) : hand.position;
                entry.Key.position = palm - actor.root.up * .02f + actor.root.forward * .03f;
                entry.Key.rotation = Quaternion.LookRotation(actor.root.forward, actor.root.up) * Quaternion.Euler(-25f, 90f, 0f);
            }
        }

        // ------------------------------------------------------------------------------------------ near framing

        /// <summary>The camera placement a near framing settled on (searched once per shot, then kept for "follow").</summary>
        private sealed class NearChoice
        {
            public bool chosen;
            public float yawOffset, scale = 1f;
        }

        private static readonly float[] YawTries = { 0f, 20f, -20f, 40f, -40f, 60f, -60f, 85f, -85f, 120f, -120f };

        private static void Frame(Camera camera, Actor actor, Dictionary<string, object> spec, Sight sight, NearChoice choice)
        {
            string framing = spec.Str("framing", "medium");
            string from = spec.Str("from", "front");
            Animator an = actor.animator;
            Transform head = an != null ? an.GetBoneTransform(HumanBodyBones.Head) : actor.root;
            Transform chest = an != null ? an.GetBoneTransform(HumanBodyBones.Chest) ?? an.GetBoneTransform(HumanBodyBones.Spine) : actor.root;
            Transform hips = an != null ? an.GetBoneTransform(HumanBodyBones.Hips) : actor.root;
            // The head bone sits at the base of the skull: the face is ~.1 m above it, the crown (or turban) ~.25 m.
            Vector3 face = head.position + Vector3.up * .1f;
            (Vector3 aim, float distance) = framing switch
            {
                "close" => (face + Vector3.up * .01f, 1.1f),
                "medium close" => (face - Vector3.up * .12f, 1.7f),
                "medium wide" => (Vector3.Lerp(chest.position, hips.position, .3f), 3.8f),
                "wide" => (hips.position, 5.5f),
                _ => (face - Vector3.up * .32f, 2.5f),
            };
            float yaw = from switch { "front-left" => -35f, "front-right" => 35f, "left" => -80f, "right" => 80f, _ => 0f };
            Vector3 forward = actor.root.forward;
            forward.y = 0f;

            Vector3 Place(float extraYaw, float scale)
            {
                Vector3 direction = Quaternion.Euler(0f, yaw + extraYaw, 0f) * forward.normalized;
                float d = distance * scale;
                Vector3 p = aim + direction * d;
                return from == "below" ? p + Vector3.down * Mathf.Min(.7f, d * .45f) : p + Vector3.up * .05f * d;
            }

            if (!choice.chosen)
            {
                // Swing round the actor (then step in) until neither the face nor the chest is hidden by the set.
                choice.chosen = true;
                bool found = false;
                foreach (float scale in new[] { 1f, .75f })
                {
                    foreach (float tryYaw in YawTries)
                    {
                        if (!sight.Clear(Place(tryYaw, scale), face, chest.position)) continue;
                        (choice.yawOffset, choice.scale, found) = (tryYaw, scale, true);
                        break;
                    }
                    if (found) break;
                }
                if (!found)
                {
                    Vector3 p = Place(0f, 1f);
                    sight.CutAway(p, face, face);
                    sight.CutAway(p, chest.position, chest.position);
                }
            }
            Vector3 position = Place(choice.yawOffset, choice.scale);
            camera.fieldOfView = 30f;
            camera.nearClipPlane = .05f;
            camera.transform.SetPositionAndRotation(position, Quaternion.LookRotation(aim - position, Vector3.up));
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

        /// <summary>A soft light from the lens so faces read in the blockout (no shadows).</summary>
        private static void Fill(Camera camera, string time, string setName, bool near)
        {
            bool interior = setName == "Palace";
            if (time == "day" && !interior) return;
            var go = new GameObject("Rough-cut fill");
            go.transform.SetParent(camera.transform, false);
            var light = go.AddComponent<Light>();
            light.shadows = LightShadows.None;
            light.color = time switch
            {
                "night" => new Color(.72f, .8f, 1f),
                "dusk" => new Color(1f, .78f, .62f),
                _ => new Color(1f, .9f, .78f),
            };
            if (near)
            {
                light.type = LightType.Point;
                go.transform.localPosition = new Vector3(-.5f, .45f, .1f);
                light.range = 6f;
                light.intensity = time == "night" ? 1.1f : time == "dusk" ? 1.4f : 1.2f;
            }
            else
            {
                light.type = LightType.Spot;
                go.transform.localPosition = new Vector3(0f, .4f, 0f);
                light.spotAngle = Mathf.Min(150f, camera.fieldOfView * 1.8f);
                light.innerSpotAngle = light.spotAngle * .5f;
                light.range = 40f;
                light.intensity = time == "night" ? .9f : time == "dusk" ? 1.2f : .9f;
            }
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
