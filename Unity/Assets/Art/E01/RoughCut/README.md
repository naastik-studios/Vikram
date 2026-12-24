# Chapter 1 rough cut: sets, cast and props in Unity

Everything the rough cut (`Production/E01/RoughCut/E01_RoughCut.json`) names is here as a URP prefab, so a scene
builder can place it by name. `RoughCut_Manifest.json` is the index: rough-cut character id -> prefab, avatar, bone
map and height; set -> prefab, mark ids and camera ids; prop id -> prefab.

| Folder | Contents |
| --- | --- |
| `Sets/` | `SET_<Set>.fbx` (geometry) and `SET_<Set>.json` (marks, cameras, light rigs, material palette) from Blender |
| `Cast/<Id>/` | `<Id>.fbx` (rest-pose rig, skinned meshes, shape keys), `<Id>_Materials.json`, `<Id>_Avatar.asset`, `Materials/` |
| `Cast/Cast_Export.json` | Blender's export report: bones, humanoid bone map, height, shape keys, notes |
| `Props/<Id>/` | Horse, reed boat, documents (with their page textures) |
| `Prefabs/Sets`, `Prefabs/Cast`, `Prefabs/Props` | What a builder instantiates |
| `Materials/Sets/<Set>/` | URP materials of the sets |
| `Proofs/` | Proof scenes and their post-processing profiles |

## Commands

Run from the repository root. Blender path: see `AGENTS.md`. Unity: `D:\Unity\Hub\Editor\6000.3.25f1\Editor\Unity.exe`.

```powershell
# 1. Blender -> FBX + JSON (everything; about 5 minutes). Add `-- --sets Palace`, `-- --cast Halwai Nandu`, `-- --props` for parts.
& 'D:\Tools\Blender\blender-5.2.2-windows-x64\blender.exe' --background --factory-startup --python-exit-code 1 `
  --python Blender/tools/export_roughcut_unity.py > Renders/RoughCut/logs/export.log

# 2. Unity import (materials, humanoid avatars, prefabs, manifest) and proof stills. Uses the GPU, so take the lock.
python Production/tools/gpu_lock.py --owner unity -- 'D:\Unity\Hub\Editor\6000.3.25f1\Editor\Unity.exe' -batchmode -force-d3d11 `
  -projectPath (Resolve-Path Unity).Path -executeMethod Vikram.Editor.Series.RoughCutImport.ImportAndRenderProofs `
  -logFile Renders/RoughCut/logs/unity_import.log -quit
```

`Vikram.Editor.Series.RoughCutImport.ImportAll` imports without rendering; `Vikram.Editor.Series.RoughCutProofs.RenderAll`
renders the proofs into `Renders/RoughCut/proofs/` (one still per set camera listed in `RoughCutProofs.Proofs`, cast
line-ups front and side, the horse and a props sheet). Both are also under the **Vikram > Rough Cut** menu.

## Coordinates of marks and cameras

* Unity position = (Blender x, Blender z, Blender y), metres: +X east, +Y up, +Z north. This is a change of handedness,
  not a mirror (same as `export_e01_unity_sightlines.UNITY_BASIS`). The set prefab's geometry is calibrated into this
  frame with the `E01_Axis_*` empties, so the set root sits at the Blender origin with identity rotation.
* Rough-cut `offset` values are Blender axes: add `(dx, dz, dy)` in Unity.
* In `SET_<Set>.json`, every mark and camera has `position`, `forward` and `up` (Unity vectors) and the original
  `blender` position. Rotation = `Quaternion.LookRotation(forward, up)`. Cameras also give `rotation` (the same as a
  quaternion x, y, z, w), `verticalFov` (16:9, Blender sensor fit AUTO, 36 mm), `lensMm`, `near`, `far`.
* Mark positions are the floor or seat contact point from Blender (seat marks sit on the seat top, e.g. the Smashan
  chabutra at 0.45 m). Mark rotations are only the Blender empty's axes; use the rough cut's `face` targets.
* In the set prefab: `Marks/<id>` (rough-cut ids such as `reading`, `throne`, `chabutra`, `gopal_seat`, `seat_01`..`seat_14`,
  plus aliases `darbar` = `crowd`, `window` = the ghat window, Smashan `branch`), `Named marks/<Blender empty name>`,
  `Cameras/<id>` (Palace cameras by manifest key such as `chamber_wide`; other sets by their Blender name such as
  `CAM | Root seat`; each has a disabled `Camera` and `RoughCutCameraInfo`), `Lighting/<time>` (Blender lights for
  `morning`/`evening`, `night` or `day`). `RoughCutSet.Mark(id)`, `GetCamera(id)` and `ApplyTimeOfDay(label)` look them up.

## Characters

* Secondary cast prefabs: root `RoughCutActor` at the feet, facing +Z; child `<Id>_Model` has the `Animator` with a
  humanoid avatar built from the explicit bone map (`hips`, `spine`, `chest`, `neck`, `head`, `clavicle.*`,
  `upper_arm.*`, `forearm.*`, `hand.*`, `thigh.*`, `shin.*`, `foot.*`, `toes.*`, `eye.*`, fingers) after straightening
  the arms into a T-pose, as `BuildPerformanceFilm.SourceAvatar` does. Pose with
  `new HumanPoseHandler(actor.animator.avatar, actor.animator.transform)`; `RoughCutImport.Stand(ref pose)` is a
  ready standing pose.
* MPFB hero cast (Vikram, Betal, Gopal) stays at `Assets/Art/Characters/<Name>/<Name>.prefab`, Animator on the prefab
  root; wrap it in an empty before turning it towards a mark.
* Mausi uses the Crowd_Kit woman (`CrowdWoman`): Citizen_Witnesses has only two bodies (WitnessA, WitnessB).
  Sailors = SailorA, SailorB; Crowd = CrowdMan, CrowdWoman, CrowdElder, CrowdChild; Guard = court dress (`Guard`),
  duty dress `Guard_Duty`.
* Nandu's wrist rope (`Nandu_Jute *`) starts hidden (`RoughCutActor.hiddenAtStart`); show it for `hands_bound`.
* The horse is a static prop (`Prefabs/Props/Horse`), no rig.

## Known limits

* Blender materials are procedural. Each is reduced to its colour (the generator's viewport colour or the node
  average); set surfaces get the series triplanar shader with a PolyHaven texture tinted to that colour. Fabric
  smoothness is capped at 0.18. Painted cheek blush, anisotropic hair and similar effects are not carried over.
* The Halwai, neighbour, Nandu, daughter and crowd-child exports keep their strand grooms (0.5-1.2 M triangles,
  20-50 MB FBX each).
* Sitting, kneeling and carrying poses are left to the builder (muscle values); the proofs use a standing pose.
