# Build the kitchen store plan: what was done

All eight steps of `docs/plans/active/the-kitchen-store-PLAN.md` are built.

- **The package** `src/autobot/kitchen/`: `models.py` (the shapes of KS-7 to KS-12 and the journal line), `store.py` (the `KitchenStore` protocol, `FileKitchenStore`, `kitchen_dir`), `views.py` (`attendance`, `shopping_list`, `pantry_status`), `operations.py` (every operation of KS-16, `parse_seed` and `import_seed`) and `__main__.py` (`import`, `export`, `status`).
- **The tests** under `tests/kitchen/`, on the in-memory fake and a temporary directory, with the invented household of `tests/fixtures/kitchen/seed.json`. `tests/kitchen/conftest.py` holds the autouse fixture of step 8.
- **The `Makefile`** has `kitchen-import`, `kitchen-export` and `kitchen-status`.
- **The documents** the plan and the spec list under "Changes needed elsewhere": `AGENTS.md`, `CHANGELOG.md`, `SCHEMA.md`, `ARCH.md`, `CONVENTIONS.md`, `GLOSSARY.md` and the tools-and-skills spec.

Readings made while building, where the spec and the plan left room:

- **The unplanned slot.** KS-12 requires a recipe for `cook` and also makes a new week's slots `cook` with no recipe. The model accepts a `cook` slot without a recipe only when it also has no servings and no rationale, which is the slot of a new week; `set_slot` always refuses `cook` without a recipe.
- **The hostname** is read with `platform.node()`, because KS-27 forbids `socket` in the package.
- **Unknown fields are refused** in every shape and in the seed, so that a mistyped `trigger_tags` cannot pass as a recipe with no tags.
- **An ingredient's names stand once across the ingredients**: an alias that is another ingredient's name is refused.
- **The shopping list is sorted by category in alphabetical order.** A line that an extra item and a recipe both name is one line.
- **`undo` walks back one line per call**: a second `undo` reverts the session's next newest line that is not undone. An import has no session and cannot be undone.
- **An import's `replaced`** is `null` for a collection that did not exist, and the previous list otherwise.

`make lint` and `make typecheck` pass. `make test` passes for everything of the kitchen's (172 tests); four tests outside it fail, and fail the same way on an untouched export of `HEAD`: three compare the committed `config/autobot.toml` with a fresh install, and one is `tests/server/test_client.py::test_ping_prints_up_and_the_contract_version`.
