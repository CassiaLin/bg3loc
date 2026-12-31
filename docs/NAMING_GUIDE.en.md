# Naming principles

[繁體中文](NAMING_GUIDE.md)

How this retranslation mod decides the Chinese names of people, places, organisations, gods, items and rules terms. This document states principles only; it has no term list, and the full glossary is not public.

The approach borrows from Tolkien's guide for translators of *The Lord of the Rings*: first work out who gave a name inside the story world, and in which language, then decide how to translate it.

---

## Foreword

English is not the language of Faerûn; it stands in for the Common tongue of the Sword Coast. English names read clearly to English readers because, inside the world, they are names people understand. For Chinese readers, Chinese takes over the role of Common, so those names should read just as clearly in Chinese.

But Faerûn has more than Common. Elves, drow, githyanki, devils and dwarves have their own languages, and their names are foreign syllables to the people of the Sword Coast. We do not look for meanings in those names, because the characters do not know them either.

So the first question for any name is: **who named it inside the world, and in which language?** The answer decides the method.

---

## 1. Sort names into language layers

| Layer | Role in the world | Method |
|---|---|---|
| Common names | Names the locals understand: taverns, streets, nicknames | Translate the meaning (section 2) |
| Foreign-language names | Elvish, drow, gith, infernal, dwarven and other names | Transliterate (section 3) |
| Personal and divine names | No recognisable meaning, or a meaning long forgotten in the world | Transliterate (section 3) |
| Mixed names | Part proper name, part Common | Half-translate (section 4) |
| Rules terms | Tabletop rules vocabulary | Tabletop D&D Chinese terms (section 8) |

When deciding:
- A real English word that means something in context is usually a Common name.
- Apostrophes, unfamiliar consonant clusters and visibly foreign word-building usually mark a foreign-language name.
- If unsure, check whether characters treat it as a meaningful word, e.g. explain it or play on its literal sense.
- "Sounds English" is not enough. Many names only borrow an English texture; treat those as proper names.
- Do not invent meanings or etymologies for foreign-language names. We do not add lore the setting does not give.

---

## 2. Common names: translate the meaning

- Render what the name means in the world, so Chinese readers understand it at once.
- Meaning-based is not word-for-word; adjust for terrain, function and tone as long as meaning and referent stay the same.
- Check what the name refers to first. The same English word may be a tavern, a gate or a painting.
- Nicknames and epithets are Common; translate them.
- Keep a good existing meaning-based rendering. We change names only for a reason, never just to be different.

---

## 3. Foreign-language and proper names: transliterate

Tolkien asked translators to keep non-Common names and only adapt their spelling to the target language. Chinese cannot keep Latin letters, so keeping a name means transliterating it, and the most reliable way to adapt it is to **use a form Taiwan readers have actually seen**. A "Taiwan-sounding" form assembled syllable by syllable is one readers have never seen, and it reads stiffly.

1. **If a form is already common in Taiwan, use it.** What counts is whether the whole rendering is common outside this game: Taiwan news, books, films, Traditional Chinese Wikipedia, the Taiwan D&D community. A syllable-derived form is fine if the result itself is common.
2. **Otherwise keep the existing rendering players know; do not re-transliterate.** Only normalise: Taiwan standard character forms, no apostrophes, and "．" between given name and surname.
3. **One name, one set of characters.** Full name, surname and short form use the same characters.
4. **Titles and ranks** follow their language; a readable meaning-based rendering players already know may be kept, marked in the glossary as an exception.

---

## 4. Half-translation

Transliterate the proper-name part and translate the Common part. The proper-name part must match how that name is rendered on its own.

---

## 5. Morpheme consistency

**The same word element gets the same rendering across the whole game.** This is the most important rule.

Readers recognise a family of names by shared characters: a god's name, followers and holy places; the shared ending of a group of place names; the shared word in a spell series. Every change of rendering breaks that link, so terms are reviewed by morpheme, not one entry at a time.

- Split an English word that has different senses, e.g. a word used as a rank, an ordeal and a physical object; a god's name and a spell of the same name are recorded separately.
- A personal name may depart from the morpheme rule for brevity, noted in the glossary as deliberate.

---

## 6. Find the real meaning first

- English words often have several senses, and authors often use a less common one. Confirm which before writing.
- How: see what the name refers to in the game; see how other lines, item descriptions and journal entries describe it.
- Watch for archaic, dialect and rare senses.

---

## 7. Register and things to avoid

- **Archaic for archaic**: Chinese has no cognates of old English words, so an old feel comes from register. Ancient places, divine titles and rites get more formal characters; taverns and shops get plain ones.
- **Avoid wrong associations**: no xianxia, wuxia or Taoist vocabulary, and no internet slang. They pull readers into another world.
- **No local substitution**: do not replace Faerûn's festivals, religions or institutions with Chinese cultural equivalents, e.g. a temple is not a Chinese miao and a priest is not a Taoist.
- **Taiwan usage**: Taiwan Traditional Chinese character forms and vocabulary.

---

## 8. Rules terms

- Use tabletop D&D Chinese terms. **Clarity beats flavour**: players learn the rules from these words.
- One rules concept has one rendering across the game, including spell text, tooltips and dialogue that mentions rules.
- When a rules term collides with a world noun of the same spelling, handle them separately.

---

## 9. Game constraints

- **UI length**: buttons, skill and status names must be short; keep the core word and drop modifiers if needed.
- **Placeholders**: the sentence must still read correctly with the name inserted.
- **Consistency across texts**: a name is written identically in dialogue, items, quests, letters and UI.
- **Same English, different referents**: handle individual strings separately (BG3Loc's `ai revise` supports per-UID overrides) instead of changing the whole entry for a few exceptions.

---

## 10. What we let go

- English puns, alliteration and wordplay: a bonus if they carry over, dropped if not, never at the cost of meaning or fluency. Chinese parallelism, rhyme or reduplication can give a similar effect, as a bonus only.
- Associations only English readers have: not kept.

---

## 11. Priority when rules conflict

1. Correct referent (the name matches the thing in the game)
2. Clear rules terms
3. Morpheme consistency
4. Transliteration: common Taiwan form, otherwise the rendering players know
5. Accurate meaning
6. Suitable register
7. Length and UI
8. Rhetorical effect (puns, rhythm)
