using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using Vikram.Dialogue;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// Lip-sync check for the MPFB cast: Gopal and Vikram in face close-ups (split screen) speaking the
    /// Chapter 1 SC04 dialogue track with the Hindi visemes, rendered frame by frame at 24 fps, plus a
    /// sheet of the 13 mouth shapes on one face. ffmpeg then muxes the frames with the soundtrack.
    /// Batch: <c>-executeMethod Vikram.Editor.Series.LipSyncCheck.RenderAll [-lipStep 1] [-lipEnd 60]</c>.
    /// </summary>
    public static class LipSyncCheck
    {
        private const string Track = "Assets/Art/E01/SC04/Unity_Visemes.json";
        private const int Fps = 24;
        private const int Width = 1280, Height = 720;

        private static string RepoRoot => Path.GetFullPath(Path.Combine(Application.dataPath, "..", ".."));

        [MenuItem("Vikram/Characters/Render Lip-Sync Check")]
        public static void RenderAll()
        {
            var (cams, castRoot) = BuildScene();
            RenderVisemeSheet(cams[0], castRoot.transform.Find("Gopal").gameObject);
            RenderTrack(cams, castRoot);
        }

        private static (Camera[] cams, GameObject root) BuildScene()
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var root = new GameObject("Cast");
            var lights = new GameObject("Lights").transform;
            var cams = new List<Camera>();
            var actors = new[] { ("Gopal", new Vector3(-1.5f, 0, 0)), ("Vikram", new Vector3(1.5f, 0, 0)) };
            foreach (var (name, position) in actors)
            {
                var prefab = AssetDatabase.LoadAssetAtPath<GameObject>($"{CharacterImport.CharactersRoot}/{name}/{name}.prefab");
                var actor = (GameObject)PrefabUtility.InstantiatePrefab(prefab, root.transform);
                actor.name = name;
                actor.transform.SetPositionAndRotation(position, Quaternion.identity);
                Transform head = actor.GetComponent<Animator>().GetBoneTransform(HumanBodyBones.Head);
                var eyes = actor.GetComponentsInChildren<SkinnedMeshRenderer>().First(r => r.name.Contains("high_poly"));
                Vector3 face = eyes.bounds.center;
                Vector3 forward = CharacterImport.FaceForward(actor, head);
                Camera cam = SeriesBuildKit.ShotCamera(root.transform, 21f, false);
                cam.name = $"Face {name}";
                cam.backgroundColor = new Color(0.13f, 0.125f, 0.125f);
                Vector3 eye = face + Quaternion.AngleAxis(name == "Gopal" ? 22f : -22f, Vector3.up) * forward * 0.95f + Vector3.up * 0.02f;
                cam.transform.SetPositionAndRotation(eye, Quaternion.LookRotation(face - Vector3.up * 0.035f - eye));
                cams.Add(cam);
                if (lights.childCount == 0)
                {
                    Quaternion toward = Quaternion.LookRotation(-forward);
                    SeriesBuildKit.MakeLight("Key", lights, LightType.Directional, new Color(1f, 0.9f, 0.78f), 2.0f, Vector3.zero,
                        Quaternion.AngleAxis(-30f, Vector3.up) * toward * Quaternion.Euler(30f, 0, 0));
                    SeriesBuildKit.MakeLight("Fill", lights, LightType.Directional, new Color(0.62f, 0.7f, 0.9f), 0.55f, Vector3.zero,
                        Quaternion.AngleAxis(45f, Vector3.up) * toward * Quaternion.Euler(8f, 0, 0), shadows: LightShadows.None);
                    SeriesBuildKit.MakeLight("Rim", lights, LightType.Directional, new Color(1f, 0.82f, 0.6f), 1.4f, Vector3.zero,
                        Quaternion.AngleAxis(160f, Vector3.up) * toward * Quaternion.Euler(25f, 0, 0), shadows: LightShadows.None);
                }
            }
            RenderSettings.ambientMode = AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(0.32f, 0.34f, 0.4f);
            RenderSettings.ambientEquatorColor = new Color(0.22f, 0.2f, 0.19f);
            RenderSettings.ambientGroundColor = new Color(0.08f, 0.07f, 0.06f);
            var profile = AssetDatabase.LoadAssetAtPath<VolumeProfile>($"{CharacterImport.CharactersRoot}/Gopal/Review/Gopal_Review_Look.asset");
            if (profile != null)
                SeriesBuildKit.MakeVolume("Look", root.transform, profile, 10f);
            return (cams.ToArray(), root);
        }

        private static void Warm(Camera cam)
        {
            ShaderUtil.allowAsyncCompilation = false;
            Object.DestroyImmediate(CharacterImport.Grab(cam, 320, 320));
            Object.DestroyImmediate(CharacterImport.Grab(cam, 320, 320));
        }

        /// <summary>The 13 Hindi mouth shapes on one face, labelled in the file name order of hindi_visemes.json.</summary>
        private static void RenderVisemeSheet(Camera cam, GameObject actor)
        {
            var rig = HindiVisemeRig.Bind(actor.GetComponentsInChildren<SkinnedMeshRenderer>(true));
            using var skin = new BakedSkinning(actor);
            skin.UpdateGeometry();
            Warm(cam);
            var weights = new float[HindiVisemeSampler.Names.Length];
            const int tile = 300;
            int cols = 7, rows = 2;
            var sheet = new Texture2D(cols * tile, rows * tile, TextureFormat.RGB24, false);
            for (int i = 0; i <= HindiVisemeSampler.Names.Length; i++)
            {
                System.Array.Clear(weights, 0, weights.Length);
                if (i < weights.Length)
                    weights[i] = 1f;
                rig.Apply(weights, 0f);
                skin.UpdateGeometry();
                Texture2D shot = CharacterImport.Grab(cam, tile, tile);
                int col = i % cols, row = rows - 1 - i / cols;
                sheet.SetPixels(col * tile, row * tile, tile, tile, shot.GetPixels());
                Object.DestroyImmediate(shot);
            }
            System.Array.Clear(weights, 0, weights.Length);
            rig.Apply(weights, 0f);
            sheet.Apply(false);
            skin.UpdateGeometry();
            string outPng = Path.Combine(RepoRoot, "Blender", "Previews", "Gopal_MPFB_Visemes_Unity.png");
            File.WriteAllBytes(outPng, sheet.EncodeToPNG());
            Debug.Log($"VIKRAM LIPSYNC viseme sheet {outPng} ({string.Join(" ", HindiVisemeSampler.Names)} Rest)");
        }

        private static void RenderTrack(Camera[] cams, GameObject castRoot)
        {
            var track = AssetDatabase.LoadAssetAtPath<TextAsset>(Track);
            var lips = new DialogueLipSync(castRoot, track.text);
            int step = int.Parse(SeriesBuildKit.Arg("-lipStep", "1"));
            float endSeconds = float.Parse(SeriesBuildKit.Arg("-lipEnd", "60"), System.Globalization.CultureInfo.InvariantCulture);
            string dir = Path.Combine(RepoRoot, "Renders", "LipSync", "SC04");
            Directory.CreateDirectory(dir);
            foreach (string old in Directory.GetFiles(dir, "frame_*.png"))
                File.Delete(old);
            using var skin = new BakedSkinning(castRoot);
            skin.UpdateGeometry();
            foreach (Camera cam in cams)
                Warm(cam);
            int half = Width / 2, frames = Mathf.CeilToInt(endSeconds * Fps), written = 0;
            var frame = new Texture2D(Width, Height, TextureFormat.RGB24, false);
            for (int f = 0; f < frames; f += step)
            {
                lips.Apply(f / (float)Fps);
                skin.UpdateGeometry();
                for (int c = 0; c < cams.Length; c++)
                {
                    Texture2D shot = CharacterImport.Grab(cams[c], half, Height);
                    frame.SetPixels(c * half, 0, half, Height, shot.GetPixels());
                    Object.DestroyImmediate(shot);
                }
                frame.Apply(false);
                File.WriteAllBytes(Path.Combine(dir, $"frame_{f / step:D5}.png"), frame.EncodeToPNG());
                written++;
            }
            Debug.Log($"VIKRAM LIPSYNC {lips.BoundSpeakerCount} speakers, {lips.BoundMouthShapeCount} mouth shapes, " +
                      $"{written} frames (step {step}) into {dir}");
        }
    }
}
