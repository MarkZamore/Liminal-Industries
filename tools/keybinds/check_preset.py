from itertools import combinations

from build_preset import HERE, PRESET, generate, mappings

# Same-button families whose handlers distinguish screen, hovered region, mode or modifier.
SHARED = {
    "key.keyboard.a": ("key_key.left", "key_key.jei.bookmark"),
    "key.keyboard.f": ("key_key.swapOffhand", "key_key.jei.focusSearch"),
    "key.keyboard.k": ("key_key.craftingtweaks.compress_one", "key_key.craftingtweaks.compress_stack",
                       "key_key.craftingtweaks.compress_all"),
    "key.keyboard.n": ("key_key.disable_voice_chat", "key_key.mekanism.description"),
    "key.keyboard.page.down": ("key_key.jei.nextRecipePage", "key_key.jei.nextCategory"),
    "key.keyboard.page.up": ("key_key.jei.previousRecipePage", "key_key.jei.previousCategory"),
    "key.keyboard.tab": ("key_key.playerlist", "key_key.craftingtweaks.refill_last",
                         "key_key.craftingtweaks.refill_last_stack"),
    "key.mouse.left": ("key_key.attack", "key_key.inventoryessentials.single_transfer",
                       "key_key.inventoryessentials.screen_bulk_drop", "key_key.jei.cheatItemStack",
                       "key_key.jei.toggleHideIngredient", "key_key.jei.maxTransferRecipeBookmark",
                       "key_key.jei.transferRecipeBookmark", "key_key.jei.showRecipe2",
                       "key_key.jei.cheatOneItem", "key_key.jei.toggleCheatModeConfigButton"),
    "key.mouse.middle": ("key_key.pickItem", "key_key.inventorysorter.sort", "key_key.jei.cheatItemStack2"),
    "key.mouse.right": ("key_key.use", "key_key.jei.cheatOneItem2", "key_key.jei.toggleWildcardHideIngredient",
                        "key_key.jei.showUses2", "key_key.jei.clearSearchBar"),
}


def main():
    baseline = mappings(HERE / "registered-options.txt")
    assert PRESET.read_bytes() == generate(), "Preset differs from the generator."
    preset = mappings(PRESET)
    assert preset.keys() == baseline.keys(), "The preset must cover the saved Options inventory."
    last_vanilla = list(baseline).index("key_key.hotbar.9")
    vanilla = set(list(baseline)[:last_vanilla + 1])
    for name, key in preset.items():
        assert (key == "key.keyboard.unknown") == (baseline[name] == "key.keyboard.unknown"), name
        if name in vanilla:
            assert key == baseline[name], f"Base action changed: {name}"
    active = {name: key.split(":")[0] for name, key in preset.items() if key != "key.keyboard.unknown"}
    allowed = {(key, frozenset(pair)) for key, names in SHARED.items() for pair in combinations(names, 2)}
    actual = {(key, frozenset((a, b))) for (a, key), (b, other) in combinations(active.items(), 2) if key == other}
    assert actual == allowed, f"Changed shared-button pairs: {actual ^ allowed}"
    assert all(preset[n] == baseline[n] for names in SHARED.values() for n in names), "A reviewed chord changed."
    print(f"{len(preset)} saved bindings, {len(active)} assigned, {len(actual)} reviewed shared-button pairs.")


if __name__ == "__main__":
    main()
