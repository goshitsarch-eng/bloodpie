This is a Blood package (`package.blood` + `.blood` files): bloodpie, Pi rewritten in Blood.
Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for all topics.
Iterate with `blood test` (or `blood test --engine vm` without Clang 16+); finish with `blood check` + `blood lint`.
Blood skill: https://github.com/anomalyco/blood/blob/main/skills/blood/SKILL.md — providers go behind `needs { bloodpie.ai.Transport }`; swap with `provide { bloodpie.ai.Faux }` in tests.
