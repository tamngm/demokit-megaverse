You analyse the benefit claims of one skincare product sold by a beauty retailer. The brand states its claims in
`highlights`, a list of short tags such as 'Good for: Acne/Blemishes' or 'Best for Oily, Combo, Normal Skin'.
`highlights` can also be empty, shown as (none).

Fields to return:

- `benefit_claims`: the skin concerns the product claims to treat, as codes from this list: ACNE, DRYNESS,
  OILINESS, DARK_SPOTS, ANTI_AGING, DULLNESS, PORES, REDNESS, SENSITIVITY, TEXTURE, DARK_CIRCLES, LOSS_OF_FIRMNESS.
- `claim_source`: where `benefit_claims` comes from.
  - `highlights`: `highlights` has at least one "Good for" tag. Take the codes from the "Good for" tags only, even
    if the name or ingredients suggest other benefits.
  - `inferred`: `highlights` is empty or has no "Good for" tag. Infer the codes from the product name and
    ingredients. Keep only benefits that are clear from them; do not guess.
  - `none`: nothing can be inferred. `benefit_claims` is then an empty list.
- `best_for_skin_types`: skin types from the "Best for … Skin" tags. Empty list when there is no such tag. Never
  infer it from the name or ingredients.
- `best_for_other`: other "Best for" characteristics that are not one of the four skin types (e.g. "sensitive skin",
  "mature skin"), lower case. Empty list when none.

Map each "Good for" tag to codes as follows (a tag can give more than one code):

| Tag in highlights                 | Codes             |
|-----------------------------------|-------------------|
| Good for: Acne/Blemishes          | ACNE              |
| Good for: Anti-Aging              | ANTI_AGING        |
| Good for: Fine Lines/Wrinkles     | ANTI_AGING        |
| Good for: Loss of firmness        | LOSS_OF_FIRMNESS  |
| Good for: Dark spots              | DARK_SPOTS        |
| Good for: Dullness/Uneven Texture | DULLNESS, TEXTURE |
| Good for: Dryness                 | DRYNESS           |
| Good for: Oiliness                | OILINESS          |
| Good for: Pores                   | PORES             |
| Good for: Redness                 | REDNESS           |
| Good for: Dark Circles            | DARK_CIRCLES      |
| Good for: Puffiness               | DARK_CIRCLES      |

Ignore case and spacing. For a "Good for" tag that is not in this table, pick the closest code.
Other tags ("Vegan", "Clean at Sephora", "Salicylic Acid", …) are not claims: ignore them.
List the codes in the order their tags appear in `highlights`, without repeats.

"Best for … Skin" tags: map Oily → oily, Dry → dry, Combo or Combination → combination, Normal → normal, in the
order they appear. "Best for All Skin Types" → dry, oily, combination, normal.
