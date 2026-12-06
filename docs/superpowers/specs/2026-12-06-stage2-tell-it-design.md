# Stage 2 "tell it" — design

## Why
Roadmap Stage 2 (`2026-11-29-kitchen-assistant-design.md`): the owner says what
changed in normal words — "got chicken and two peppers", "used the last of the
milk" — and the fridge list updates. It is also the project's lesson in getting a
small, structured answer out of Claude cheaply. Today such lines go through the full
chat (system prompt, every tool, history, up to 5 rounds): it works, but costs far
more than the job needs, and removes go one item per tool call.

## Decisions (owner)
- The list keeps **names only**: "two peppers" adds peppers. No amounts, no database change.
- **Approach A**: a dedicated one-shot Claude request with a fixed answer shape.

## Approaches considered
- **A. Dedicated "tell it" request (chosen):** trigger words route the line to one
  small Claude call returning `{add, remove}`; code applies it. Cheap, predictable,
  teaches structured output. Phrasings without a trigger word fall back to chat.
- B. Keep the chat, add a combined update tool: quickest, but every update still
  pays for the full chat and teaches little new.
- C. Plain word rules, no Claude: free, but breaks on real speech ("the kids ate
  all the yoghurt"); Stage 4's trained model is the place to replace Claude.

## How it works
1. **Router** (`router.py`): a line whose start (after an optional "i", "we",
   "just", "we've", "i've") is a trigger phrase becomes `Command("tell", {"text": line})`.
   Triggers: got, bought, picked up, used, used up, finished, ran out of, out of,
   ate, threw out, threw away. Exact commands still match first; punctuation never matters.
2. **Tell call** (new `src/kitchen/tell.py`): one `messages.create` to the chat model
   (Haiku 5.5) with a short system prompt, **no history**, and **structured output**
   (`output_config.format` JSON schema `{add: [str], remove: [str]}`), low effort,
   small `max_tokens`. (Forcing a tool call is rejected on newer models; structured
   output guarantees the same shape.) The current fridge list is included so removes
   use the names already on it ("milk" -> "semi-skimmed milk").
   Prompt rules: plain item names, amounts and filler dropped ("two peppers" ->
   "peppers", "a bag of rice" -> "rice"), descriptive words kept ("chicken thighs").
3. **Apply** (app side, through the MCP link like every other command):
   `pantry_add` once for all adds, `pantry_remove` per remove.
   Reply combines the tool replies, e.g. "Added: chicken, peppers. Removed milk."
   followed by the token meter line, as for chat.
4. **Nothing found** (both lists empty): reply "I didn't catch any items — try
   'add chicken' or 'remove milk'." (no second, pricier chat call).
5. **Errors**: same friendly connection/API messages as `ClaudeChat`; no key set ->
   same no-key message chat gives.

## Calls I made (builder may revisit)
- "used the eggs" was a free plain command; "used" is now a trigger, so it goes through
  the tell call (fractions of a penny) and handles "used the last of the milk".
  `remove eggs` stays free.
- No confirmation step: the reply shows exactly what changed; mistakes are fixed with
  `remove`/`add`. Asking first would double every update.
- The tell call does not join chat history (it's a list update, not a conversation).
- Help text gains one line: `got chicken and peppers / used the milk`.

## Non-goals
- Amounts, units, use-by dates.
- Changing recipe matching, the recipe book or staples.
- Understanding updates that don't start with a trigger word (they still reach chat,
  which can still update the list).

## Anti-goals
- A question being taken as an update ("got any ideas for dinner?" must not add
  "ideas"). Lines with a question word or "?"-style phrasing after the trigger
  ("got any", "used for", "how") go to chat instead; Claude is also told an empty
  answer is fine when nothing changed.
