using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using Vikram.RoughCut;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// Proof stills for the rough-cut imports: each set from a few of its named cameras with the cast standing at marks,
    /// plus cast line-ups and a props sheet, written to Renders/RoughCut/proofs/.
    /// Batch (graphics required): <c>-executeMethod Vikram.Editor.Series.RoughCutProofs.RenderAll</c>.
    /// </summary>
    public static class RoughCutProofs
    {
        private const int Width = 1280;
        private const int Height = 720;
        private const string ProofScenes = RoughCutImport.Root + "/Proofs";

        private readonly struct Actor
        {
            public readonly string who, mark, face;
            public readonly Vector3 offset; // Blender axes (x east, y north, z up), as in E01_RoughCut.json

            public Actor(string who, string mark, string face = "camera", float x = 0f, float y = 0f, float z = 0f)
            {
                this.who = who;
                this.mark = mark;
                this.face = face;
                offset = new Vector3(x, y, z);
            }
        }

        private sealed class Proof
        {
            public string set, time;
            public string[] cameras;
            public string[] with = Array.Empty<string>(); // sets on the same world map shown behind (lights off)
            public Actor[] actors;
        }

        private static readonly Proof[] Proofs =
        {
            new()
            {
                set = "Palace", time = "evening", with = new[] { "Town" },
                cameras = new[] { "window", "chamber_wide", "guard", "iq_wide", "darbar_wide", "darbar_story" },
                actors = new[]
                {
                    new Actor("Vikram", "reading", "window"), new Actor("Guard", "guard_door", "reading"),
                    new Actor("Clerk", "clerk_iq", "chalk"), new Actor("Halwai", "chalk", "clerk_iq"),
                    new Actor("WitnessA", "witness_door", "chalk"), new Actor("CrowdWoman", "next_witness", "chalk"),
                    new Actor("Nandu", "nandu", "throne"), new Actor("Guard", "nandu", "throne", .9f, .3f),
                    new Actor("Clerk", "clerk_darbar", "nandu"), new Actor("Daughter", "daughter", "nandu"),
                    new Actor("Vikram", "throne", "nandu"),
                    new Actor("CrowdMan", "darbar", "throne", 0f, 0f), new Actor("CrowdElder", "darbar", "throne", .9f, 1.2f),
                    new Actor("CrowdWoman", "darbar", "throne", -1f, .8f), new Actor("CrowdChild", "darbar", "throne", .3f, -1.1f),
                },
            },
            new()
            {
                set = "Smashan", time = "night",
                cameras = new[] { "CAM | Entrance and horse", "CAM | Banyan, branch and chabutra", "CAM | Root seat" },
                actors = new[]
                {
                    new Actor("Horse", "horse", "none"), new Actor("Vikram", "horse", "horse", 1.2f, .4f),
                    new Actor("Vikram", "trunk", "heels", 0f, -1.6f), new Actor("Betal", "chabutra", "trunk"),
                    new Actor("Betal", "root_seat", "camera"), new Actor("Vikram", "root_seat", "root_seat", 1.8f, -1.2f),
                },
            },
            new()
            {
                set = "Sharan", time = "night", cameras = new[] { "CAM | Seating and Gopal's place", "CAM | Path up to the hut" },
                actors = new[]
                {
                    new Actor("SailorA", "sailor_a", "camera"), new Actor("SailorB", "sailor_b", "camera"),
                    new Actor("Gopal", "gopal_seat", "board"), new Actor("CrowdWoman", "mausi", "board"),
                    new Actor("CrowdMan", "seat_01", "board"), new Actor("CrowdElder", "seat_05", "board"),
                    new Actor("WitnessB", "seat_07", "board"), new Actor("CrowdChild", "seat_09", "board"),
                    new Actor("Nandu", "nandu", "board"), new Actor("Vikram", "hut_door", "hut_door", 0f, -6f),
                },
            },
            new()
            {
                set = "Town", time = "day",
                cameras = new[] { "CAM | Halwai roof eye to the ghat (wide)", "CAM | Mandi shed from lane B", "CAM | Cattle place",
                                  "CAM | Front roof to the Halwai roof" },
                actors = new[]
                {
                    new Actor("Neighbour", "cattle_place", "camera"), new Actor("Halwai", "halwai_parapet", "front_roof_boy"),
                    new Actor("BellBoy", "front_roof_boy", "halwai_parapet", 0f, 0f, 0f),
                },
            },
        };

        private static string[] Mpfb => RoughCutImport.Mpfb;

        [MenuItem("Vikram/Rough Cut/Render Proofs")]
        public static void RenderAll()
        {
            if (SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null)
                throw new InvalidOperationException("Rough-cut proofs need graphics (run without -nographics).");
            string output = Path.Combine(RoughCutImport.RepoRoot, "Renders", "RoughCut", "proofs");
            Directory.CreateDirectory(output);
            ProjectSetup.EnsureFolder(ProofScenes);
            bool async = ShaderUtil.allowAsyncCompilation;
            ShaderUtil.allowAsyncCompilation = false;
            var written = new List<string>();
            try
            {
                foreach (Proof proof in Proofs)
                    written.AddRange(RenderSet(proof, output));
                written.AddRange(RenderLineups(output));
            }
            finally
            {
                ShaderUtil.allowAsyncCompilation = async;
            }
            Debug.Log($"VIKRAM ROUGHCUT PROOFS {written.Count} images -> {output}\n" + string.Join("\n", written));
        }

        private static string PrefabFor(string who)
        {
            if (Mpfb.Contains(who)) return $"{CharacterImport.CharactersRoot}/{who}/{who}.prefab";
            string cast = $"{RoughCutImport.Prefabs}/Cast/{who}.prefab";
            if (AssetDatabase.LoadAssetAtPath<GameObject>(cast) != null) return cast;
            return $"{RoughCutImport.Prefabs}/Props/{who}.prefab";
        }

        private static IEnumerable<string> RenderSet(Proof proof, string output)
        {
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{RoughCutImport.Prefabs}/Sets/SET_{proof.set}.prefab");
            if (prefab == null) throw new FileNotFoundException($"Import the rough-cut sets first (SET_{proof.set}.prefab).");
            var setObject = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            var set = setObject.GetComponent<RoughCutSet>();
            if (!set.ApplyTimeOfDay(proof.time)) set.ApplyTimeOfDay(set.timesOfDay[0].label);
            Look(setObject.transform, proof.time);
            foreach (string other in proof.with)
            {
                var extra = AssetDatabase.LoadAssetAtPath<GameObject>($"{RoughCutImport.Prefabs}/Sets/SET_{other}.prefab");
                if (extra == null) continue;
                var context = (GameObject)PrefabUtility.InstantiatePrefab(extra);
                context.GetComponent<RoughCutSet>().lighting.gameObject.SetActive(false);
            }

            var cast = new GameObject("Cast").transform;
            var placed = new List<(GameObject actor, Actor spec)>();
            foreach (Actor spec in proof.actors)
            {
                Transform mark = set.Mark(spec.mark);
                if (mark == null)
                {
                    Debug.LogWarning($"VIKRAM ROUGHCUT PROOF {proof.set}: no mark '{spec.mark}' for {spec.who}");
                    continue;
                }
                GameObject actor = Spawn(spec.who, cast);
                if (actor == null) continue;
                Vector3 offset = new(spec.offset.x, spec.offset.z, spec.offset.y);
                actor.transform.position = mark.position + offset;
                placed.Add((actor, spec));
            }

            var skins = new BakedSkinning(cast.gameObject);
            var files = new List<string>();
            try
            {
                foreach (string id in proof.cameras)
                {
                    Camera camera = set.GetCamera(id);
                    if (camera == null)
                    {
                        Debug.LogWarning($"VIKRAM ROUGHCUT PROOF {proof.set}: no camera '{id}'");
                        continue;
                    }
                    foreach (var (actor, spec) in placed)
                    {
                        Vector3? target = spec.face switch
                        {
                            "none" => null,
                            "camera" => camera.transform.position,
                            _ => set.Mark(spec.face)?.position ?? placed.FirstOrDefault(p => p.spec.who == spec.face).actor?.transform.position,
                        };
                        if (spec.face == "window")
                            target = set.Mark("window")?.position;
                        if (target.HasValue) Face(actor.transform, target.Value);
                    }
                    skins.UpdateGeometry();
                    camera.enabled = true;
                    camera.backgroundColor = set.Background(proof.time);
                    Object.DestroyImmediate(CharacterImport.Grab(camera, Width, Height)); // warm-up (shaders, shadows)
                    Texture2D image = CharacterImport.Grab(camera, Width, Height);
                    camera.enabled = false;
                    string file = Path.Combine(output, $"{proof.set}_{SeriesBuildKit.Sanitize(id.Replace("CAM | ", ""))}.png");
                    File.WriteAllBytes(file, image.EncodeToPNG());
                    Object.DestroyImmediate(image);
                    Debug.Log($"VIKRAM ROUGHCUT PROOF {proof.set} {id}: {CountVisible(camera, placed.Select(p => p.actor))} of {placed.Count} actors in view -> {file}");
                    files.Add(file);
                }
            }
            finally
            {
                skins.Dispose();
            }
            EditorSceneManager.SaveScene(scene, $"{ProofScenes}/RoughCut_Proof_{proof.set}.unity");
            return files;
        }

        private static int CountVisible(Camera camera, IEnumerable<GameObject> actors)
        {
            Plane[] planes = GeometryUtility.CalculateFrustumPlanes(camera);
            return actors.Count(a => a.GetComponentsInChildren<Renderer>().Any(r => GeometryUtility.TestPlanesAABB(planes, r.bounds)));
        }

        private static void Look(Transform parent, string time)
        {
            float exposure = time switch { "night" => 1.6f, "evening" => .7f, _ => .15f };
            var profile = SeriesBuildKit.Profile($"{ProofScenes}/RoughCut_Look_{time}.asset", p =>
                SeriesBuildKit.FilmLook(p, exposure, 8f, 4f, new Color(.45f, .5f, .6f), new Color(.66f, .56f, .45f), .25f, .2f, .05f,
                    time == "night" ? -6f : 3f));
            SeriesBuildKit.MakeVolume("Rough-cut look", parent, profile, 10f);
            if (time == "night")
            {
                // Rough-cut readability: lift the moonlit ambient so the blockout reads.
                RenderSettings.ambientSkyColor += new Color(.07f, .09f, .14f);
                RenderSettings.ambientEquatorColor += new Color(.05f, .055f, .07f);
            }
        }

        /// <summary>Instantiates a character (or the horse) standing at the origin; humanoids get the standing pose.</summary>
        internal static GameObject Spawn(string who, Transform parent)
        {
            string path = PrefabFor(who);
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(path);
            if (prefab == null)
            {
                Debug.LogWarning($"VIKRAM ROUGHCUT PROOF: missing prefab {path}");
                return null;
            }
            var wrapper = new GameObject(who).transform;
            wrapper.SetParent(parent, false);
            var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, wrapper);
            var animator = instance.GetComponentInChildren<Animator>();
            if (animator != null && animator.avatar != null && animator.avatar.isHuman)
            {
                // MPFB prefabs carry the Animator on their root: turn their face to +Z inside the wrapper first.
                Transform head = animator.GetBoneTransform(HumanBodyBones.Head);
                Transform eyeL = animator.GetBoneTransform(HumanBodyBones.LeftEye);
                Transform eyeR = animator.GetBoneTransform(HumanBodyBones.RightEye);
                Vector3 face = Vector3.forward;
                if (head != null && eyeL != null && eyeR != null) face = (eyeL.position + eyeR.position) / 2f - head.position;
                else
                {
                    Transform l = animator.GetBoneTransform(HumanBodyBones.LeftUpperArm), r = animator.GetBoneTransform(HumanBodyBones.RightUpperArm);
                    if (l != null && r != null) face = Vector3.Cross(l.position - r.position, Vector3.up);
                }
                face.y = 0f;
                if (face.sqrMagnitude > 1e-8f)
                    instance.transform.rotation = Quaternion.AngleAxis(Vector3.SignedAngle(face.normalized, Vector3.forward, Vector3.up), Vector3.up) * instance.transform.rotation;
                float before = Feet(animator);
                var handler = new HumanPoseHandler(animator.avatar, animator.transform);
                var pose = new HumanPose();
                handler.GetHumanPose(ref pose);
                RoughCutImport.Stand(ref pose);
                handler.SetHumanPose(ref pose);
                handler.Dispose();
                instance.transform.position += Vector3.up * (before - Feet(animator));
            }
            return wrapper.gameObject;
        }

        private static float Feet(Animator animator)
        {
            float y = float.MaxValue;
            foreach (var bone in new[] { HumanBodyBones.LeftFoot, HumanBodyBones.RightFoot, HumanBodyBones.LeftToes, HumanBodyBones.RightToes })
            {
                Transform t = animator.GetBoneTransform(bone);
                if (t != null) y = Mathf.Min(y, t.position.y);
            }
            return y == float.MaxValue ? 0f : y;
        }

        private static void Face(Transform actor, Vector3 target)
        {
            Vector3 d = target - actor.position;
            d.y = 0f;
            if (d.sqrMagnitude > 1e-4f) actor.rotation = Quaternion.LookRotation(d, Vector3.up);
        }

        // ------------------------------------------------------------------------------------------ line-ups

        private static IEnumerable<string> RenderLineups(string output)
        {
            var manifest = RoughCutImport.ReadJson(RoughCutImport.ManifestPath);
            List<string> people = manifest.Child("cast").Keys.OrderBy(k => Mpfb.Contains(k) ? 0 : 1).ThenBy(k => k).ToList();
            var files = new List<string>();
            const int perSheet = 7;
            for (int sheet = 0; sheet * perSheet < people.Count; sheet++)
            {
                var group = people.Skip(sheet * perSheet).Take(perSheet).ToList();
                files.AddRange(Lineup($"Cast_Lineup_{sheet + 1}", group, output, 1.1f));
            }
            files.AddRange(Lineup("Props_Horse", new List<string> { "Horse" }, output, 3f));
            files.AddRange(PropsSheet(manifest, output));
            return files;
        }

        private static void Studio(Transform root)
        {
            var floorMat = new Material(Shader.Find("Universal Render Pipeline/Lit"));
            floorMat.SetColor("_BaseColor", new Color(.16f, .15f, .14f));
            floorMat.SetFloat("_Smoothness", .1f);
            var floor = GameObject.CreatePrimitive(PrimitiveType.Plane);
            floor.transform.SetParent(root);
            floor.transform.localScale = Vector3.one * 6f;
            floor.GetComponent<Renderer>().sharedMaterial = floorMat;
            SeriesBuildKit.MakeLight("Key", root, LightType.Directional, new Color(1f, .92f, .8f), 1.8f, Vector3.zero, Quaternion.Euler(35f, 150f, 0f));
            SeriesBuildKit.MakeLight("Fill", root, LightType.Directional, new Color(.6f, .7f, .9f), .5f, Vector3.zero,
                Quaternion.Euler(15f, 220f, 0f), shadows: LightShadows.None);
            RenderSettings.ambientMode = AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(.38f, .4f, .45f);
            RenderSettings.ambientEquatorColor = new Color(.25f, .23f, .21f);
            RenderSettings.ambientGroundColor = new Color(.08f, .07f, .06f);
        }

        private static IEnumerable<string> Lineup(string name, List<string> who, string output, float spacing)
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var root = new GameObject("Line-up").transform;
            Studio(root);
            var actors = new List<GameObject>();
            float x = 0f;
            foreach (string id in who)
            {
                GameObject actor = Spawn(id, root);
                if (actor == null) continue;
                actor.transform.position = new Vector3(x, 0f, 0f);
                actor.transform.rotation = Quaternion.Euler(0f, id == "Horse" ? 120f : 180f, 0f); // face the camera at -Z
                actors.Add(actor);
                x += spacing;
            }
            if (actors.Count == 0) yield break;
            float width = x - spacing;
            Camera cam = SeriesBuildKit.ShotCamera(root, 30f, false);
            cam.backgroundColor = new Color(.2f, .2f, .21f);
            cam.orthographic = true;
            cam.orthographicSize = Mathf.Max(1.3f, (width + spacing) / 2f / ((float)Width / Height));
            cam.transform.SetPositionAndRotation(new Vector3(width / 2f, cam.orthographicSize * .95f, -12f), Quaternion.Euler(4f, 0f, 0f));
            var skins = new BakedSkinning(root.gameObject);
            skins.UpdateGeometry();
            Object.DestroyImmediate(CharacterImport.Grab(cam, Width, Height));
            Texture2D image = CharacterImport.Grab(cam, Width, Height);
            // Side view in the same image strip, to show nobody is lying down or turned away.
            foreach (GameObject a in actors) a.transform.rotation = Quaternion.Euler(0f, 90f, 0f) * a.transform.rotation;
            skins.UpdateGeometry();
            Texture2D side = CharacterImport.Grab(cam, Width, Height);
            skins.Dispose();
            var sheet = new Texture2D(Width, Height * 2, TextureFormat.RGB24, false);
            sheet.SetPixels(0, Height, Width, Height, image.GetPixels());
            sheet.SetPixels(0, 0, Width, Height, side.GetPixels());
            sheet.Apply(false);
            string file = Path.Combine(output, $"{name}.png");
            File.WriteAllBytes(file, sheet.EncodeToPNG());
            Object.DestroyImmediate(image);
            Object.DestroyImmediate(side);
            Object.DestroyImmediate(sheet);
            Debug.Log($"VIKRAM ROUGHCUT LINEUP {name}: {string.Join(", ", who)} -> {file}");
            yield return file;
        }

        private static IEnumerable<string> PropsSheet(Dictionary<string, object> manifest, string output)
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var root = new GameObject("Props").transform;
            Studio(root);
            var ids = manifest.Child("props").Keys.Where(k => k != "Horse").OrderBy(k => k).ToList();
            int columns = 5;
            for (int i = 0; i < ids.Count; i++)
            {
                var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{RoughCutImport.Prefabs}/Props/{ids[i]}.prefab");
                if (prefab == null) continue;
                var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab, root);
                instance.transform.position = new Vector3((i % columns) * .3f, .01f, -(i / columns) * .4f);
            }
            Camera cam = SeriesBuildKit.ShotCamera(root, 30f, false);
            cam.backgroundColor = new Color(.2f, .2f, .21f);
            cam.transform.SetPositionAndRotation(new Vector3(.6f, 1.55f, -1.2f), Quaternion.Euler(62f, 0f, 0f));
            var skins = new BakedSkinning(root.gameObject);
            skins.UpdateGeometry();
            Object.DestroyImmediate(CharacterImport.Grab(cam, Width, Height));
            Texture2D image = CharacterImport.Grab(cam, Width, Height);
            skins.Dispose();
            string file = Path.Combine(output, "Props_Sheet.png");
            File.WriteAllBytes(file, image.EncodeToPNG());
            Object.DestroyImmediate(image);
            yield return file;
        }
    }
}
