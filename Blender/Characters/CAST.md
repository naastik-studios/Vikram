# Cast

Every human in the series, built with MPFB 2 (MakeHuman) by [cast_build.py](../tools/cast_build.py). [HUMAN_MODELS.md](../../Production/HUMAN_MODELS.md) explains the method and the commands.

**All 42 characters are finished (25 December 2026). Use them in every video:** take the prefab from the table below, and build a new person only when the story names someone who is not listed here.

Each character `<Name>` has the same files:

| File | Use |
| --- | --- |
| `Blender/Characters/<Name>_MPFB/<Name>_MPFB.blend` | Dressed character with rig, face units and Hindi visemes |
| `Blender/Characters/<Name>_MPFB/<Name>_MPFB_Body.blend` | Shaped body without the costume |
| `Unity/Assets/Art/Characters/<Name>/<Name>.prefab` | Prefab for Unity: humanoid avatar, 34 face units `FX_*`, 13 visemes `VIS_*` |
| `Blender/Previews/<Name>_MPFB_Review.png`, `_Details.png`, `_Unity.png` | Pictures from Blender and from Unity |

## Lead cast

| Name | Who | Height | Reference | Recipe |
| --- | --- | --- | --- | --- |
| [Vikram](../Previews/Vikram_MPFB_Review.png) | King Vikram | 1.84 m | [picture](Vikram/Vikram_Concept.png) | [cast_recipes.py](../tools/cast_recipes.py) |
| [Betal](../Previews/Betal_MPFB_Review.png) | Betal, the former royal clerk Shyam Munshi | 1.75 m | [picture](Betal_MPFB/Betal_Concept.jpg) | [cast_recipes_men.py](../tools/cast_recipes_men.py) |
| [Gopal](../Previews/Gopal_MPFB_Review.png) | Boatman | 1.78 m | [picture](Gopal_MPFB/Gopal_Concept.jpg) | [cast_recipes_men.py](../tools/cast_recipes_men.py) |
| [Daughter](../Previews/Daughter_MPFB_Review.png) | Chunni; also the stand-in for other girls | 1.38 m | [picture](Daughter_MPFB/Daughter_Concept.jpg) | [cast_recipes_women.py](../tools/cast_recipes_women.py) |
| [Halwai](../Previews/Halwai_MPFB_Review.png) | Sweet seller | 1.68 m | [picture](Halwai_MPFB/Halwai_Concept.jpg) | [cast_recipes_men.py](../tools/cast_recipes_men.py) |
| [Guard](../Previews/Guard_MPFB_Review.png) | Palace guard; also the duty guard | 1.80 m | [picture](Guard_MPFB/Guard_Concept.jpg) | [cast_recipes_men.py](../tools/cast_recipes_men.py) |
| [Clerk](../Previews/Clerk_MPFB_Review.png) | Court clerk (munshi) | 1.70 m | [picture](Clerk_MPFB/Clerk_Concept.jpg) | [cast_recipes_men.py](../tools/cast_recipes_men.py) |

## Recurring cast

| Name | Who | Height | Reference | Recipe |
| --- | --- | --- | --- | --- |
| [Bhairavnath](../Previews/Bhairavnath_MPFB_Review.png) | Bhairavnath, the ojha | 1.79 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Apprentice](../Previews/Apprentice_MPFB_Review.png) | The ojha's apprentice | 1.68 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Dharmpal](../Previews/Dharmpal_MPFB_Review.png) | Diwan Dharmpal | 1.75 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Motichand](../Previews/Motichand_MPFB_Review.png) | Seth Motichand | 1.69 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Badri](../Previews/Badri_MPFB_Review.png) | Contractor | 1.71 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Kotwal](../Previews/Kotwal_MPFB_Review.png) | Kotwal Bhimsen | 1.83 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Nandu](../Previews/Nandu_MPFB_Review.png) | Gatekeeper | 1.72 m | [picture](Nandu_MPFB/Nandu_Concept.jpg) | [cast_recipes_men.py](../tools/cast_recipes_men.py) |
| [Binda](../Previews/Binda_MPFB_Review.png) | Binda, an old woman of Pipalghat | 1.52 m | written description | [cast_recipes_women.py](../tools/cast_recipes_women.py) |
| [Rupa](../Previews/Rupa_MPFB_Review.png) | Boatwoman | 1.63 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Hira](../Previews/Hira_MPFB_Review.png) | Boy in his early teens | 1.52 m | written description | [cast_recipes_support.py](../tools/cast_recipes_support.py) |
| [Mausi](../Previews/Mausi_MPFB_Review.png) | The aunt | 1.56 m | [picture](Mausi_MPFB/Mausi_Concept.jpg) | [cast_recipes_women.py](../tools/cast_recipes_women.py) |
| [Neighbour](../Previews/Neighbour_MPFB_Review.png) | The neighbour | 1.58 m | [picture](Neighbour_MPFB/Neighbour_Concept.jpg) | [cast_recipes_women.py](../tools/cast_recipes_women.py) |
| [BellBoy](../Previews/BellBoy_MPFB_Review.png) | The temple bell boy | 1.34 m | [picture](BellBoy_MPFB/BellBoy_Concept.jpg) | [cast_recipes_women.py](../tools/cast_recipes_women.py) |
| [Grocer](../Previews/Grocer_MPFB_Review.png) | Grocer | 1.67 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |

## Crowd and witnesses

| Name | Who | Height | Reference | Recipe |
| --- | --- | --- | --- | --- |
| [CrowdMan](../Previews/CrowdMan_MPFB_Review.png) | Crowd body | 1.70 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |
| [CrowdWoman](../Previews/CrowdWoman_MPFB_Review.png) | Crowd body | 1.57 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |
| [CrowdElder](../Previews/CrowdElder_MPFB_Review.png) | Crowd body | 1.66 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |
| [CrowdChild](../Previews/CrowdChild_MPFB_Review.png) | Crowd body | 1.08 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |
| [SailorA](../Previews/SailorA_MPFB_Review.png) | Sailor who writes the list | 1.76 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |
| [SailorB](../Previews/SailorB_MPFB_Review.png) | Sailor who writes the list | 1.67 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |
| [WitnessA](../Previews/WitnessA_MPFB_Review.png) | Witness | 1.79 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |
| [WitnessB](../Previews/WitnessB_MPFB_Review.png) | Witness | 1.63 m | written description | [cast_recipes_crowd.py](../tools/cast_recipes_crowd.py) |

In the Chapter 1 shot list, `Ojha` is Bhairavnath and `Chela` is the Apprentice.

## Guests of later chapters

All follow the words of their chapters; none has a reference picture yet. Recipes: [cast_recipes_guests.py](../tools/cast_recipes_guests.py).

| Name | Who | Chapters | Height |
| --- | --- | --- | --- |
| [Lallan](../Previews/Lallan_MPFB_Review.png) | Lallan Munim, clerk with the ration contract | 3, 10, 24 | 1.66 m |
| [Ghasita](../Previews/Ghasita_MPFB_Review.png) | Ghasita, the rival sweet seller | 4 | 1.71 m |
| [Telia](../Previews/Telia_MPFB_Review.png) | Telia Baba | 9 | 1.73 m |
| [Rahmat](../Previews/Rahmat_MPFB_Review.png) | Ustad Rahmat, the bonesetter | 9, 11 | 1.78 m |
| [Potter](../Previews/Potter_MPFB_Review.png) | Old potter of Kumhartola | 12, 18 and others | 1.62 m |
| [Pothiram](../Previews/Pothiram_MPFB_Review.png) | Pothiram, the archivist; his short left leg is acted, not modelled | 14, 20, 21, 22, 24 | 1.64 m |
| [Somdatt](../Previews/Somdatt_MPFB_Review.png) | Somdatt, the royal astrologer | 15 | 1.68 m |
| [Champat](../Previews/Champat_MPFB_Review.png) | Champat, the dice man | 17 | 1.73 m |
| [Girdhari](../Previews/Girdhari_MPFB_Review.png) | Girdhari Munim | 18, 20, 21, 22, 24 | 1.74 m |
| [Kamla](../Previews/Kamla_MPFB_Review.png) | Kamla, Betal's sister | 18, 25 | 1.60 m |
| [Bhola](../Previews/Bhola_MPFB_Review.png) | Bhola, keeper of the cremation ground | 19 | 1.70 m |
| [Ganga](../Previews/Ganga_MPFB_Review.png) | Ganga, Dharmpal's old nurse | 20 | 1.47 m |
| [Ramu](../Previews/Ramu_MPFB_Review.png) | Ramu, the washerman | 2, 5, 8, 11, 15, 21, 22 | 1.68 m |
