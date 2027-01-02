# UI and game-mechanic strings

[繁體中文](UI_STRINGS.md)

This document covers how to translate short strings that have no context: UI buttons, options, status labels, character-creation appearance names, colours, key names and similar. It complements the [naming principles](NAMING_GUIDE.en.md): the naming principles decide what a name means; this document decides where a string appears. As in the naming principles, everything here is a default, and context can justify an exception.

---

## Introduction: why short strings go wrong most often

- **You can't see the screen.** A language file only has uids and text, sorted by uid rather than by use. Whoever translates (a person or an AI) sees an isolated English word.
- **One English string, several places.** The same English string can be an item name, a UI verb and a hairstyle name at once. When the tool merges identical English into one translation unit, those uses share one translation.
- **The literal meaning is often not the real one.** The game gives appearance options evocative names; translated literally, they no longer read as what they are, or they end up with the wrong meaning.

So the first step for any short string is always: **find out where it appears.**

---

## 1. Find out where the string appears

- The game's data files record what each string is for (for example, the character-creation appearance files mark each name as a hairstyle, horns or a tattoo). BG3Loc reads this data from your own game installation and tags translation units with a category (see the [AI workflow](ai-workflow.md)).
- When a unit has a category tag, follow the matching section below.
- With no tag and no obvious use, look at neighbouring strings, other strings in the same batch, or check in game. If still unsure, prefer the most neutral rendering over an obscure sense.
- When one translation unit mixes different uses, split it with per-UID overrides (the `uid` field of `ai revise`) instead of changing the whole entry for a few exceptions.

---

## 2. Character-creation appearance options

### Names should show what kind of option they are

- Hairstyles, beards, horns, dragonborn crests, tattoos, piercings and so on should read as that kind of option at a glance.
- When the English name is an evocative image, the default is to keep the image and add a category word (in Chinese, e.g. 捲 "curls", 頭 "head/cut", 馬尾 "ponytail"). Common category words:
  - Hairstyles: 頭, 髮, 捲, 辮, 髻, 馬尾
  - Beards: 鬍, 鬚, 絡腮鬍, 八字鬍
  - Horns and crests: 角, 冠
  - Tattoos: 紋
- Read the literal meaning from the look itself. For example, in a hairstyle "cap" means a cap-shaped outline, not a captain; "pixie" is a short haircut; "gorgon" evokes snake-like hair, not the monster.
- Names after characters (so-and-so's hair, so-and-so's head) use one format within each category.
- Names that already read as their category (e.g. already containing 髻 "bun" or 辮 "braid") need no change.

### Colours

- The default form is "X色 N" ("X colour N"). Every number in one series uses the same form; don't mix short and long forms.
- Colours with a race or theme (elf, demon, flame and so on) keep one format per series. Seasonal colours are spring, summer, autumn and winter colours; don't confuse "spring" with a water spring.
- When a colour name is also a personal name (e.g. Violet), translate it as the colour.

### Left, right and numbering

- Use Chinese 左／右 for left and right rather than keeping L/R.
- Set and style numbers use one format; keep variant letters A/B/C as they are.
- Duplicate entries that differ only by extra spaces or tiny numbering differences follow the main entry.

---

## 3. One English word, different UI places

The most common UI mistake is reading a verb as a noun, or a function as an item. Typical cases:

- **Key names**: in key bindings, Escape, Period, Comma and Quote are key names, not "escape" or "full stop" as words.
- **Action verbs**: a mouse-wheel "scroll" is scrolling, not a scroll item; "play" on the main menu means start the game, not play media; "in"/"out" in a selection list depends on whether something is added or removed.
- **Stats and settings**: a word that is an ability in the rules can be plain strength, size or intensity in photo mode or display settings.
- **Items and actions**: "drink" can be a beverage or the verb; "push" can be push or press.

How to tell: look at which menu it is in and which strings sit next to it; if there is a category tag, use it.

---

## 4. Item names: read the description and the book text first

Item names are often just two or three words and easy to mistranslate literally: "companion", for example, can mean a companion, but in a book title it means a handbook. An item name is not an isolated string; the game data ties it to other text:

- **Item description**: every item template has a name and a description, and both describe the same thing.
- **Book text**: readable items (books, letters, notes, notices) are also linked to a text, which often opens with a bold title that is usually the item name.
- **Items placed in levels**: when a template is placed somewhere, it can be given a different name or description; read those too.

How to work:

- Before translating an item name, read its description; for readable items, also read the start of the text. Translate the name according to the thing the description and text describe.
- When the title of a book text and the item name are the same name, the two translations should match.
- When one English name belongs to several items that are different things, split it with per-UID overrides.
- Base the meaning of a name on the game's own descriptions and texts.

---

## 5. Rules-related UI words

- Rarity, size, conditions, damage types and other rules terms follow the [D&D rules terms](DND_TERMS.en.md).
- When a word means one thing in the rules and another in everyday use (e.g. "medium" is a creature size in the rules but just "medium" in display settings), split it with per-UID overrides.
- Link text inside skill descriptions is a tag pointing to a spell, condition or rule; write it exactly like the name it points to.

---

## 6. Format and markup

- **Placeholders**: placeholders such as [1] and [2] are replaced by numbers or names; the sentence must still read well, and none may be lost or reordered by mistake.
- **Markup**: keep formatting tags (bold, italics, links) intact and covering the same text as in the English.
- **Numbers and units**: numbers follow the English; units (metres, kilograms) are written the same way throughout.
- **Length**: buttons, tabs and option names should be short; keep the core word and drop modifiers if needed.

---

## 7. For people translating on their own

If you plan to export text with BG3Loc and hand it to machine translation or an AI agent:

1. **Let the tool categorise first.** `bg3loc ai extract` reads the game data by default (`--research auto`), so appearance options get category tags and their own batches instead of being mixed in with ordinary item names. Don't use `--research off`.
2. **Translate by category.** Put one category in one batch, and give the matching section of this document to whoever (or whatever) translates it.
3. **Review by category.** List translations by category with `bg3loc ai appearance` and read each group once: do they read as that kind of option, and is each series formatted consistently?
4. **Check item names against their descriptions.** `bg3loc ai items` lists each item's name, description and book text; check that no name has the wrong meaning. Rows marked `titleMismatch` are ones where the title of the book text and the item name are translated differently.
5. **Split mixed units.** Units marked `mixed` in the list are also used elsewhere; use per-UID overrides.
6. **Check in game.** Character creation, key bindings and the main menu are the places most worth a look.
