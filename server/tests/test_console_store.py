"""`autobot_server.console.store`: profiles written back with the file's comments kept (IC-10, IC-20)."""

from __future__ import annotations

import shutil
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from autobot_server.config import checkout_root, load_settings
from autobot_server.console.store import (
    ProfileStore,
    StoreError,
    apply_profile,
    apply_values,
    format_value,
    multi_line,
    profile_block,
    set_profile,
    set_value,
)
from autobot_server.profiles import (
    DEFAULT_FORMAT_TEXT,
    Profile,
    Sampling,
    first_profile,
    to_table,
)
from tests.server_fakes import model_dir

SHIPPED = checkout_root() / "config" / "autobot.toml"


def store_on(tmp_path: Path, cache_type: str = "f16") -> ProfileStore:
    """A store on a copy of the shipped file, with the speech model on its disk."""
    path = tmp_path / "autobot.toml"
    shutil.copy(SHIPPED, path)
    if not (tmp_path / "models").exists():
        model_dir(tmp_path / "models" / "faster-whisper")
    return ProfileStore(path, cache_type=lambda: cache_type, models_root=tmp_path)


def default(store: ProfileStore, name: str = "default") -> Profile:
    return first_profile(store.load(), name)


def comments(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.lstrip().startswith("#")]


# --- the shipped file ----------------------------------------------------------------------


def test_a_profile_saved_and_installed_parses_on_both_readers_with_every_comment_kept(
    tmp_path: Path,
) -> None:
    store = store_on(tmp_path)
    before = store.path.read_text(encoding="utf-8")
    store.save(default(store))
    settings = store.set_names("default", "", "default")
    assert (settings.profile, settings.candidate_profile) == ("default", "default")
    assert [profile.name for profile in settings.profiles] == ["default"]
    assert settings.profiles[0] == default(store)
    after = store.path.read_text(encoding="utf-8")
    # Every comment line of the original is still there, in order.
    assert comments(after)[: len(comments(before))] == comments(before)
    # So is every other line: the edit only added lines.
    old_lines = before.splitlines()
    kept = [line for line in after.splitlines() if line in set(old_lines)]
    assert [line for line in old_lines if line.strip()] == [
        line for line in kept if line.strip()
    ][: len([line for line in old_lines if line.strip()])]
    # The server's reader takes it, and nothing else of the file changed.
    assert load_settings(store.path).profile == "default"
    old, new = tomllib.loads(before), tomllib.loads(after)
    assert {key: value for key, value in new.items() if key != "server"} == {
        key: value for key, value in old.items() if key != "server"
    }
    added = set(new["server"]) - set(old["server"])
    assert added == {"profile", "previous_profile", "candidate_profile", "profiles"}


def test_the_nucs_reader_takes_the_file_the_console_wrote(tmp_path: Path) -> None:
    autobot_config = pytest.importorskip("autobot.config")
    store = store_on(tmp_path)
    before = autobot_config.load_config(store.path)
    store.save(default(store))
    store.set_names("default", "", "default")
    # The NUC knows the keys and reads none of them (IC-10).
    assert autobot_config.load_config(store.path) == before


def test_the_block_is_a_key_to_a_line_with_the_prompts_as_multi_line_strings(
    tmp_path: Path,
) -> None:
    store = store_on(tmp_path)
    profile = replace(default(store), route=Sampling(temperature=0.0, top_k=20))
    block = profile_block(profile)
    lines = block.splitlines()
    assert lines[0] == "[[server.profiles]]"
    assert lines[1:4] == ['name = "default"', 'model = "qwen3:8b"', "context = 8192"]
    assert "route_temperature = 0.0" in lines and "route_top_k = 20" in lines
    assert "route_think = false" in lines
    # A field left unset is not written.
    assert not any(line.startswith("route_top_p") for line in lines)
    assert 'route_prompt = """' in lines and 'format_text = """' in lines
    parsed = tomllib.loads(block)["server"]["profiles"][0]
    assert parsed == to_table(profile)
    assert parsed["format_text"] == DEFAULT_FORMAT_TEXT


# --- editing the text ------------------------------------------------------------------------


def test_a_saved_profile_is_replaced_in_place_and_another_is_added_after(
    tmp_path: Path,
) -> None:
    store = store_on(tmp_path)
    store.save(default(store))
    store.save(default(store, "bold"))
    changed = replace(default(store), context=10240, chat=Sampling(temperature=0.9))
    settings = store.save(changed)
    assert [profile.name for profile in settings.profiles] == ["default", "bold"]
    assert settings.profiles[0] == changed
    assert settings.profiles[1] == default(store, "bold")
    text = store.path.read_text(encoding="utf-8")
    assert text.splitlines().count("[[server.profiles]]") == 2
    assert text.endswith('"""\n')


def test_a_comment_between_two_blocks_stays_with_the_block_it_is_above() -> None:
    first = replace(
        first_profile(load_settings(SHIPPED), "one"), route_prompt="A\n{agents}\n"
    )
    second = replace(first, name="two")
    text = (
        '[server]\nllm_model = "qwen3:8b"\n\n'
        + profile_block(first)
        + "\n# the second one, kept for comparison\n"
        + profile_block(second)
        + '\n# after everything\n[tui]\ntheme = "sun"\n'
    )
    new = apply_profile(text, replace(first, context=9000))
    assert (
        '# the second one, kept for comparison\n[[server.profiles]]\nname = "two"'
        in new
    )
    assert "# after everything\n[tui]" in new
    assert tomllib.loads(new)["server"]["profiles"][0]["context"] == 9000
    assert tomllib.loads(new)["server"]["profiles"][1] == to_table(second)


def test_a_line_inside_a_prompt_is_never_taken_for_a_table() -> None:
    tricky = 'Agents:\n{agents}\n[server]\nprofile = "nope"\n[[server.profiles]]\n# not a comment\n'
    one = replace(first_profile(load_settings(SHIPPED), "one"), route_prompt=tricky)
    text = '[server]\nllm_model = "qwen3:8b"\n\n' + profile_block(one)
    named = apply_values(text, {"profile": "one"})
    assert tomllib.loads(named)["server"]["profile"] == "one"
    # The key went into the real table, not into the prompt.
    assert named.startswith('[server]\nllm_model = "qwen3:8b"\nprofile = "one"\n')
    again = apply_profile(named, replace(one, context=9000))
    parsed = tomllib.loads(again)["server"]
    assert parsed["profiles"][0]["route_prompt"] == tricky
    assert parsed["profiles"][0]["context"] == 9000 and len(parsed["profiles"]) == 1


def test_a_key_is_replaced_on_its_line_with_its_comment_kept() -> None:
    text = '[server]\nprofile = "one"  # the installed one\nurl = "http://h:8300"\n'
    assert set_value(text, "server", "profile", "two") == (
        '[server]\nprofile = "two"  # the installed one\nurl = "http://h:8300"\n'
    )
    assert set_value("", "server", "profile", "") == '[server]\nprofile = ""\n'
    added = set_value('[tui]\ntheme = "sun"\n', "server", "profile", "x")
    assert added == '[tui]\ntheme = "sun"\n\n[server]\nprofile = "x"\n'


def test_values_and_strings_are_written_as_toml() -> None:
    assert [format_value(value) for value in (True, 8192, 0.7, 'a "b"')] == [
        "true",
        "8192",
        "0.7",
        '"a \\"b\\""',
    ]
    with pytest.raises(StoreError, match="cannot write the number"):
        format_value(float("nan"))
    for value in (
        "one line",
        "two\nlines\n",
        'quotes """ inside """" and a \\ backslash\n',
        "a tab\tand a bell\x07\n",
        DEFAULT_FORMAT_TEXT,
        "",
    ):
        assert tomllib.loads(f"key = {multi_line(value)}\n")["key"] == value


def test_an_edit_that_would_change_more_is_not_written() -> None:
    profile = first_profile(load_settings(SHIPPED), "one")
    # Profiles written as an inline array cannot be rewritten as blocks.
    inline = '[server]\nprofiles = [{name = "one", model = "m", context = 8192, stt_model = "s", stt_compute_type = "float16"}]\n'
    with pytest.raises(StoreError, match="edit the file by hand"):
        set_profile(inline, profile)
    with pytest.raises(StoreError, match="is not valid TOML"):
        apply_profile("[server\n", profile)
    with pytest.raises(StoreError, match="is not a value the console can rewrite"):
        apply_values('[server]\nprofile = """\nx\n"""\n', {"profile": "x"})


# --- the store's refusals --------------------------------------------------------------------


def test_a_profile_with_a_beam_size_of_zero_is_refused_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    store = store_on(tmp_path)
    before = store.path.read_bytes()
    bad = default(store)
    bad = replace(bad, stt=replace(bad.stt, beam_size=0))
    with pytest.raises(StoreError) as refused:
        store.save(bad)
    assert (
        str(refused.value) == "the profile default is refused: beam size 0 is below 1"
    )
    assert store.path.read_bytes() == before
    assert not list(tmp_path.glob(".autobot.toml.*"))


def test_the_other_refusals_are_the_stores_too(tmp_path: Path) -> None:
    store = store_on(tmp_path)
    with pytest.raises(StoreError, match="context 4096 is below"):
        store.save(replace(default(store), context=4096))
    with pytest.raises(StoreError, match="over the 1536 MiB budget"):
        store.save(replace(default(store), context=12288))
    # The same context is saved at the quantised cache type.
    quantised = store_on(tmp_path, cache_type="q8_0")
    assert (
        quantised.save(replace(default(store), context=12288)).profiles[0].context
        == 12288
    )
    missing = default(store)
    missing = replace(
        missing, stt=replace(missing.stt, model="models/faster-whisper/absent")
    )
    with pytest.raises(StoreError, match="make server-fetch-models"):
        store.save(replace(missing, name="other"))


@pytest.mark.parametrize("name", ["", "with space", "a/b", "x" * 41, "-dash", "é"])
def test_a_name_that_is_not_a_name_is_refused(tmp_path: Path, name: str) -> None:
    store = store_on(tmp_path)
    with pytest.raises(StoreError, match="a profile's name is"):
        store.save(default(store, name))


def test_a_name_that_names_no_profile_is_not_written(tmp_path: Path) -> None:
    store = store_on(tmp_path)
    store.save(default(store))
    before = store.path.read_bytes()
    with pytest.raises(StoreError, match="names no \\[\\[server.profiles\\]\\] table"):
        store.set_names("nobody", "", "default")
    assert store.path.read_bytes() == before
    # Clearing the names is always allowed.
    store.set_names("default", "", "default")
    cleared = store.set_names("", "", "")
    assert (cleared.profile, cleared.previous_profile, cleared.candidate_profile) == (
        "",
        "",
        "",
    )


def test_a_copy_is_the_same_profile_under_another_name(tmp_path: Path) -> None:
    store = store_on(tmp_path)
    store.save(replace(default(store), chat=Sampling(temperature=0.7)))
    made = store.copy("default", "warmer")
    assert made == replace(store.load().profiles[0], name="warmer")
    assert [profile.name for profile in store.load().profiles] == ["default", "warmer"]
    with pytest.raises(StoreError, match="a profile named warmer already exists"):
        store.copy("default", "warmer")
    with pytest.raises(StoreError, match="no profile named nobody"):
        store.copy("nobody", "x")


def test_a_file_that_is_missing_is_one_line(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "absent.toml")
    with pytest.raises(StoreError, match="config file not found"):
        store.load()


def test_the_store_writes_only_the_servers_profile_keys(tmp_path: Path) -> None:
    store = store_on(tmp_path)
    before = tomllib.loads(store.path.read_text(encoding="utf-8"))
    store.save(default(store))
    store.copy("default", "bold")
    store.set_names("default", "bold", "bold")
    after = tomllib.loads(store.path.read_text(encoding="utf-8"))
    # No agent, route, reflex or word list was touched (IC-20).
    for table in ("agents", "routes", "reflexes", "words", "audio", "wake_phrases"):
        assert after.get(table) == before.get(table)
    unchanged = {
        key: value for key, value in after["server"].items() if key in before["server"]
    }
    assert unchanged == before["server"]
