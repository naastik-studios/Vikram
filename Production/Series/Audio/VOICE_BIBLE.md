# Voice bible

Every character's voice is designed once, approved by ear and then locked for the whole series. This is [STORY_TO_VIDEO](../STORY_TO_VIDEO.md) stage 2.

| File | What it holds |
| --- | --- |
| [voice_design.json](voice_design.json) | The auditions: per character, the test lines (chosen to show range) and 2–4 candidates (a Parler voice and a description of the person), each read with 2 seeds |
| `VOICE_BIBLE.json` | The locked picks: voice, description, pronoun and seed. Written by `voice_design.py --pick` |
| `Renders/Voice_Design/<Character>/` | Ranked audition takes, for example `1_Betal_A-Bhanu_s4101_l1.wav` |
| `Renders/Voice_Design/index.txt` | Per character: rank, pitch, contour, CER, and what Whisper heard |

## Workflow

```powershell
$py = 'Renders/Tools/IndicParler/venv/Scripts/python.exe'
& $py -X utf8 Production/tools/voice_design.py                          # render and judge the auditions
& $py -X utf8 Production/tools/voice_design.py --pick Vikram=B:4101      # lock a pick by ear
& $py -X utf8 Production/tools/voice_design.py --lock-rest               # lock voices kept without audition
& $py -X utf8 Production/tools/voice_chapter.py --takes 1                # one take per line, with the bible
```

`voice_chapter.py` reads `VOICE_BIBLE.json` before anything else. A locked character uses the bible's voice and description in every chapter, and take 1 of every line uses the locked seed. A character with no voice stops the run with a message.

## A new character in a later chapter

1. Add the character to `voice_design.json`. Give it 1–2 test lines that show its range and 2–4 candidates. Use a different voice, or a clearly different description, from the characters already locked.
2. Run `voice_design.py --characters <Name>`, listen, and lock the pick with `--pick`.

## Notes

- **Available Parler voices.**
  - Hindi: Rohit and Aman (male), Divya and Rani (female).
  - Borrowed from other languages and clear in Hindi: Bhanu (Chhattisgarhi), Aryan (Sanskrit), Nikhil and Varun (Marathi).
  - Being tried for Chapter 1: Arjun, Yash, Prakash, Harish, Suresh, Chetan and Kiran.
  - Dropped: Sanjay and Karan, which stopped partway through lines.
- **Descriptions.** Avoid words that made voices gravelly or breathy (rough, raspy, hoarse and similar). The tools strip them anyway.
- **Chapter 1 (भूत की बही) characters:** Vikram, Betal, Narrator, Ojha (who also voices the ghost), Clerk, Halwai, Chela, Gopal and Guard.
