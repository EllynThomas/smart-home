# Recipe Book — Design

Date: 2026-11-29 · Builds on: `2026-11-29-kitchen-assistant-design.md` (Stage 1, merged)

## Intent and the why

The owner wants recipe suggestions to start from their own proven recipes,
not just generic ones. The recipe book holds favourites and dishes they've
made. When they ask what they can make, the assistant first lists book
recipes they (nearly) have the ingredients for, then a few new ideas from
TheMealDB as it does today.

## Goals

- Save a TheMealDB result into the book with one plain command (`save 3`).
- Add the owner's own recipes by telling Claude ("add my lasagne to the
  recipe book" + pasted or described recipe); Claude structures it and saves
  it through a tool.
- `made 3` saves the recipe (if not already saved) and records the date it
  was last made.
- `recipes` (and Claude's recipe tool) lists book recipes first: those with
  nothing missing, then those missing 1 to 3 ingredients with the missing
  ones named; then TheMealDB ideas.
- A staples list (salt, oil, flour, ...) that is always assumed to be in the
  kitchen and never counts as missing. Viewable and editable.
- Browse the book, view a recipe in full, delete a recipe.
- Change a saved recipe by telling Claude what to change ("in my lasagne,
  use 3 garlic cloves and bake for 40 minutes", "rename recipe 2 to Sunday
  colcannon"). Claude reads the recipe, applies the change and saves it
  through a tool.

## Non-goals

- Ingredient costs, nutrition, scaling servings (the old Electron
  `recipebook` project had costs; it has no data and is not being merged).
- Importing from web URLs, photos, shopping lists.
- Using last-made dates for suggestions ("not cooked in a while"). The date
  is stored now so this can come later.

## Anti-goals (failure even if it works)

- A book recipe the owner can make is hidden because it lists salt or oil.
- Claude tokens spent on matching the book against the fridge (matching is
  plain code, 0 tokens, like the rest of the kitchen tools).
- A saved recipe lost or broken because TheMealDB changes or is down: saving
  copies the full recipe into the book.
- `remove recipe 3` being read as "remove 'recipe 3' from the fridge list".

## Constraints

- Same stack and patterns as Stage 1: Python, the kitchen MCP server, the
  rule-based router, SQLite fridge-list database, tests with no network and
  no API calls.
- Claude's reply cap (`max_tokens` 400) is too small for Claude to send a
  full recipe as tool input; see Claude's calls.

## Approaches considered

1. **Extend the existing store (picked by the owner).** New tables in the
   fridge-list SQLite file, a new `book.py` for storage and matching, new MCP
   tools and router commands. Matches how pantry and timers work; matching
   is free.
2. **One file per recipe in a folder.** Hand-editable, but two places data
   lives, and a hand edit could break matching.
3. **Let Claude match.** Send the whole book to Claude. Better with loose
   wording, but costs tokens on every ask, growing with the book, against
   the "kitchen tools are free" principle.

## Design

### Data

In the existing database file (`load_settings().db_path`):

- `book_recipes`: id, name (unique, compared after `normalise`), method,
  source (`mealdb` or `own`), mealdb_id (nullable), url (nullable),
  saved_at, last_made (nullable).
- `book_ingredients`: recipe_id, position, name, amount (amount is free
  text, may be empty: "800g", "2 tbs", "to taste").
- `staples`: name (primary key, normalised). Created and seeded with the
  default list only when the table is first created, so the owner's
  removals stick.

Default staples: salt, black pepper, olive oil, vegetable oil, plain flour,
sugar, baking powder, soy sauce, vinegar, tomato puree, stock cubes, dried
herbs, garlic, water.

### Matching (plain code)

For each book recipe, each ingredient is *covered* if it matches any
fridge-list item or staple; the rest are *missing*.

Ingredient match rule: lower-case, split into words, drop simple plurals
(`potatoes`→`potato`, `onions`→`onion`, `eggs`→`egg`), then two names match
if one's words are all contained in the other's. So fridge `potato` covers
`floury potatoes`; staple `garlic` covers `garlic clove`; fridge `chicken`
does not cover `beef`. Known looseness, accepted for now because a false
"you can make this" is cheap (the owner sees the ingredient list):
fridge `milk` covers `coconut milk`, `butter` covers `peanut butter`.

Staples match one way only: every word of the staple must be in the
ingredient (`garlic` covers `garlic clove`; `tomato puree` does not cover
`tomatoes`, `olive oil` does not cover `olives`). Added after the final
review: the two-way rule let default staples cover real ingredients.

Decided by the owner after the review:

- Accents never matter (`crème fraîche` = `creme fraiche`).
- Alternative spellings and names are the same ingredient (`chilli` /
  `chili` / `chillies`, `eggplant` = `aubergine`, `scallions` = `spring
  onions`, `ground beef` = `beef mince`, and so on; the list is
  `ALIASES` in `matching.py`).
- Stock in any form is stock: `stock cubes`, `chicken stock`, `beef broth`,
  `bouillon`.
- Neutral oils are one oil (vegetable, sunflower, canola, rapeseed, corn,
  "cooking oil", plain "oil"); sesame, peanut, olive and chilli oil are not.
- Every flour is the same flour (plain, self-raising, GF, cornflour,
  cornstarch, bread flour, ...), but not things made from it
  (`flour tortillas`).
- A book recipe that is missing anything is only shown if at least one of
  its ingredients is on the fridge list. A recipe you can make right now
  (for example staples only) is always shown.

Shown: recipes with 0 to 3 missing. Order: fewest missing first, then most
recently made, then A to Z.

### The `recipes` reply

```
From your recipe book:
1. Mum's lasagne
2. Ham hock colcannon (missing: cabbage, spring onions)
New ideas:
3. Mustard champ (uses: butter, milk, mustard)
4. ...
Type 'recipe <number>' for the full recipe, 'save <number>' to keep one.
```

- One numbering across both sections so `recipe N`, `save N`, `made N`
  work on any line.
- Book section left out if nothing qualifies; "New ideas" still searched
  from fridge-list items only (not staples, which would flood results).
- A TheMealDB idea already in the book (same mealdb_id) isn't repeated.
- If TheMealDB is down, the book section still shows, with the usual
  "couldn't reach" line in place of new ideas.

### Commands (router, 0 tokens)

| Command | Does |
|---|---|
| `book` / `recipe book` | List all book recipes, numbered (sets the list `recipe N` uses) |
| `recipe N` | Full recipe for line N of the last list (book or TheMealDB) |
| `save N` | Copy line N into the book (fetches full details if from TheMealDB) |
| `made N` / `i made N` | Save if needed, set last_made to today |
| `delete recipe N` / `remove recipe N` | Delete line N from the book (must be a book recipe) |
| `staples` | Show the staples list |
| `add staple X` / `remove staple X` | Edit staples (comma lists allowed, like fridge adds) |

Router: these patterns are matched before the general `add`/`remove`
patterns. `save`/`made`/`delete` with no recent list reply "type 'recipes'
or 'book' first", as `recipe N` does today. Help text updated.

Replies: saving a recipe already in the book says so ("Already in your
recipe book: X."), in line with the fridge list's "already" replies.

### MCP tools (for Claude; docstrings stay short)

- `recipes_from_pantry`: now returns book section then TheMealDB, as above,
  each line ending in an id: `[book:12]` or `[meal:53035]`.
- `recipe_details(id)`: accepts either id form.
- `book_save(id)`: save a `meal:` id into the book (or no-op if present).
- `book_add(name, ingredients: [{name, amount}], method)`: the owner's own
  recipe.
- `book_update(id, name?, ingredients?, method?)`: replace any of these
  fields; ingredients are sent as the whole new list, never line edits.
- `book_made(id)`, `book_list()`, `book_delete(id)`.
- `staples_list()`, `staples_add(items)`, `staples_remove(item)`.

System prompt gains one line: the recipe book exists; to save the owner's
own recipe, split ingredients into name and amount and call `book_add`;
to change one, read it with `recipe_details` and call `book_update`.

### Error handling

- `save N` on a TheMealDB line while TheMealDB is down: nothing saved,
  usual "couldn't reach" message.
- `book_add` with a name already in the book: not saved, reply names the
  clash so Claude can ask for another name.
- `book_add` with no ingredients or empty method: rejected with a reason.
- `book_update` renaming to a name already in the book, or emptying the
  ingredients or method: rejected with a reason, recipe unchanged.

### Testing

Same approach as Stage 1, failing test first: matching rule and plural
handling, staples seeding only once, ordering and the 3-missing limit,
dedupe with TheMealDB, combined numbering in the app, router patterns
(including `remove recipe 3` not hitting the fridge list), MCP tools via
`KitchenLink`, TheMealDB-down cases with the fake client.

## Decided by the owner

- Recipes get in both ways: one-command save from suggestions, and own
  recipes through Claude.
- A staples list, editable, starting from the default list above.
- Book recipes missing 1 to 3 ingredients are still shown, with what's
  missing.
- Approach 1: extend the existing store.
- Saved recipes can be changed (added after the first draft).

## Claude's calls (open to change)

- `made N` also saves and records a date; the date isn't used yet.
- Saving copies the whole recipe rather than storing a link.
- One numbering across book and TheMealDB lines.
- Matching rule as above (word containment, simple plurals).
- Raise `max_tokens` from 400 to 1500 so Claude can send a full recipe to
  `book_add`. Answers stay short through the system prompt; the cap only
  costs anything when used.
- Recipe names unique, including on rename.
- Changes go through Claude, not a plain command (any kind of change in
  one sentence; costs a few tokens per change).
- A changed TheMealDB recipe becomes the owner's version: source stays
  `mealdb` with its link for reference, and it is never refreshed from
  TheMealDB.

## Left to the builder

- Module layout (`book.py` alongside `pantry.py`; whether staples live in
  it or their own module).
- Exact table columns/types and how ingredients are stored, within the
  shape above.
- Wording of replies, following the existing style.
- `MealDB.details` currently joins measure and name into one string
  ("800g Floury Potatoes"). Saving needs them apart (TheMealDB sends
  `strIngredientN` and `strMeasureN` separately), so keep both on
  `MealDetails` and build the display string where it's shown.
