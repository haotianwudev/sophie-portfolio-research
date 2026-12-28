# Working on sophie-portfolio-research

A SOPHIE plugin (see README.md). Before any change:

1. Read docs/PROGRESS.md (where work stopped, newest first). The plan is in SOPHIE's own wiki:
   `research/allocation-research-plan`. The wiki is private: never copy its text into this repo.
2. Read sophie-code's docs/DESIGN.md §0: its rules apply here too (tool replies say what comes next, tests are offline,
   commit named files only on a green suite).
3. Selectors, weighting methods and fund sets are registries: add an entry, never a branch. Do not write an optimizer;
   use skfolio. Anything another plugin could use belongs in sophie-code.
4. A decision sees prices up to its own day only; `test_later_prices_never_change_earlier_weights` guards it.
5. Bump the `/N` in `EtfAllocEngine.version` when a code change alters results.
6. Any research starts with the checklist in SOPHIE's wiki, `research/rules`. Write a study's hypothesis and kill criteria before looking at returns.
7. Every change adds a dated entry to docs/PROGRESS.md.
8. **This repo is public.** Before a push, check the diff for wiki text, manager names and private settings.
