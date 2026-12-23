using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using Vikram.Series;
using static Vikram.Editor.Series.SeriesBuildKit;
using Object = UnityEngine.Object;

namespace Vikram.Editor.Series
{
    /// <summary>
    /// Builds and renders the reusable 15-second series intro and the end credits for one episode.
    /// Per-episode text comes from Production/Series/Episodes/&lt;EP&gt;.json via build_series_cards.py.
    /// Menu: Tools ▸ Vikram ▸ Series. Batch: -executeMethod Vikram.Editor.Series.BuildSeriesCards.BuildAndRender -vikramEpisode E01
    /// </summary>
    public static class BuildSeriesCards
    {
        private static readonly Color Red = new(.86f, .02f, .03f);
        private static readonly Color Ember = new(6f, 1.7f, .3f);
        private static readonly Color Gold = new(.92f, .72f, .38f);
        private static readonly Color Paper = new(.95f, .93f, .9f);

        public static string IntroScene(string ep) => $"{Root}/Episodes/{ep}/{ep}_SeriesIntro.unity";
        public static string CreditsScene(string ep) => $"{Root}/Episodes/{ep}/{ep}_SeriesCredits.unity";

        [MenuItem("Tools/Vikram/Series/Build Intro and Credits (E01)")]
        public static void BuildE01()
        {
            if (!Application.isBatchMode && !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            Build("E01");
        }

        [MenuItem("Tools/Vikram/Series/Render Intro and Credits Proofs (E01)")]
        public static void ProofsE01()
        {
            Build("E01");
            string output = Path.GetFullPath(Path.Combine(Application.dataPath, "../../Renders/Series/E01_proofs"));
            Render(IntroScene("E01"), Path.Combine(output, "Intro"), 1280, 720, 24);
            Render(CreditsScene("E01"), Path.Combine(output, "Credits"), 1280, 720, 48);
        }

        public static void BuildAndRender()
        {
            string ep = Arg("-vikramEpisode", "E01");
            string output = Arg("-vikramOutput", Path.GetFullPath(Path.Combine(Application.dataPath, $"../../Renders/Series/{ep}")));
            int width = int.Parse(Arg("-vikramWidth", "2560"));
            int height = int.Parse(Arg("-vikramHeight", "1440"));
            int step = int.Parse(Arg("-vikramStep", "1"));
            string only = Arg("-vikramOnly", "");
            Build(ep);
            if (only != "credits") Render(IntroScene(ep), Path.Combine(output, "Intro"), width, height, step);
            if (only != "intro") Render(CreditsScene(ep), Path.Combine(output, "Credits"), width, height, step);
        }

        public static void Build(string ep)
        {
            ConfigureImporters(ep);
            BuildIntro(ep);
            BuildCredits(ep);
            AssetDatabase.SaveAssets();
        }

        // ================================================================== INTRO

        private static void BuildIntro(string ep)
        {
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var text = new TextLibrary($"{Root}/Text", $"{Root}/Episodes/{ep}/Text");
            var root = new GameObject($"Series Intro ({ep})");
            var seq = root.AddComponent<SeriesSequence>();
            seq.duration = 15f;
            seq.fps = 24;
            Camera cam = ShotCamera(root.transform, 34f, skybox: true);
            seq.shotCamera = cam;
            var floats = new List<FloatTrack>();
            var transforms = new List<TransformTrack>();
            var particles = new List<ParticleCue>();
            var flickers = new List<FlickerLight>();
            Material ember = Particle("FX_Ember", 2.4f, 1.6f);
            Material dust = Particle("FX_Dust", 1.6f, .7f);

            // ---------------- night look, sky and fog shared by both stages
            Vector3 camStart = new(1.2f, .75f, 4.2f), camMid = new(.8f, 1.15f, 3.3f), camEnd = new(.1f, 1.7f, 1.7f);
            Vector3 aimStart = new(-2.6f, 2.3f, -4.6f), aimMid = new(-2.4f, 2.5f, -4.4f), aimEnd = new(-2.1f, 2.1f, -5.1f);
            Vector3 viewFlat = Vector3.ProjectOnPlane(aimStart - camStart, Vector3.up).normalized;
            Vector3 moonDir = Quaternion.LookRotation(viewFlat) * Quaternion.Euler(-16f, -15f, 0f) * Vector3.forward;
            var sky = new Material(Shader.Find("Vikram/Series/Night Sky"));
            sky.SetVector("_MoonDirection", moonDir);
            sky = Save(sky, "Sky_Moonlit_Night");
            RenderSettings.skybox = sky;
            RenderSettings.ambientMode = AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(.055f, .07f, .11f);
            RenderSettings.ambientEquatorColor = new Color(.035f, .038f, .05f);
            RenderSettings.ambientGroundColor = new Color(.012f, .011f, .012f);
            RenderSettings.fog = true;
            RenderSettings.fogMode = FogMode.ExponentialSquared;
            RenderSettings.fogColor = new Color(.055f, .068f, .095f);
            RenderSettings.fogDensity = .038f;

            VolumeProfile look = Profile($"{Root}/Settings/Intro_Look.asset", p => FilmLook(p, .35f, 22f, -6f,
                new Color(.3f, .42f, .6f), new Color(.85f, .58f, .38f), .85f, .4f, .32f, -6f));
            MakeVolume("Look", root.transform, look, 0f);
            VolumeProfile dofProfile = Profile($"{Root}/Settings/Intro_DepthOfField.asset", p =>
            {
                var d = p.Add<DepthOfField>(true);
                d.mode.Override(DepthOfFieldMode.Bokeh);
                d.focusDistance.Override(6f);
                d.aperture.Override(2.2f);
                d.focalLength.Override(55f);
                d.bladeCount.Override(7);
            });
            Volume dof = MakeVolume("Depth of field (smashan)", root.transform, dofProfile, 10f, 0f);
            VolumeProfile emblemGrade = Profile($"{Root}/Settings/Intro_EmblemGrade.asset", p =>
            {
                var st = p.Add<SplitToning>(true);
                st.shadows.Override(new Color(.5f, .5f, .5f));
                st.highlights.Override(new Color(.5f, .5f, .5f));
                p.Add<WhiteBalance>(true).temperature.Override(4f);
                var c = p.Add<ColorAdjustments>(true);
                c.saturation.Override(12f);
                c.postExposure.Override(.55f);
            });
            Volume emblemVolume = MakeVolume("Emblem grade", root.transform, emblemGrade, 5f, 1f);

            // ================= STAGE A: Naastik emblem (0 – 4.2 s)
            Vector3 a0 = new(0f, 60f, 200f);
            var stageA = new GameObject("Stage A | Naastik emblem").transform;
            stageA.SetParent(root.transform, false);
            Card("Backdrop", stageA, Unlit("Backdrop_Black", new Color(.004f, .004f, .006f)), a0 + new Vector3(0, 0, -9f), Quaternion.Euler(0, 180, 0), new Vector2(80, 50));
            Renderer redGlow = Card("Glow | emblem back light", stageA, Glow("Glow_EmblemRed", new Color(.9f, .05f, .03f), 2.2f, .08f, 0, 0, 3), a0 + new Vector3(0, 0, -1.4f), Quaternion.Euler(0, 180, 0), new Vector2(7.5f, 7.5f));
            GameObject emblem = Instantiate($"{Root}/Brand/Models/Naastik_Emblem3D.fbx", stageA);
            emblem.name = "Naastik emblem";
            emblem.transform.position = a0;
            Material eRed = Lit("Emblem_Red", new Color(.7f, .012f, .016f), .62f, 0, new Color(.9f, .02f, .02f) * .6f);
            Material eBar = Lit("Emblem_BarRed", new Color(.42f, .006f, .01f), .55f, 0, new Color(.5f, .01f, .01f) * .2f);
            Material eWhite = Lit("Emblem_White", new Color(.86f, .85f, .83f), .7f, 0, new Color(1f, .95f, .9f) * .25f);
            Material eBlack = Lit("Emblem_Black", new Color(.012f, .012f, .014f), .82f);
            Remap(emblem, n => n.Contains("barred") ? eBar : n.Contains("red") ? eRed : n.Contains("white") ? eWhite : n.Contains("black") ? eBlack : null);
            Transform Part(string n) => emblem.GetComponentsInChildren<Transform>(true).First(t => t.name == n);
            Transform ringT = Part("Emblem_OuterRing"), whiteT = Part("Emblem_WhiteRing"), barT = Part("Emblem_Bar"), glyphT = Part("Emblem_Glyph"),
                      dotT = Part("Emblem_Dot"), plateT = Part("Emblem_Backplate");
            Debug.Log($"VIKRAM SERIES emblem glyph bounds {glyphT.GetComponent<Renderer>().bounds} root {a0}");

            TransformTrack Track(string n, Transform t, params PoseKey[] k) { var tr = new TransformTrack { name = n, target = t, keys = k }; transforms.Add(tr); return tr; }
            Vector3 Z = Vector3.zero;
            Track("Backplate", plateT, Rel(0, plateT, Z, Z, .001f), Rel(.2f, plateT, Z, Z, .001f, SeriesEase.Hold), Rel(.9f, plateT, Z, Z, 1f, SeriesEase.OutCubic));
            Track("Outer ring", ringT, Rel(0, ringT, Z, new Vector3(0, 0, -150), .001f), Rel(.3f, ringT, Z, new Vector3(0, 0, -150), .001f, SeriesEase.Hold), Rel(1.15f, ringT, Z, Z, 1f, SeriesEase.OutBack));
            Track("White ring", whiteT, Rel(0, whiteT, Z, new Vector3(0, 0, 120), .001f), Rel(.55f, whiteT, Z, new Vector3(0, 0, 120), .001f, SeriesEase.Hold), Rel(1.2f, whiteT, Z, Z, 1f, SeriesEase.OutCubic));
            Track("Glyph", glyphT, Rel(0, glyphT, new Vector3(0, 0, -.9f), Z, .001f), Rel(1.05f, glyphT, new Vector3(0, 0, -.9f), Z, .5f, SeriesEase.Hold), Rel(1.5f, glyphT, Z, Z, 1f, SeriesEase.OutBack));
            Vector3 barFrom = new(4.2f, 1.0f, .6f);
            Track("Bar slam", barT, Rel(0, barT, barFrom, Z, 1f), Rel(1.32f, barT, barFrom, Z, 1f, SeriesEase.Hold), Rel(1.6f, barT, Z, Z, 1f, SeriesEase.OutExpo));
            Track("Dot pop", dotT, Rel(0, dotT, Z, Z, .001f), Rel(2.1f, dotT, Z, Z, .001f, SeriesEase.Hold), Rel(2.32f, dotT, Z, Z, 1.35f, SeriesEase.OutCubic), Rel(2.5f, dotT, Z, Z, 1f));
            Track("Emblem drift", emblem.transform, Rel(0, emblem.transform, Z, new Vector3(0, 10, 0), 1f), Rel(3.55f, emblem.transform, Z, new Vector3(0, -5, 0), 1.04f, SeriesEase.Linear),
                Rel(4.15f, emblem.transform, new Vector3(0, 0, 1.6f), new Vector3(0, -8, 0), 1.25f, SeriesEase.InCubic));
            var emRed = new FloatTrack { name = "Emblem red flare", kind = FloatTarget.MaterialColorScale, property = "_EmissionColor", baseColor = new Color(.9f, .02f, .02f),
                renderers = new[] { ringT, barT, dotT }.Select(t => t.GetComponent<Renderer>()).ToArray(),
                keys = new[] { F(0, .5f), F(1.55f, .55f), F(1.62f, 3.2f, SeriesEase.OutExpo), F(2.3f, .7f), F(2.36f, 2f, SeriesEase.OutExpo), F(2.9f, .65f), F(3.55f, .7f), F(3.95f, 6f, SeriesEase.InCubic) } };
            var emWhite = new FloatTrack { name = "Glyph flare", kind = FloatTarget.MaterialColorScale, property = "_EmissionColor", baseColor = new Color(1f, .9f, .8f),
                renderers = new[] { glyphT.GetComponent<Renderer>(), whiteT.GetComponent<Renderer>() },
                keys = new[] { F(0, .25f), F(1.3f, .25f), F(1.5f, 1.4f, SeriesEase.OutExpo), F(2.2f, .3f), F(3.55f, .3f), F(3.95f, 4f, SeriesEase.InCubic) } };
            floats.Add(emRed);
            floats.Add(emWhite);
            floats.Add(new FloatTrack { name = "Red back glow", kind = FloatTarget.MaterialFloat, property = "_Intensity", renderers = new[] { redGlow },
                keys = new[] { F(0, 0), F(.4f, .25f), F(1.58f, .35f), F(1.65f, 1.4f, SeriesEase.OutExpo), F(2.6f, .55f), F(3.6f, .6f), F(4.0f, 2.5f, SeriesEase.InCubic) } });

            Light key = MakeLight("Key | warm spot", stageA, LightType.Spot, new Color(1f, .9f, .78f), 0f, a0 + new Vector3(-2.6f, 2.8f, 4.6f),
                Quaternion.LookRotation(a0 - (a0 + new Vector3(-2.6f, 2.8f, 4.6f))), 18f, 38f);
            Light rim = MakeLight("Rim | red", stageA, LightType.Point, new Color(1f, .12f, .08f), 0f, a0 + new Vector3(1.2f, 1.1f, -1.2f), Quaternion.identity, 5f, 0, LightShadows.None);
            Light glint = MakeLight("Glint | sweep", stageA, LightType.Spot, new Color(1f, .95f, .9f), 0f, a0 + new Vector3(3f, 1.5f, 3.5f), Quaternion.LookRotation(-new Vector3(3f, 1.5f, 3.5f)), 14f, 14f, LightShadows.None);
            floats.Add(new FloatTrack { name = "Key light", kind = FloatTarget.LightIntensity, light = key, keys = new[] { F(0, 0), F(.25f, 0), F(1.2f, 28f), F(3.6f, 30f), F(4.1f, 6f) } });
            floats.Add(new FloatTrack { name = "Emblem grade", kind = FloatTarget.VolumeWeight, volume = emblemVolume, keys = new[] { F(0, 1), F(4.2f, 0, SeriesEase.Hold) } });
            floats.Add(new FloatTrack { name = "Rim light", kind = FloatTarget.LightIntensity, light = rim, keys = new[] { F(0, 0), F(.5f, 3f), F(1.6f, 7f, SeriesEase.OutExpo), F(3.6f, 5f), F(4.1f, 12f) } });
            floats.Add(new FloatTrack { name = "Glint", kind = FloatTarget.LightIntensity, light = glint, keys = new[] { F(0, 0), F(2.55f, 0), F(2.9f, 22f), F(3.4f, 0) } });
            transforms.Add(new TransformTrack { name = "Glint sweep", target = glint.transform, keys = new[] {
                Key(2.5f, glint.transform.localPosition, Quaternion.LookRotation(a0 + new Vector3(1.2f, .6f, 0) - glint.transform.position).eulerAngles, 1f),
                Key(3.45f, glint.transform.localPosition, Quaternion.LookRotation(a0 + new Vector3(-1.2f, -.6f, 0) - glint.transform.position).eulerAngles, 1f, SeriesEase.InOutCubic) } });

            ParticleSystem embersA = Particles("Embers (emblem)", stageA, a0 + new Vector3(0, -2.2f, -.4f), ember, 11, new Vector3(6f, .2f, 2f),
                new Color(1f, .45f, .12f), new Color(1f, .2f, .05f), 26f, new Vector2(2.5f, 4.5f), new Vector2(.4f, .9f), new Vector2(.015f, .045f), -.06f, .5f);
            ParticleSystem slam = Particles("Sparks (bar slam)", stageA, a0 + new Vector3(.4f, -.5f, .3f), ember, 12, new Vector3(.3f, 0, 0),
                new Color(1f, .6f, .2f), new Color(1f, .3f, .08f), 0, new Vector2(.5f, 1.2f), new Vector2(2.5f, 6f), new Vector2(.012f, .03f), .5f, .2f, 90, true, .6f, new Vector3(0, .3f, 1f), 70f);
            ParticleSystem burstA = Particles("Embers (dissolve)", stageA, a0 + new Vector3(0, 0, .2f), ember, 13, new Vector3(1f, 0, 0),
                new Color(1f, .5f, .15f), new Color(1f, .15f, .05f), 0, new Vector2(.8f, 1.6f), new Vector2(1.5f, 4.5f), new Vector2(.02f, .06f), -.1f, .8f, 260, false, .3f, new Vector3(0, 0, 1f), 85f);
            particles.Add(new ParticleCue { name = "Embers A", system = embersA, start = -3f, end = 4.3f });
            particles.Add(new ParticleCue { name = "Bar slam sparks", system = slam, start = 1.58f, end = 4.3f });
            particles.Add(new ParticleCue { name = "Dissolve", system = burstA, start = 3.72f, end = 4.3f });

            // ================= STAGE B: smashan title (4.2 – 15 s)
            var stageB = new GameObject("Stage B | Smashan").transform;
            stageB.SetParent(root.transform, false);
            GameObject set = Instantiate($"{Root}/Intro/Models/Intro_Smashan.fbx", stageB);
            set.name = "Smashan set";
            var leafTex = AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Intro/Textures/Banyan_LeafCluster_Atlas.png");
            Material ground = Triplanar("Set_AshEarth", "dry_ground_rocks", new Color(.62f, .58f, .54f), 3.2f, .8f, 0, .35f);
            Material path = Triplanar("Set_WornPath", "brown_mud_dry", new Color(.7f, .64f, .58f), 2.6f, .7f, 0, .3f);
            Material brick = Triplanar("Set_PlasteredBrick", "plastered_stone_wall", new Color(.78f, .74f, .68f), 2.2f, .8f, 0, .3f, 1f, null, .35f);
            Material lime = Triplanar("Set_LimeWash", "white_rough_plaster", new Color(.86f, .84f, .8f), 1.8f, .75f, 0, .22f, .8f, null, .3f);
            Material wood = Triplanar("Set_DarkWood", "weathered_brown_planks", new Color(.55f, .48f, .42f), 1.2f, .8f);
            Material bark = Triplanar("Set_BanyanBark", "bark_brown_02", new Color(.62f, .55f, .5f), 1.4f, .7f, 0, .3f, 1.3f);
            Material roots = Triplanar("Set_AerialRoots", "bark_brown_02", new Color(.5f, .42f, .36f), .9f, .6f, 0, .35f, 1f, null, -100f, true);
            Material leaves = Cutout("Set_BanyanLeaves", leafTex, new Color(.62f, .78f, .58f));
            Material cloth = Triplanar("Set_HangingCloth", "waffle_pique_cotton", new Color(.92f, .9f, .86f), .35f, .5f, 0, .08f, .6f, null, -100f, true);
            Material ash = Triplanar("Set_AshAndChar", "mud_cracked_dry_03", new Color(.3f, .29f, .28f), 1.5f, .6f, 0, .4f, 1f, new Color(.6f, .12f, .02f) * .25f);
            Material marker = Lit("Set_MarigoldAndOfferings", new Color(.9f, .42f, .05f), .35f);
            Material rope = Lit("Set_Rope", new Color(.42f, .34f, .22f), .2f);
            Material skin = Lit("Set_AnkleSkin", new Color(.38f, .24f, .17f), .4f);
            Remap(set, n => n.Contains("leaf card") ? leaves : n.Contains("ash earth") ? ground : n.Contains("worn path") ? path :
                n.Contains("plastered brick") ? brick : n.Contains("lime") ? lime : n.Contains("dark wood") ? wood :
                n.Contains("aerial root") ? roots : n.Contains("bark") ? bark : n.Contains("cloth") ? cloth : n.Contains("ash and char") ? ash :
                n.Contains("marker") ? marker : n.Contains("rope") ? rope : n.Contains("skin") ? skin : null);
            Renderer chabutra = set.GetComponentsInChildren<Renderer>().FirstOrDefault(r => r.name.StartsWith("Chabutra | platform"));
            Renderer trunk = set.GetComponentsInChildren<Renderer>().FirstOrDefault(r => r.name.StartsWith("Banyan | main trunk"));
            Debug.Log($"VIKRAM SERIES axis check: chabutra {chabutra?.bounds.center} (Blender 2.6,1.3,~0.2), trunk {trunk?.bounds.center} (Blender ~4.5,4.5)");

            // Blender (x, y, z) -> Unity (-x, z, -y) for the project's FBX axes.
            static Vector3 B(float x, float y, float z) => new(-x, z, -y);

            // Vikram carrying Betal, as a moonlit silhouette near the chabutra.
            GameObject carry = Instantiate($"{Root}/Intro/Models/Intro_VikramBetal_Carry.fbx", stageB);
            carry.name = "Vikram carries Betal";
            Vector3 carryPos = new(-2.0f, 0f, -2.4f);
            carry.transform.position = carryPos;
            carry.transform.rotation = Quaternion.LookRotation(Vector3.ProjectOnPlane(camStart - carryPos, Vector3.up)) * Quaternion.Euler(0, 180 + 35, 0);
            Material charSkin = Lit("Char_Skin", new Color(.36f, .22f, .15f), .38f);
            Material charIndigo = Triplanar("Char_Indigo", "waffle_pique_cotton", new Color(.11f, .14f, .26f), .12f, .35f, 0, .05f, .6f);
            Material charLinen = Triplanar("Char_Linen", "waffle_pique_cotton", new Color(.72f, .7f, .64f), .12f, .35f, 0, .05f, .6f);
            Material charGrey = Triplanar("Char_GreyCotton", "waffle_pique_cotton", new Color(.38f, .37f, .35f), .12f, .35f, 0, .05f, .6f);
            Material charOchre = Triplanar("Char_OchreSash", "waffle_pique_cotton", new Color(.55f, .36f, .12f), .1f, .35f, 0, .05f, .6f);
            Material charLeather = Triplanar("Char_Leather", "brown_leather", new Color(.5f, .35f, .25f), .25f, .8f);
            Material charBronze = Lit("Char_Bronze", new Color(.5f, .36f, .18f), .55f, .85f);
            Material charHair = Lit("Char_Hair", new Color(.025f, .02f, .018f), .45f);
            Material charEye = Lit("Char_Sclera", new Color(.78f, .74f, .68f), .8f);
            Material charIris = Lit("Char_Iris", new Color(.12f, .07f, .04f), .85f);
            Remap(carry, n => n.Contains("skin") || n.Contains("lip") || n.Contains("nail") ? charSkin : n.Contains("sclera") ? charEye : n.Contains("iris") ? charIris :
                n.Contains("hair") || n.Contains("beard") || n.Contains("brow") || n.Contains("lash") || n.Contains("moustache") ? charHair :
                n.Contains("indigo") || n.Contains("collar") ? charIndigo : n.Contains("ochre") || n.Contains("sash") || n.Contains("umber") ? charOchre :
                n.Contains("leather") || n.Contains("bundle") ? charLeather : n.Contains("bronze") || n.Contains("buckle") || n.Contains("gilt") || n.Contains("thread") ? charBronze :
                n.Contains("grey") || n.Contains("gray") || n.Contains("dhusar") || n.Contains("angarkha") ? charGrey : n.Contains("linen") || n.Contains("white") || n.Contains("dhoti") ? charLinen : charLinen);

            // Fire on the cremation ground (left mid-ground) with a log pile, glow, light, embers and smoke.
            Vector3 fire = new(1.4f, 0f, -6.5f);
            Material charred = Triplanar("Set_CharredLogs", "bark_brown_02", new Color(.12f, .1f, .09f), .6f, .5f, 0, .2f, 1.2f, new Color(1f, .3f, .05f) * 1.6f);
            for (int i = 0; i < 6; i++)
            {
                var log = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
                Object.DestroyImmediate(log.GetComponent<Collider>());
                log.name = $"Pyre log {i + 1}";
                log.transform.SetParent(stageB, false);
                float a = i * 60f + (i % 2) * 17f;
                log.transform.SetPositionAndRotation(fire + new Vector3(0, .09f + (i / 3) * .13f, 0), Quaternion.Euler(0, a, 90f));
                log.transform.localScale = new Vector3(.12f, .55f, .12f);
                log.GetComponent<Renderer>().sharedMaterial = charred;
            }
            Light fireLight = MakeLight("Fire | warm point", stageB, LightType.Point, new Color(1f, .48f, .16f), 5f, fire + new Vector3(0, .7f, 0), Quaternion.identity, 11f);
            Renderer fireGlow = Card("Glow | fire", stageB, Glow("Glow_Fire", new Color(1f, .42f, .1f), 2.6f, .35f, 0, 0, 7), fire + new Vector3(0, .55f, 0), Facing(fire, camStart), new Vector2(3.2f, 2.6f));
            flickers.Add(new FlickerLight { light = fireLight, baseIntensity = 5f, amount = .35f, speed = 4.5f, seed = 2, glows = new[] { fireGlow } });
            ParticleSystem fireEmbers = Particles("Embers (pyre)", stageB, fire + new Vector3(0, .3f, 0), ember, 21, new Vector3(.8f, .2f, .6f),
                new Color(1f, .5f, .15f), new Color(1f, .22f, .06f), 34f, new Vector2(2f, 4f), new Vector2(.6f, 1.5f), new Vector2(.015f, .04f), -.12f, .7f);
            particles.Add(new ParticleCue { name = "Pyre embers", system = fireEmbers, start = -2f, end = 16f });
            for (int i = 0; i < 3; i++)
                Card($"Smoke | pyre {i + 1}", stageB, Fog($"Fog_PyreSmoke_{i}", new Color(.16f, .14f, .13f), .55f, new Vector2(1.4f, 2.2f), new Vector2(.01f, -.09f), 40 + i, 1.2f, 1.4f),
                    fire + new Vector3(-.4f + i * .45f, 2.2f + i * .3f, -.2f * i), Facing(fire, camStart), new Vector2(2.4f, 4.6f));

            // Diya on the chabutra.
            Vector3 diya = B(2.1f, 1.0f, .5f);
            Light diyaLight = MakeLight("Diya | point", stageB, LightType.Point, new Color(1f, .62f, .28f), 1.6f, diya + new Vector3(0, .12f, 0), Quaternion.identity, 4f);
            Renderer diyaGlow = Card("Glow | diya", stageB, Glow("Glow_Diya", new Color(1f, .55f, .2f), 3.2f, .3f, .04f, .12f, 9), diya + new Vector3(0, .1f, 0), Facing(diya, camStart), new Vector2(.7f, .7f));
            flickers.Add(new FlickerLight { light = diyaLight, baseIntensity = 1.6f, amount = .25f, speed = 7f, seed = 5, glows = new[] { diyaGlow } });

            // Moonlight: back light through the canopy, cool fill from the camera side.
            Light moon = MakeLight("Moon | key", stageB, LightType.Directional, new Color(.62f, .72f, 1f), 1.05f, Vector3.zero, Quaternion.LookRotation(-moonDir));
            moon.shadowStrength = .85f;
            RenderSettings.sun = moon;
            MakeLight("Moon | fill", stageB, LightType.Directional, new Color(.45f, .55f, .8f), .14f, Vector3.zero, Quaternion.LookRotation(aimStart - camStart + Vector3.down * 3f), 0, 0, LightShadows.None);

            // Fog cards: ground mist bands, a moonlit veil behind the banyan and a few near wisps.
            for (int i = 0; i < 6; i++)
            {
                float z = 4.5f - i * 4.2f;
                Vector3 p = new(-1f + (i % 2) * 1.5f, .55f + i * .08f, z);
                Card($"Mist | band {i + 1}", stageB, Fog($"Fog_Mist_{i}", new Color(.42f, .5f, .66f), .42f - i * .03f, new Vector2(2.4f, 1f), new Vector2(.018f, .004f), 60 + i, 3f),
                    p, Facing(p, camStart), new Vector2(22f, 2.6f + i * .3f));
            }
            Vector3 veil = new(-3f, 4.5f, -15f);
            Card("Mist | moonlit veil", stageB, Fog("Fog_MoonVeil", new Color(.5f, .58f, .75f), .38f, new Vector2(1.6f, .8f), new Vector2(.008f, .002f), 77, 5f, 1.3f), veil, Facing(veil, camStart), new Vector2(40f, 14f));
            ParticleSystem motes = Particles("Moon dust", stageB, new Vector3(0, 1.6f, 0), dust, 31, new Vector3(12f, 3f, 14f),
                new Color(.6f, .7f, 1f, .5f), new Color(.8f, .85f, 1f, .3f), 40f, new Vector2(5f, 8f), new Vector2(.02f, .08f), new Vector2(.008f, .018f), 0f, .2f);
            particles.Add(new ParticleCue { name = "Moon dust", system = motes, start = -8f, end = 16f });

            // Camera: low from the entrance path, craning up through the mist.
            seq.shots = new[]
            {
                new CameraShot { name = "Emblem", start = 0f, end = 4.2f, fromPosition = a0 + new Vector3(.3f, -.42f, 6.3f), toPosition = a0 + new Vector3(-.08f, -.5f, 5.4f),
                    fromEuler = new Vector3(-2.5f, 182.5f, 0), toEuler = new Vector3(-3.2f, 179.2f, 0), fov = 34f, ease = SeriesEase.Smooth },
                new CameraShot { name = "Smashan push", start = 4.2f, end = 10.9f, fromPosition = camStart, toPosition = camMid,
                    fromEuler = Quaternion.LookRotation(aimStart - camStart).eulerAngles, toEuler = Quaternion.LookRotation(aimMid - camMid).eulerAngles,
                    fov = 34f, ease = SeriesEase.InOutCubic, drift = .03f },
                new CameraShot { name = "Card drift to the cloth", start = 10.9f, end = 15f, fromPosition = camMid, toPosition = camEnd,
                    fromEuler = Quaternion.LookRotation(aimMid - camMid).eulerAngles, toEuler = Quaternion.LookRotation(aimEnd - camEnd).eulerAngles,
                    fov = 34f, ease = SeriesEase.Smooth, drift = .03f },
            };
            seq.shake = new[] { F(0, 0), F(1.58f, 0, SeriesEase.Hold), F(1.62f, 1.1f, SeriesEase.OutExpo), F(2.1f, 0), F(5.45f, 0), F(5.55f, .45f, SeriesEase.OutExpo), F(6.1f, 0) };

            // 3D title placed in front of the banyan where the camera looks at 7 s.
            float u = SeriesMath.Ease(SeriesEase.InOutCubic, (7.5f - 4.2f) / (10.9f - 4.2f));
            Vector3 camAt7 = Vector3.Lerp(camStart, camMid, u);
            Vector3 fwd7 = (Vector3.Lerp(aimStart, aimMid, u) - camAt7).normalized;
            Vector3 titlePos = camAt7 + fwd7 * 4.5f + Vector3.up * .12f;
            var titleRig = new GameObject("Title rig").transform;
            titleRig.SetParent(stageB, false);
            titleRig.SetPositionAndRotation(titlePos, Quaternion.LookRotation(Vector3.ProjectOnPlane(camAt7 - titlePos, Vector3.up)));
            GameObject titles = Instantiate($"{Root}/Intro/Models/Series_Title3D.fbx", titleRig);
            titles.transform.localPosition = Vector3.zero;
            titles.transform.localRotation = Quaternion.identity;
            Transform main = titles.GetComponentsInChildren<Transform>().First(t => t.name == "Title_VikramBetal");
            Transform sub = titles.GetComponentsInChildren<Transform>().First(t => t.name == "Title_TarkPachisi");
            Material titleStone = Triplanar("Title_ForgedStone", "sandstone_cracks", new Color(.92f, .86f, .78f), .5f, 1.1f, 0, .15f, 1.5f, new Color(1f, .35f, .06f));
            Material titleRed = Lit("Title_SubtitleRed", new Color(.78f, .05f, .04f), .6f, 0, new Color(1f, .06f, .04f));
            main.GetComponent<Renderer>().sharedMaterial = titleStone;
            sub.GetComponent<Renderer>().sharedMaterial = titleRed;
            float mainScale = .55f, subScale = .26f;
            main.localScale *= mainScale;
            sub.localScale *= subScale;
            sub.localPosition += new Vector3(0, -.42f, .05f);
            Vector3 Z2 = Vector3.zero;
            Track("Title rise", main, Rel(0, main, Vector3.down * .9f, Z2, .001f), Rel(5.0f, main, Vector3.down * .9f, Z2, .001f, SeriesEase.Hold),
                Rel(5.55f, main, Z2, Z2, 1f, SeriesEase.OutExpo), Rel(10.0f, main, Vector3.up * .06f, Z2, 1f, SeriesEase.Linear),
                Rel(10.9f, main, Vector3.up * 2.6f, Z2, 1f, SeriesEase.InCubic));
            Track("Subtitle pop", sub, Rel(0, sub, Z2, Z2, .001f), Rel(6.25f, sub, Z2, Z2, .001f, SeriesEase.Hold), Rel(6.75f, sub, Z2, Z2, 1f, SeriesEase.OutBack),
                Rel(10.05f, sub, Z2, Z2, 1f), Rel(10.95f, sub, Vector3.up * 2.6f, Z2, 1f, SeriesEase.InCubic));
            floats.Add(new FloatTrack { name = "Title heat", kind = FloatTarget.MaterialColorScale, property = "_EmissionColor", baseColor = new Color(1f, .35f, .06f),
                renderers = new[] { main.GetComponent<Renderer>() }, keys = new[] { F(0, 0), F(5.2f, 0), F(5.5f, 4f, SeriesEase.OutExpo), F(6.4f, 1.1f), F(8.5f, .3f), F(10.1f, .25f), F(10.8f, 1.2f) } });
            floats.Add(new FloatTrack { name = "Subtitle glow", kind = FloatTarget.MaterialColorScale, property = "_EmissionColor", baseColor = new Color(.9f, .03f, .03f),
                renderers = new[] { sub.GetComponent<Renderer>() }, keys = new[] { F(0, 0), F(6.3f, 0), F(6.6f, 3.6f, SeriesEase.OutExpo), F(7.6f, 2.2f), F(10.2f, 2f), F(10.8f, 2.6f) } });
            Light titleLight = MakeLight("Title | warm front", stageB, LightType.Spot, new Color(1f, .78f, .55f), 0f, camAt7 + Vector3.up * 1.4f + Vector3.Cross(Vector3.up, fwd7) * 1.2f,
                Quaternion.LookRotation(titlePos - (camAt7 + Vector3.up * 1.4f + Vector3.Cross(Vector3.up, fwd7) * 1.2f)), 12f, 32f, LightShadows.None);
            floats.Add(new FloatTrack { name = "Title light", kind = FloatTarget.LightIntensity, light = titleLight, keys = new[] { F(0, 0), F(5.3f, 0), F(5.8f, 9f), F(10f, 8.5f), F(10.8f, 0) } });
            ParticleSystem titleSparks = Particles("Sparks (title)", titleRig, titlePos + Vector3.down * .2f, ember, 41, new Vector3(1.4f, 0, 0),
                new Color(1f, .55f, .18f), new Color(1f, .25f, .06f), 0, new Vector2(.8f, 2f), new Vector2(1.2f, 3.6f), new Vector2(.012f, .035f), .25f, .5f, 160, true, .4f, Vector3.up, 60f);
            ParticleSystem liftSparks = Particles("Embers (title lift)", titleRig, titlePos, ember, 43, new Vector3(1.6f, 0, 0),
                new Color(1f, .5f, .15f), new Color(1f, .2f, .05f), 0, new Vector2(1f, 2.2f), new Vector2(.4f, 1.6f), new Vector2(.015f, .045f), -.15f, .8f, 220, false, .2f, Vector3.up, 80f);
            particles.Add(new ParticleCue { name = "Title sparks", system = titleSparks, start = 5.48f, end = 15f });
            particles.Add(new ParticleCue { name = "Title lift embers", system = liftSparks, start = 10.15f, end = 15f });
            floats.Add(new FloatTrack { name = "Depth of field (smashan)", kind = FloatTarget.VolumeWeight, volume = dof, keys = new[] { F(0, 0), F(4.2f, 0, SeriesEase.Hold), F(4.4f, 1f), F(10.4f, 1f), F(11.2f, 0f) } });
            floats.Add(new FloatTrack { name = "Focus", kind = FloatTarget.DepthOfFieldFocus, volume = dof, keys = new[] { F(4.2f, 7.5f), F(5.3f, 6f), F(5.9f, 4.4f), F(10.3f, 3.9f) } });

            // ================= STAGE C: episode card (11 – 15 s) and the stage switches
            Transform overlay = cam.transform;
            Texture2D white = SolidTexture("White", Color.white);
            Renderer dim = ScreenQuad(cam, "Overlay | card dim", TextMaterial("Overlay_CardDim", white, Color.black, Color.black, 0, 0, 3005), OverlayDistance + .4f);
            floats.Add(new FloatTrack { name = "Card dim", kind = FloatTarget.MaterialFloat, renderers = new[] { dim }, property = "_Fade", keys = new[] { F(0, 0), F(10.6f, 0), F(11.4f, .62f), F(15f, .62f) } });
            floats.Add(new FloatTrack { name = "Card dim on", kind = FloatTarget.MaterialFloat, renderers = new[] { dim }, property = "_Reveal", keys = new[] { F(0, 1), F(15, 1) } });
            Renderer presents = Overlay(cam, overlay, text, "Intro_Presents", 46f, new Vector2(0, -392), Paper, Ember, 1, "Intro");
            Renderer wordmark = Overlay(cam, overlay, text, "Brand_Wordmark", 84f, new Vector2(0, -305), Red * 1.4f, Ember, 2, "Intro", .8f);
            floats.Add(Reveal("Wordmark", wordmark, 2.45f, .5f, 3.55f, .4f));
            floats.Add(Reveal("Presents", presents, 2.75f, .55f, 3.6f, .4f));
            Renderer number = Overlay(cam, overlay, text, "Card_ChapterNumber", 52f, new Vector2(0, 150), Gold, Ember, 3, ep);
            Renderer title = Overlay(cam, overlay, text, "Card_ChapterTitle", 118f, new Vector2(0, 20), Paper, Ember, 4, ep);
            Renderer titleEn = Overlay(cam, overlay, text, "Card_ChapterTitleEn", 28f, new Vector2(0, -112), new Color(.72f, .7f, .68f), Ember, 5, ep, .9f);
            floats.Add(Reveal("Chapter number", number, 11.15f, .55f, 13.95f, .55f));
            floats.Add(Reveal("Chapter title", title, 11.45f, .8f, 14.0f, .6f));
            floats.Add(Reveal("Chapter title (English)", titleEn, 12.0f, .6f, 14.05f, .5f));
            Renderer fade = ScreenQuad(cam, "Overlay | fade", TextMaterial("Overlay_Fade", white, Color.black, Color.black, 0, 0, 4000), .3f);
            floats.Add(new FloatTrack { name = "Fade on", kind = FloatTarget.MaterialFloat, renderers = new[] { fade }, property = "_Reveal", keys = new[] { F(0, 1), F(15, 1) } });
            floats.Add(new FloatTrack { name = "Fade", kind = FloatTarget.MaterialFloat, renderers = new[] { fade }, property = "_Fade",
                keys = new[] { F(0, 1), F(.35f, 0), F(3.85f, 0), F(4.2f, 1, SeriesEase.InCubic), F(4.5f, 0, SeriesEase.OutCubic), F(14.25f, 0), F(15f, 1) } });
            floats.Add(new FloatTrack { name = "Stage A on", kind = FloatTarget.ActiveAboveHalf, gameObject = stageA.gameObject, keys = new[] { F(0, 1), F(4.2f, 0, SeriesEase.Hold) } });
            floats.Add(new FloatTrack { name = "Stage B on", kind = FloatTarget.ActiveAboveHalf, gameObject = stageB.gameObject, keys = new[] { F(0, 0), F(4.2f, 1, SeriesEase.Hold) } });

            AttachAudio(root, seq, $"{Root}/Episodes/{ep}/Audio/{ep}_Intro_Mix.wav");
            seq.transforms = transforms.ToArray();
            seq.floats = floats.ToArray();
            seq.particles = particles.ToArray();
            seq.flickers = flickers.ToArray();
            DynamicGI.UpdateEnvironment();
            SaveScene(scene, IntroScene(ep));
        }

        // ================================================================== CREDITS

        private static void BuildCredits(string ep)
        {
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var text = new TextLibrary($"{Root}/Text", $"{Root}/Episodes/{ep}/Text");
            var layout = JsonUtility.FromJson<CardsLayout>(File.ReadAllText($"{Root}/Episodes/{ep}/SeriesCards.json"));
            var root = new GameObject($"Series Credits ({ep})");
            var seq = root.AddComponent<SeriesSequence>();
            seq.duration = 32f;
            seq.fps = 24;
            Camera cam = ShotCamera(root.transform, 30f, skybox: false);
            seq.shotCamera = cam;
            var floats = new List<FloatTrack>();
            var transforms = new List<TransformTrack>();
            var particles = new List<ParticleCue>();
            var flickers = new List<FlickerLight>();

            RenderSettings.skybox = null;
            RenderSettings.ambientMode = AmbientMode.Trilight;
            RenderSettings.ambientSkyColor = new Color(.03f, .025f, .025f);
            RenderSettings.ambientEquatorColor = new Color(.02f, .016f, .014f);
            RenderSettings.ambientGroundColor = new Color(.008f, .006f, .005f);
            RenderSettings.fog = true;
            RenderSettings.fogMode = FogMode.ExponentialSquared;
            RenderSettings.fogColor = new Color(.012f, .01f, .01f);
            RenderSettings.fogDensity = .12f;
            VolumeProfile look = Profile($"{Root}/Settings/Credits_Look.asset", p => FilmLook(p, .2f, 18f, -4f,
                new Color(.35f, .3f, .3f), new Color(.95f, .62f, .35f), 1.0f, .45f, .3f, 8f));
            MakeVolume("Look", root.transform, look, 0f);

            // Table, wall, book stack and lantern (built in Blender, see build_series_assets.py --part props).
            var set = new GameObject("Credits | lantern and books").transform;
            set.SetParent(root.transform, false);
            Material planks = Triplanar("Credits_Table", "wood_table_worn", new Color(.5f, .42f, .36f), .9f, .9f, 0, .2f);
            Material wall = Triplanar("Credits_Wall", "plastered_stone_wall", new Color(.32f, .28f, .26f), 2.4f, .7f, 0, .35f, 1f, null, .4f);
            var table = GameObject.CreatePrimitive(PrimitiveType.Cube);
            Object.DestroyImmediate(table.GetComponent<Collider>());
            table.name = "Table";
            table.transform.SetParent(set, false);
            table.transform.SetPositionAndRotation(new Vector3(0, -.04f, -.3f), Quaternion.identity);
            table.transform.localScale = new Vector3(4f, .08f, 2.4f);
            table.GetComponent<Renderer>().sharedMaterial = planks;
            var back = GameObject.CreatePrimitive(PrimitiveType.Quad);
            Object.DestroyImmediate(back.GetComponent<Collider>());
            back.name = "Wall";
            back.transform.SetParent(set, false);
            back.transform.SetPositionAndRotation(new Vector3(0, 1.2f, -1.6f), Quaternion.Euler(0, 180, 0));
            back.transform.localScale = new Vector3(9f, 5f, 1f);
            back.GetComponent<Renderer>().sharedMaterial = wall;

            GameObject props = Instantiate($"{Root}/Credits/Models/Credits_BooksLantern.fbx", set);
            props.name = "Books and lantern";
            Material pages = Triplanar("Credits_BookPages", "white_rough_plaster", new Color(.75f, .66f, .5f), .08f, .3f, 0, .1f, .5f);
            Material iron = Triplanar("Credits_LanternIron", "rusty_metal_02", new Color(.45f, .4f, .36f), .18f, 1f, .9f, .2f);
            Material glass = Glass("Credits_LanternGlass", new Color(.85f, .78f, .62f, .16f));
            Material flame = Unlit("Credits_Flame", new Color(6f, 2.4f, .6f));
            var leathers = new Dictionary<string, Color> { ["oxblood"] = new(.34f, .06f, .05f), ["umber"] = new(.3f, .17f, .09f), ["indigo"] = new(.08f, .09f, .17f), ["black"] = new(.07f, .06f, .055f) };
            Remap(props, n =>
            {
                foreach (var kv in leathers)
                    if (n.Contains(kv.Key)) return Triplanar($"Credits_Book_{kv.Key}", "brown_leather", kv.Value * 2.2f, .22f, .9f, 0, .12f);
                return n.Contains("pages") ? pages : n.Contains("glass") ? glass : n.Contains("flame") ? flame : n.Contains("iron") ? iron : null;
            });
            foreach (Renderer r in props.GetComponentsInChildren<Renderer>().Where(r => r.name.Contains("Flame") || r.name.Contains("Glass")))
                r.shadowCastingMode = ShadowCastingMode.Off;
            foreach (Renderer r in props.GetComponentsInChildren<Renderer>().Where(r => r.name.Contains("Flame")))
                r.enabled = false;

            var meta = JsonUtility.FromJson<PropsMeta>(File.ReadAllText($"{Root}/Credits/Models/Credits_BooksLantern.json"));
            static Vector3 B(float[] b) => new(-b[0], b[2], -b[1]);
            static Vector3 V(float[] b) => new(b[0], b[1], b[2]);
            foreach (BookMeta book in meta.books)
            {
                if (!text.Has("Spine_" + book.title.Substring(0, 1) + book.title.Substring(1).ToLowerInvariant())) continue;
                var (tex, size) = text.Get("Spine_" + book.title.Substring(0, 1) + book.title.Substring(1).ToLowerInvariant());
                float yaw = book.yaw_deg * Mathf.Deg2Rad;
                Vector3 nb = new(Mathf.Sin(yaw), -Mathf.Cos(yaw), 0);
                Vector3 spineB = V(book.center) + nb * (book.size[1] * .5f + .0025f);
                Vector3 spine = B(new[] { spineB.x, spineB.y, spineB.z });
                Vector3 normal = B(new[] { nb.x, nb.y, nb.z });
                float h = book.size[2] * .52f;
                float w = h * tex.width / tex.height;
                if (w > book.size[0] * .78f) { w = book.size[0] * .78f; h = w * tex.height / tex.width; }
                Material spineMat = TextMaterial("Credits_Spine_" + book.title, tex, Gold * .55f, Gold, 0, 0, 3000);
                spineMat.SetFloat("_ZTest", (float)CompareFunction.LessEqual);
                Renderer label = Card("Spine | " + book.title, set, spineMat, spine, Quaternion.LookRotation(-normal, Vector3.up), new Vector2(w, h));
                floats.Add(new FloatTrack { name = "Spine " + book.title, kind = FloatTarget.MaterialFloat, renderers = new[] { label }, property = "_Reveal", keys = new[] { F(0, 1), F(32, 1) } });
            }

            Vector3 flamePos = B(meta.lantern_base) + Vector3.up * meta.flame_height;
            Light lantern = MakeLight("Lantern | flame", set, LightType.Point, new Color(1f, .6f, .28f), 2.4f, flamePos, Quaternion.identity, 4.5f);
            Renderer lanternGlow = Card("Glow | lantern", set, Glow("Glow_Lantern", new Color(1f, .52f, .2f), 2.8f, .25f, .02f, .1f, 4), flamePos, Quaternion.Euler(0, 180, 0), new Vector2(1.1f, 1.1f));
            var flameMat = Glow("Glow_LanternFlame", new Color(1f, .5f, .12f) * 2.5f, 1.4f, .2f, .22f, 0, 12);
            flameMat.SetColor("_CoreColor", new Color(5f, 3.6f, 1.6f));
            flameMat.SetFloat("_CoreSoftness", .12f);
            Renderer flameCard = Card("Flame | lantern", set, flameMat, flamePos + Vector3.up * .012f, Quaternion.Euler(0, 180, 0), new Vector2(.045f, .085f));
            flickers.Add(new FlickerLight { light = lantern, baseIntensity = 2.4f, amount = .22f, speed = 6.5f, seed = 8, glows = new[] { lanternGlow, flameCard } });
            MakeLight("Rim | cool back", set, LightType.Directional, new Color(.5f, .6f, .9f), .18f, Vector3.zero, Quaternion.Euler(28f, 160f, 0), 0, 0, LightShadows.None);
            Renderer wallGlow = Card("Glow | wall wash", set, Glow("Glow_WallWash", new Color(.42f, .15f, .06f), 1.6f, .1f, 0, 0, 6), new Vector3(.2f, .9f, -1.55f), Quaternion.Euler(0, 180, 0), new Vector2(4.5f, 3.4f));
            flickers.Add(new FlickerLight { light = null, baseIntensity = 1, amount = .12f, speed = 6.5f, seed = 8, glows = new[] { wallGlow } });
            ParticleSystem motes = Particles("Dust motes", set, flamePos + new Vector3(0, .1f, .2f), Particle("FX_Dust_Warm", 1.6f, .8f), 51, new Vector3(1.6f, 1f, 1.2f),
                new Color(1f, .75f, .45f, .5f), new Color(1f, .85f, .6f, .3f), 22f, new Vector2(6f, 9f), new Vector2(.01f, .05f), new Vector2(.004f, .01f), 0f, .12f);
            particles.Add(new ParticleCue { name = "Dust motes", system = motes, start = -9f, end = 33f });
            for (int i = 0; i < 2; i++)
                Card($"Smoke | lantern {i + 1}", set, Fog($"Fog_LanternSmoke_{i}", new Color(.3f, .22f, .16f), .32f, new Vector2(1.2f, 2.4f), new Vector2(.004f, -.05f), 90 + i, .4f, 1.6f),
                    flamePos + new Vector3(.05f * i, .6f + .25f * i, -.1f), Quaternion.Euler(0, 180, 0), new Vector2(.8f, 1.4f));

            // Camera: lantern and books on the left third, credits in the right column.
            Vector3 aim = new(-.42f, .3f, 0f);
            seq.shots = new[]
            {
                new CameraShot { name = "Lantern dolly", start = 0f, end = 32f, fromPosition = new Vector3(-.25f, .55f, 1.7f), toPosition = new Vector3(-.38f, .5f, 1.42f),
                    fromEuler = Quaternion.LookRotation(aim - new Vector3(-.25f, .55f, 1.7f)).eulerAngles, toEuler = Quaternion.LookRotation(aim + new Vector3(-.04f, 0, 0) - new Vector3(-.38f, .5f, 1.42f)).eulerAngles,
                    fov = 30f, ease = SeriesEase.Smooth, drift = .004f },
            };

            Transform overlay = cam.transform;
            float columnX = 470f;
            Texture2D white = SolidTexture("White", Color.white);
            Color grey = new(.62f, .6f, .58f);

            // End card and next-chapter tease.
            Renderer end = Overlay(cam, overlay, text, "End_Title", 92f, new Vector2(columnX, 120), Paper, Ember, 1, ep);
            Renderer nextLabel = Overlay(cam, overlay, text, "End_NextLabel", 36f, new Vector2(columnX, -40), Gold, Ember, 2, ep, .9f);
            Renderer nextTitle = Overlay(cam, overlay, text, "End_NextTitle", 64f, new Vector2(columnX, -130), Paper, Ember, 3, ep);
            floats.Add(Reveal("End title", end, .8f, .8f, 5.9f, .6f));
            floats.Add(Reveal("Next label", nextLabel, 2.2f, .5f, 5.95f, .5f));
            floats.Add(Reveal("Next title", nextTitle, 2.6f, .8f, 6.0f, .6f));

            // Credit roll.
            var roll = new GameObject("Credit roll").transform;
            roll.SetParent(overlay, false);
            float px = PixelToWorld(cam);
            float y = 0f;
            var rollItems = new List<Renderer>();
            foreach (RollItem item in layout.roll)
            {
                if (item.kind == "gap") { y -= 56f; continue; }
                (float font, Color color, float pad) = item.kind switch
                {
                    "roleHi" => (40f, Gold, 6f),
                    "roleEn" => (22f, grey, 12f),
                    _ => (46f, Paper, 6f),
                };
                float h = OverlayHeightPx(text, item.id, font, 820f);
                y -= h * .5f;
                Renderer r = Overlay(cam, roll, text, item.id, font, new Vector2(columnX, y), color, Ember, rollItems.Count, "Credits", .5f, 3010, 820f);
                r.transform.localPosition = new Vector3(columnX * px, y * px, 0);
                rollItems.Add(r);
                y -= h * .5f + pad;
            }
            float disclaimerH = OverlayHeightPx(text, "Credits_Disclaimer", 24f, 820f);
            y -= 40f + disclaimerH * .5f;
            Renderer disclaimer = Overlay(cam, roll, text, "Credits_Disclaimer", 24f, new Vector2(columnX, y), grey, Ember, 99, "Credits", .55f, 3010, 820f);
            rollItems.Add(disclaimer);
            float contentHeight = -y + disclaimerH;
            float rollStart = 6.9f, rollEnd = 23.4f;
            Vector3 startPos = new(0, -(ReferenceHeight * .5f + 30f) * px, OverlayDistance);
            Vector3 endPos = startPos + Vector3.up * (contentHeight + ReferenceHeight + 60f) * px;
            transforms.Add(new TransformTrack { name = "Roll", target = roll, keys = new[] {
                Key(0, startPos, Vector3.zero, 1f), Key(rollStart, startPos, Vector3.zero, 1f, SeriesEase.Hold), Key(rollEnd, endPos, Vector3.zero, 1f, SeriesEase.Linear) } });
            foreach (Renderer r in rollItems)
                floats.Add(new FloatTrack { name = "Roll item", kind = FloatTarget.MaterialFloat, renderers = new[] { r }, property = "_Reveal", keys = new[] { F(0, 1), F(32, 1) } });

            // Soft fades at the top and bottom of the credits column.
            Texture2D gradient = GradientTexture("VerticalFade");
            float colW = 900f * px, bandH = 260f * px;
            Renderer topFade = Card("Overlay | column top fade", overlay, TextMaterial("Credits_TopFade", gradient, new Color(.0f, .0f, .0f), Color.black, 0, 0, 3020),
                Vector3.zero, Quaternion.identity, new Vector2(colW, bandH));
            topFade.transform.localPosition = new Vector3(columnX * px, (ReferenceHeight * .5f - 130f) * px, OverlayDistance - .01f);
            topFade.transform.localRotation = Quaternion.Euler(0, 0, 180);
            Renderer bottomFade = Card("Overlay | column bottom fade", overlay, TextMaterial("Credits_BottomFade", gradient, Color.black, Color.black, 0, 0, 3020),
                Vector3.zero, Quaternion.identity, new Vector2(colW, bandH));
            bottomFade.transform.localPosition = new Vector3(columnX * px, (-ReferenceHeight * .5f + 130f) * px, OverlayDistance - .01f);
            foreach (Renderer r in new[] { topFade, bottomFade })
                floats.Add(new FloatTrack { name = "Column fade", kind = FloatTarget.MaterialFloat, renderers = new[] { r }, property = "_Reveal", keys = new[] { F(0, 1), F(32, 1) } });
            foreach (Renderer r in new[] { topFade, bottomFade })
                floats.Add(new FloatTrack { name = "Column fade amount", kind = FloatTarget.MaterialFloat, renderers = new[] { r }, property = "_Fade", keys = new[] { F(0, 0), F(6.5f, 0), F(7.2f, .92f), F(23.4f, .92f), F(24f, 0) } });

            // Brand card.
            Texture2D emblemFlat = AssetDatabase.LoadAssetAtPath<Texture2D>($"{Root}/Brand/Naastik_Emblem_Flat.png");
            float t0 = 23.9f;
            if (emblemFlat != null)
            {
                Material emblemMat = TextMaterial("Credits_Emblem", emblemFlat, Color.white, Ember, 7, .2f, 3010);
                emblemMat.SetFloat("_TextureColor", 1f);
                Renderer emblem = Card("Brand | emblem", overlay, emblemMat, Vector3.zero, Quaternion.identity, new Vector2(250f * px, 250f * px));
                emblem.transform.localPosition = new Vector3(columnX * px, 300f * px, OverlayDistance);
                floats.Add(Reveal("Brand emblem", emblem, t0, .9f, 31.2f, .6f));
            }
            var brandLines = new (string id, float font, float y, Color color)[]
            {
                ("Brand_Wordmark", 64f, 128f, Red * 1.4f), ("Brand_TaglineHi", 40f, 46f, Paper), ("Brand_Tagline", 28f, -4f, grey), ("Brand_Website", 36f, -70f, Red * 1.2f),
            };
            int s = 10;
            foreach (var line in brandLines)
            {
                Renderer r = Overlay(cam, overlay, text, line.id, line.font, new Vector2(columnX, line.y), line.color, Ember, s, "Credits", .6f);
                floats.Add(Reveal(line.id, r, t0 + .25f + (s - 10) * .22f, .7f, 31.2f, .6f));
                s++;
            }
            for (int i = 0; i < layout.socials.Length; i++)
            {
                int col = i % 2, row = i / 2;
                float sx = columnX - 190f + col * 380f, sy = -140f - row * 40f;
                Renderer label = Overlay(cam, overlay, text, layout.socials[i].label, 22f, new Vector2(sx - 70f, sy), Gold, Ember, 20 + i, "Credits", .6f);
                Renderer handle = Overlay(cam, overlay, text, layout.socials[i].handle, 22f, new Vector2(sx + 60f, sy), Paper, Ember, 40 + i, "Credits", .6f);
                SetLeftAligned(label, sx - 165f, px);
                SetLeftAligned(handle, sx - 15f, px);
                floats.Add(Reveal("Social label", label, t0 + 1.2f + i * .08f, .5f, 31.2f, .6f));
                floats.Add(Reveal("Social handle", handle, t0 + 1.25f + i * .08f, .5f, 31.2f, .6f));
            }
            Renderer email = Overlay(cam, overlay, text, "Brand_Email", 24f, new Vector2(columnX, -140f - ((layout.socials.Length + 1) / 2) * 40f - 14f), grey, Ember, 60, "Credits", .6f);
            floats.Add(Reveal("Email", email, t0 + 2.1f, .6f, 31.2f, .6f));

            Renderer fade = ScreenQuad(cam, "Overlay | fade", TextMaterial("Credits_Fade", white, Color.black, Color.black, 0, 0, 4000), .3f);
            floats.Add(new FloatTrack { name = "Fade on", kind = FloatTarget.MaterialFloat, renderers = new[] { fade }, property = "_Reveal", keys = new[] { F(0, 1), F(32, 1) } });
            floats.Add(new FloatTrack { name = "Fade", kind = FloatTarget.MaterialFloat, renderers = new[] { fade }, property = "_Fade", keys = new[] { F(0, 1), F(1.2f, 0), F(31.2f, 0), F(32f, 1) } });

            AttachAudio(root, seq, $"{Root}/Episodes/{ep}/Audio/{ep}_Credits_Mix.wav");
            seq.transforms = transforms.ToArray();
            seq.floats = floats.ToArray();
            seq.particles = particles.ToArray();
            seq.flickers = flickers.ToArray();
            DynamicGI.UpdateEnvironment();
            SaveScene(scene, CreditsScene(ep));
        }

        private static void SetLeftAligned(Renderer r, float leftPx, float px)
        {
            Vector3 p = r.transform.localPosition;
            p.x = leftPx * px + r.transform.localScale.x * .5f;
            r.transform.localPosition = p;
        }

        private static void AttachAudio(GameObject root, SeriesSequence seq, string path)
        {
            var clip = AssetDatabase.LoadAssetAtPath<AudioClip>(path);
            var source = root.AddComponent<AudioSource>();
            source.playOnAwake = false;
            source.spatialBlend = 0f;
            source.clip = clip;
            seq.soundtrack = source;
        }

        private static void SaveScene(UnityEngine.SceneManagement.Scene scene, string path)
        {
            ProjectSetup.EnsureFolder(Path.GetDirectoryName(path).Replace('\\', '/'));
            if (!EditorSceneManager.SaveScene(scene, path)) throw new InvalidOperationException($"Could not save {path}");
            Debug.Log($"VIKRAM SERIES SCENE {path}");
        }

        // ================================================================== RENDER

        public static void Render(string scenePath, string folder, int width, int height, int step)
        {
            EditorSceneManager.OpenScene(scenePath, OpenSceneMode.Single);
            var seq = Object.FindFirstObjectByType<SeriesSequence>();
            Camera cam = seq.shotCamera;
            Directory.CreateDirectory(folder);
            foreach (string old in Directory.GetFiles(folder, "frame_*.png")) File.Delete(old);
            var target = new RenderTexture(width, height, 24, RenderTextureFormat.ARGB32, RenderTextureReadWrite.sRGB) { antiAliasing = 1 };
            target.Create();
            var image = new Texture2D(width, height, TextureFormat.RGB24, false, false);
            cam.targetTexture = target;
            var started = DateTime.Now;
            int frames = seq.FrameCount;
            for (int f = 0; f < frames; f += step)
            {
                seq.EvaluateFrame(f);
                var request = new RenderPipeline.StandardRequest { destination = target };
                if (RenderPipeline.SupportsRenderRequest(cam, request)) RenderPipeline.SubmitRenderRequest(cam, request);
                else cam.Render();
                RenderTexture prior = RenderTexture.active;
                RenderTexture.active = target;
                image.ReadPixels(new Rect(0, 0, width, height), 0, 0, false);
                image.Apply(false);
                RenderTexture.active = prior;
                File.WriteAllBytes(Path.Combine(folder, $"frame_{f:00000}.png"), image.EncodeToPNG());
                if (f % 48 == 0) Debug.Log($"VIKRAM SERIES RENDER {Path.GetFileName(folder)} frame {f}/{frames} ({(DateTime.Now - started).TotalSeconds:F0}s)");
            }
            cam.targetTexture = null;
            target.Release();
            Debug.Log($"VIKRAM SERIES RENDERED {folder}: {Mathf.CeilToInt(frames / (float)step)} frames at {width}x{height} in {(DateTime.Now - started).TotalSeconds:F0}s");
        }

        // ================================================================== data

        [Serializable] private class CardsLayout { public string episode; public RollItem[] roll; public SocialItem[] socials; }
        [Serializable] private class RollItem { public string kind; public string id; }
        [Serializable] private class SocialItem { public string label; public string handle; }
        [Serializable] private class PropsMeta { public BookMeta[] books; public float[] lantern_base; public float flame_height; }
        [Serializable] private class BookMeta { public string @object; public string title; public float[] center; public float yaw_deg; public float[] size; }
    }
}
