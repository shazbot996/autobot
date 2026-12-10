---
type: schema
title: "autobot — Schema"
authority: descriptive
status: active
provenance:
  - written: schiele/edge-control-plane-step-3-and-leftovers
    at: 2026-11-28T18:33:53Z
    mode: revise
  - written: schiele/build-the-kitchen-store-plan
    at: 2026-12-08T18:10:59Z
    mode: revise
---

# autobot — Schema

The schema document records the data shapes that more than one part of autobot depends on, where each is defined, and its fields. The built shapes are described from the code: the configuration file and the wake phrase configuration inside it; the listener's events (`WakeEvent`, `ScoreEvent`, and the `transcript`, `reflex`, `turn` and `level` lines), its snapshot hand-off and its request hand-off; the manifest line of the voice dataset; and the evaluation file a training run writes beside a model. The kitchen store's collections and its journal line are described from the code too, and are the first shape of agent memory. The shapes of the parts not yet built (rules, agent definitions, the memory of any other agent) are still the sketch the Smart Start intake implies, listed with only the fields the intake supports, so that the specs and plans have a shared name for each.

## One section per shape: where it is defined, and its fields as a table

### Configuration file

Defined in `config/autobot.toml`, in TOML, and loaded and validated by `src/autobot/config.py` (`load_config`) into frozen dataclasses with the standard library's `tomllib`. It is the only place configuration lives: the terminal user interface writes its changes back to this file and keeps no store of its own. Setting the environment variable `AUTOBOT_CONFIG` loads a different file. An unknown table or key, a missing required one, or a value of the wrong type is a one-line `ConfigError`, not a traceback. Shared by the listener, the audio check, the training and the terminal user interface.

| Table | Field | Type | Meaning |
|---|---|---|---|
| `[host]` | `nuc_hostname` | string, default empty | The hostname of the NUC. The listener, the audio check and the service installer refuse to run when this machine's hostname differs from it or it is empty. |
| `[audio]` | `input_device` | string or whole number, required | The microphone: a case-insensitive substring of a device name (an exact name wins), or a device index. On the NUC it is `autobot_ec_source`, the echo-cancelled source: a PipeWire node and the ALSA device of the same name (EC-3). The listener refuses to start unless it is a PipeWire source. |
| `[audio]` | `output_device` | string or whole number, required | The speaker, named the same way. On the NUC it is `autobot_ec_sink`, the echo canceller's sink, which must be a PipeWire sink. |
| `[audio]` | `raw_input_device` | string or whole number, default empty | The microphone before echo cancellation, named the same way. Only `make echo-check` reads it, to measure the canceller against (EC-4); the check refuses while it is empty. On the NUC it is `autobot_raw_source`. No consumer reads it. |
| `[audio]` | `sample_rate` | whole number, default `16000` | Samples per second of the audio the listener reads. |
| `[audio]` | `frame_ms` | whole number, default `80` | The length of one frame in milliseconds. It must be a whole number of samples at `sample_rate`; the default gives 1280 samples. |
| `[[wake_phrases]]` | (list) | one or more tables | The wake phrases; see **Wake phrase configuration** below. |
| `[tones]` | `sound` | string, default `blip` | The timbre every tone of autobot's is played in, one of the ten synthetic `SOUNDS` of `src/autobot/tones.py`: `blip`, `chirp`, `zap`, `acid`, `fm ping`, `8-bit`, `crush`, `laser`, `tick`, `robot`. Each note lasts an eighth of a second or less. The table is optional. The **Tones** screen writes it. A file that still has an `[ack]` table is refused: the acknowledgement is no longer spoken. |
| `[tones]` | `notes` | pair of note names, default `["E5", "A5"]` | The two notes (A, B) every verb plays in its own order: `open` (the wake) A B, `close` (a session ends) B A, `heard` (a command is handed on, a reflex acts) A. A note is a letter, an optional `#` or `b` and an octave from 3 to 7. |
| `[tones]` | `volume` | number, default `0.3` | The loudest sample of a tone, as a share of full scale. More than 0, at most 1. |
| `[tui]` | `theme` | `light` \| `dark` \| `sun`, default `light` | The colour theme of the terminal user interface. The table is optional. Pressing `T` in the interface switches to the next theme and writes it here (TS-13). The valid names are `TUI_THEMES` in `src/autobot/config.py`. |
| `[session]` | `idle_seconds` | number, default `5.0` | How long a session listens for a command before it ends. More than 0, at most 60. The table is optional. The **Reflexes and timing** screen writes it. `confirm_seconds` is refused by name: nothing is confirmed. |
| `[[reflexes]]` | (list) | tables, optional | The reflexes (EC-6): each has a `phrase` (the words said after the wake phrase), an `action` (`cancel`, `progress`, `quiet`, `repeat`, `server`, or one of the session verbs `submit`, `hold`, `drop_last`, `read_back`, `compose` and `quick`: `REFLEX_ACTIONS`). A reflex acts at once, never asking first; `confirm` and `confirm_question` are refused by name. A phrase stands once and may not be a `[[routes]]` command. Without the table the five reflexes of EC-8 and the six of TT-8 apply. `compose` ("long question") and `quick` ("short question") also set the standing listening mode the face holds, which starts as `[timing] listening_mode` (`quick` or `composing`). |
| `[[routes]]` | (list) | one or more tables, optional | The agent routing rules, in the order they are tried; see **Rule** below. Without the table, one rule routes `echo` to the echo agent. |

### Wake phrase configuration

Defined as one `[[wake_phrases]]` table per phrase in `config/autobot.toml`, loaded as `WakePhraseConfig` in `src/autobot/config.py`. At least one entry is required, and no phrase may be configured twice (compared without regard to case). Shared by the listener (which detects the phrase), the training and the install (which read the phrase and write its `kind`, `model` and `threshold`) and, later, the agent host (which is selected by it). One phrase is configured: `autobot`. On a fresh install it has `kind = "text_match"`, an empty `model` and `threshold = 0.5`; installing a trained candidate from the interface writes `kind = "openwakeword"`, the model path and the recommended threshold (TS-2, TS-8).

| Field | Type | Meaning |
|---|---|---|
| `phrase` | string, required | The spoken phrase the listener watches for. |
| `kind` | `text_match` \| `openwakeword` \| `sherpa_kws`, required | The detector that implements the phrase. `text_match` tests whether the local transcript of a stretch of speech contains the phrase; `openwakeword` scores the audio with a model file trained for the phrase; `sherpa_kws` is sherpa-onnx's open-vocabulary keyword spotter, which needs no training. |
| `model` | string, default empty | The path of the model file, relative to the repository root. Required for `openwakeword`, unused by `text_match` and `sherpa_kws`. With none configured, the studio installs to `models/wakeword/<phrase>.onnx`. |
| `threshold` | number above 0 and at most 1, default `0.5` | The score at which the detector fires. For `sherpa_kws` it is twice sherpa-onnx's own keyword threshold, so `0.5` is that library's default. |
| `target` | string, required | What the wake is for. `ack`, the acknowledgement (the `open` tone of `[tones]`), is the only target built; an agent or rule set is the intended target later. |

The valid kinds are listed in `WAKE_PHRASE_KINDS` in `src/autobot/config.py`. A new kind is added there and as a module `src/autobot/listener/engines/<kind>.py`.

### WakeEvent

Defined as the frozen dataclass `WakeEvent` in `src/autobot/listener/detector.py`. A detector returns one when it hears its phrase. `src/autobot/listener/events.py` writes each as one JSON line, UTF-8 and ending in a newline, to the listener's log and to every reader connected to the Unix domain socket `run/listener.sock`. Shared by the listener (which publishes it), the live monitor of the terminal user interface (which reads it) and, later, the rules layer (which will read it).

| Field | Type | Meaning |
|---|---|---|
| `event` | the string `wake` | Present in the JSON line only, to tell this line from a `score` line. |
| `phrase` | string | The configured phrase, as written in the configuration. |
| `target` | string | The phrase's configured target. |
| `kind` | string | The detector kind that heard it. |
| `score` | number from 0 to 1 | The detector's confidence. |
| `at` | timestamp | When it was heard, in UTC. In the JSON line it is ISO 8601 with milliseconds, such as `2026-11-25T21:40:03.512+00:00`. |

### ScoreEvent

Defined as the frozen dataclass `ScoreEvent` in `src/autobot/listener/events.py`: what one detector made of one stretch of speech. The listener writes it as one JSON line to the readers of `run/listener.sock` only, never to the log. A stretch yields one line per configured wake phrase, in the order of the configuration, all with the same `stretch`. A stretch's score lines are published before any `wake` it causes, so a reader ties a `wake`, which carries no identifier, to the stretch of the score lines just before it. Shared by the listener (which publishes it) and the live monitor (`src/autobot/tui/monitor.py`, which reads it without importing the listener).

| Field | Type | Meaning |
|---|---|---|
| `event` | the string `score` | Tells this line from a `wake` line. |
| `phrase` | string | The configured phrase. |
| `kind` | string | The detector kind that scored the stretch. |
| `score` | number from 0 to 1, or `null` | The detector's score for the stretch, rounded to three decimals: for `openwakeword` the model's highest score over the stretch; for `text_match` the confidence of the stretch's last transcript; for `sherpa_kws` the configured threshold when it fired. `null` when the detector produced no score for the stretch. |
| `stretch` | whole number | The stretch identifier: 1 for the first stretch of a listener run, rising by one per stretch. It does not survive a restart of the listener. It is the name `control snapshot --stretch` takes. |
| `at` | timestamp | When the line was published: the end of the stretch, or the wake that closed its score early. ISO 8601 in UTC with milliseconds. |

An example line: `{"event": "score", "phrase": "autobot", "kind": "openwakeword", "score": 0.912, "stretch": 7, "at": "2026-11-26T18:02:11.480+00:00"}`.

### Other socket events: `transcript`, `reflex`, `turn`, `level`

Defined as the frozen dataclasses `TranscriptEvent`, `ReflexEvent`, `TurnEvent` and `LevelEvent` in `src/autobot/listener/events.py`, whose module docstring is the full description. Each is one JSON line to the readers of `run/listener.sock` only, never to the log. Shared by the listener (which publishes them) and the face of the terminal user interface (which reads them).

| Event | Fields | Meaning |
|---|---|---|
| `transcript` | `phrase`, `kind`, `text`, `stretch`, `at` | What was transcribed of a stretch. `kind` is the detector kind that transcribed it, or `reflex` for the reflex listener's own transcript, which is published whatever the wake kind (EC-5): it is where the face reads the words said with the wake, and a confirmation's answer. |
| `reflex` | `stretch`, `phrase`, `action`, `latency_ms`, `at` | A stretch was a reflex: the wake phrase and a `[[reflexes]]` phrase, said alone (EC-7). `latency_ms` is the whole milliseconds from the stretch's last voiced frame to the publish (EC-16). |
| `turn` | `stretch`, `text`, `source`, `at` | What the owner said in one stretch of an open session (EC-14). `source` is who transcribed it: `server:<model>`, the inference server's `/v1/stt`, or `local:tiny.en` (IS-15). The stretch that woke the listener, a reflex, and anything heard while autobot speaks are never turns. |
| `level` | `dbfs`, `peak_dbfs`, `at` | The level of the microphone as the listener captures it: the latest frame's peak in dBFS (`null` for digital silence) and the held peak. At most one line per frame, so one every 80 ms. |

Example lines: `{"event": "reflex", "stretch": 7, "phrase": "stop talking", "action": "quiet", "latency_ms": 612, "at": "2026-11-26T18:02:11.480+00:00"}` and `{"event": "turn", "stretch": 9, "text": "Echo that.", "source": "server:large-v3-turbo", "at": "2026-11-26T18:02:13.020+00:00"}`.

### Request hand-off

Defined in `src/autobot/listener/service.py` ("Requests") and `src/autobot/listener/control.py`. Every request to the running listener but the snapshot goes through one directory. Shared by the listener, the control command, and the face and its router, which run the command as a subprocess.

| File | Written by | Holds |
|---|---|---|
| `run/listener.requests/<time>-<pid>.request` | `control hold`, `control session keep`, `control session close` | One line: `hold S` (S seconds, more than 0), `session keep ready`, `session keep off` or `session close`. It is written under a temporary name and renamed into place. The command then sends the listener `SIGUSR2` and waits up to five seconds. The listener takes the requests oldest first and removes each file once taken, which is how the command knows it was. |

A `hold` closes the listener's speaking gate while something plays: no wake and no turn is published meanwhile, and the reflex listener goes on hearing (EC-13). `session keep` renews the open session's lease of 30 seconds and says whether the inference server's speech-to-text is ready; `session close` ends the session. The directory's files are removed when the listener starts and when it stops.

### Snapshot hand-off

Defined in `src/autobot/listener/service.py` (the listener's side) and `src/autobot/listener/control.py` (the `snapshot` subcommand). The listener holds the audio of the last five scored stretches, each with its pre-roll and at most its last 30 seconds, and the last ten seconds of microphone audio (125 frames), in memory, and writes one of them only when asked. Shared by the listener, the control command and the live monitor, which runs the command as a subprocess.

| File | Written by | Holds |
|---|---|---|
| `run/snapshot.request` | `control snapshot` | A stretch identifier (`snapshot --stretch ID`) or the word `buffer` (`snapshot --buffer`). The command then sends the listener `SIGUSR1` and waits up to five seconds. The listener removes the file when it has answered. |
| `run/snapshot.wav` | the listener | The audio asked for: 16 kHz mono 16-bit WAV, written through a temporary name and `os.replace`. Overwritten by the next snapshot. |
| `run/snapshot.error` | the listener | Instead of the WAV, the one-line reason it could not be written: the stretch is no longer among the five held, nothing has been heard yet, or the request is unreadable. |

All three files are removed when the listener starts and when it stops.

### Voice dataset manifest line

Defined as the frozen dataclass `ClipRecord` in `src/autobot/wakeword/dataset.py`. `data/voice/manifest.jsonl` holds one JSON object per line, one per clip, and is the only record of what each clip is: a WAV in the directory with no line does not exist to the training, and neither does a line whose WAV is gone. The clips are 16 kHz mono 16-bit WAV files beside the manifest, named `<speaker>-<prompt_id or source>-<YYYYmmdd-HHMMSS>.wav`, with `-2`, `-3` added when a name is taken. `data/` is git-ignored: the dataset is never committed and never leaves the NUC (TS-4, TS-5). Shared by the terminal user interface (which writes it), the training and the evaluation (which read it).

| Field | Type | Meaning |
|---|---|---|
| `file` | string | The WAV's file name inside `data/voice/`: a plain name, no directory. |
| `phrase` | string | The wake phrase the clip was recorded for. |
| `prompt` | string | The text of the script prompt that asked for the clip, or a description for a clip with no script prompt: `audio screen`, `monitor: right detection`, `monitor: false accept` or `monitor: missed wake`. |
| `prompt_id` | string, may be empty | The prompt's identifier in the recording script, such as `bare-01`. Empty for a clip with no script prompt. |
| `label` | `positive` \| `negative` \| `ambient` | What the clip is: the phrase, speech that is not the phrase, or the room with nobody speaking. Set by the prompt or the mark, never by hand afterwards. |
| `source` | `session` \| `monitor` | Whether the clip came from a recording session (or the Audio screen), or from a mark in the live monitor. |
| `speaker` | string | The name the speaker gave. |
| `device` | string | The name of the input device the clip was recorded through. |
| `recorded_at` | timestamp | Local date and time of recording, ISO 8601 with seconds and the UTC offset, such as `2026-11-26T17:40:03-05:00`. |

The split between trained and held-out audio is not stored. It is computed from the line, by `split` and `ambient_slices` in the same module, and never changes between runs (TS-6):

- A positive or negative clip with a `prompt_id` is held out when the SHA-1 of `speaker + "/" + prompt_id`, taken as a number, is divisible by five. Every take of a prompt by a speaker lands on the same side.
- A positive or negative clip with an empty `prompt_id` is held out when the SHA-1 of its `file` is divisible by five.
- An ambient clip is split by time: its first four fifths are trained on and its last fifth is held out.

### Model evaluation file

Defined by `stage_eval` and `real_section` in `src/autobot/wakeword/train.py` and `RealScores.to_json` in `src/autobot/wakeword/evaluate.py`. A training run writes it as JSON beside the model it describes: `models/wakeword/candidate.json` beside `candidate.onnx`. An install moves it with the model, so the installed model's is `<name>.json` (`autobot.json`) and the previous model's `<name>.prev.json`. Shared by the training (which writes it), the install (which reads `recommended_threshold` from it and may add `installed_threshold`) and the terminal user interface.

The top level carries the synthetic figures, as before the studio (`sweep`, `metrics_at_threshold`, `worst_hard_negatives`, `near_homophones`), the run's settings (`phrase`, `scale`, `steps`, `hidden`, `exclude_near_homophones`, `trained`) and these:

| Field | Type | Meaning |
|---|---|---|
| `recommended_threshold` | number | The threshold the training recommended, on the dataset as it was then. An install writes it to the configuration file only when the interface has no fresh recommendation (nothing is held out). |
| `installed_threshold` | number, optional | Added by an install when the threshold it wrote differs from `recommended_threshold`: the one the Candidate screen recommended on the held-out set as it was at the install. A revert to the model restores this threshold, and `recommended_threshold` when the field is absent. |
| `recommended_on` | `real` \| `synthetic` | Which figures it was chosen on. It is `real` when the held-out real set has at least one positive and gave a recommendation, and `synthetic` otherwise. |
| `synthetic_recommended_threshold` | number | The threshold the synthetic figures alone recommend. |
| `real` | object | The real-set part, below. |

The `real` object says which recordings were trained on and which were held out (TS-6):

| Field | Type | Meaning |
|---|---|---|
| `trained` | list of file names | The positive and negative clips trained on. |
| `heldout` | list of file names | The positive and negative clips held out. |
| `excluded` | list of file names | Training-side recordings of phrases that sound the same as the wake phrase, left out of the training by default: neither trained on nor held out. |
| `ambient_trained` | list of `{file, start, end}` | The slice of each ambient clip trained on, in seconds. |
| `ambient_heldout` | list of `{file, start, end}` | The slice of each ambient clip held out, in seconds. |
| `counts` | object | `trained_positives`, `trained_negatives`, `excluded_negatives`, `heldout_positives`, `heldout_negatives`, `ambient_clips`, `ambient_trained_minutes`, `ambient_heldout_minutes`. |
| `manifest` | string | A hash of the manifest lines the run read. A changed dataset gives a new one, and a fresh training run. |
| `note` | string | Present only when there are no recordings for the phrase: `no real recordings: synthetic clips only`. |

When there are recordings, the exported model is scored on the held-out ones and `real` also carries (TS-7):

| Field | Type | Meaning |
|---|---|---|
| `heldout_positives`, `heldout_negatives` | whole numbers | How many held-out clips the figures rest on. |
| `minutes_ambient` | number | How many minutes of held-out ambient audio they rest on. |
| `sweep` | list of rows | One row per threshold: `threshold`, `detected` and `recall` (held-out positives), `false_accepts` and `fa_rate` (held-out negatives), `ambient_false_accepts`, and `ambient_fa_per_hour`, which is `null` below twelve minutes of held-out ambient. |
| `recommended_threshold` | number or `null` | The threshold recommended on the real figures. |
| `metrics_at_threshold` | row or `null` | The sweep row at that threshold. |
| `positive_peaks`, `negative_peaks` | object | The peak score of each held-out clip, by file name. |

The interface does not trust these stored figures for a comparison: the Candidate screen scores both models afresh on the dataset as it is now, and installs at the threshold that scoring recommends.

### Rule

A classic, non-AI matching and validation step applied to a transcript before any AI call. Its first form is the agent routing rule: one `[[routes]]` table in `config/autobot.toml`, loaded as `RouteConfig` in `src/autobot/config.py` and evaluated by `src/autobot/routing.py`. The wake phrase only wakes autobot; the face then tries each transcript the listener publishes for `10` seconds against the rules, beginning with the words after the wake phrase in the transcript that woke it. A rule matches when its `command` stands in the transcript among any other words, by the listener's containment rule, and the first rule in the file that matches routes the command to its `agent`. No command is equal to another, compared without regard to case. The Agent routing screen of the interface lists the rules, edits a rule's command and tries a typed sentence against them.

| Field | Type | Meaning |
|---|---|---|
| `command` | string, required | The word or words to listen for after the wake phrase. |
| `agent` | `echo`, required | The agent the command is routed to. The valid names are `ROUTE_AGENTS` in `src/autobot/config.py`; `echo` is the only one built. |

The general shape the intake asks for is wider and not yet defined. It is shared by the rules layer (which evaluates it) and the agent host (which receives what it routes). The intake says rules validate queries, decide which kind of AI call to feed, may answer locally with low latency, and accumulate into conversational pathways.

| Field | Type | Meaning |
|---|---|---|
| match | expression | What in the transcript the rule matches. Form not given. |
| outcome | one of: local response, route to agent | What happens when the rule matches. |
| target | reference | The agent or agent tool a routing rule hands the query to. |

### Agent definition

Not yet defined. Describes one persistent Gemini ADK agent the server hosts. Shared by the agent host and the rules layer.

| Field | Type | Meaning |
|---|---|---|
| name | text | The agent's name, such as the list-making agent of the owner's example. |
| wake phrases | list of wake phrase configuration | The phrases that reach this agent. |
| state location | local path | Where the agent's memory is persisted on the local machine (ADR 0002). |

How an ADK agent's model, instructions and tools are declared is not given by the intake.

### Agent memory

The persistent state an agent keeps between sessions, saved locally. Its shape is per agent. The first one built is the kitchen store, below: JSON document files under `data/kitchen/`, written atomically and journalled, behind the `KitchenStore` protocol. No other agent's memory is defined yet.

### Kitchen store collections

Defined in `src/autobot/kitchen/models.py` (the documents) and `src/autobot/kitchen/store.py` (the files), under `data/kitchen/` on the NUC, or the directory `AUTOBOT_KITCHEN_DIR` names. Git-ignored, never committed and never off the NUC (KS-1). Shared by the operations of `src/autobot/kitchen/operations.py`, the derived views and the command line; the kitchen skill and the kitchen pages will reach it only through the operations.

| File | Envelope | Holds |
|---|---|---|
| `household.json` | `{version, item}` | The one `Household`. |
| `people.json` | `{version, items}` | The `Person` list. |
| `ingredients.json` | `{version, items}` | The `Ingredient` list. |
| `recipes.json` | `{version, items}` | The `Recipe` list. |
| `pantry.json` | `{version, items}` | The `PantryItem` list. |
| `weeks/<start_date>.json` | `{version, item}` | One `Week`, named by its `start_date` as `YYYY-MM-DD`. `item` is `null` after the undo of the week's creation, and such a week is not listed. |
| `journal.jsonl` | none | The journal, one line per write. Not a collection: it is appended to and never rewritten. |

`version` is a whole number that starts at 1 and rises by one on every write of that file. A missing file reads as version 0 and empty. A write built from any other version than the file's refuses (KS-2). Every write is a temporary file in the same directory, then a rename (KS-3).

**`Household`** (KS-7)

| Field | Type | Meaning |
|---|---|---|
| `name` | string | The household's name. |
| `timezone` | string | An IANA zone name. Every "today" is computed in it. |
| `week_start` | `mon` … `sun` | The day a planning week starts on. |
| `produce_source` | string | A note on where produce is bought by hand. |
| `owner` | string | The `display_name` of the person the room session speaks for. |

**`Person`** (KS-8)

| Field | Type | Meaning |
|---|---|---|
| `display_name` | string | The person's name. Stands once, compared without regard to case, and is the `person` of their `[[devices]]` entries. |
| `restrictions` | list of string | Hard tags: medical triggers and allergies. |
| `dislikes`, `likes` | list of string | Soft tags. |
| `presence` | list of presence rule | Each has a `kind` and may carry a `note`: `away_range` with `from` and `until` dates, inclusive; `recurring` with `pattern = "alternate_weeks"` and an `anchor_date`; `default_home` with `home`, true or false. |

**`Ingredient`** (KS-9)

| Field | Type | Meaning |
|---|---|---|
| `canonical_name` | string | Stands once, compared without regard to case. |
| `aliases` | list of string | Other names it is called by. |
| `category` | `produce` \| `protein` \| `dairy` \| `pantry` \| `spice` \| `frozen` \| `bakery` \| `household` \| `other` | Where it sits on the shopping list. |
| `is_produce` | boolean | Whether it goes on the produce list. |

**`Recipe`** (KS-10)

| Field | Type | Meaning |
|---|---|---|
| `name` | string | Stands once, compared without regard to case. |
| `cuisine_tags` | list of string | Tags such as `mexican`, `grill`, `soup`. |
| `effort` | `quick` \| `normal` \| `project` | How much work it is. |
| `servings_base` | number | The servings the quantities are written for. |
| `ingredients` | list | Each `ingredient` (a canonical name), `qty`, `unit` and `optional`. |
| `steps` | list | Each `text`, with an optional `timer_seconds`. |
| `trigger_tags` | list of string | The tags checked against a person's `restrictions`. |
| `source` | `family` \| `experiment` | Where the recipe came from. |
| `ratings` | list | Each `person` (optional), `week` (a `start_date`), `thumbs` (`up` or `down`) and `at`. |

**`PantryItem`** (KS-11)

| Field | Type | Meaning |
|---|---|---|
| `ingredient` | string | A canonical name. |
| `tracking` | `level` \| `count` | How the item is tracked. |
| `target` | level or whole number | What the pantry should hold. |
| `observations` | list, newest last | Each `level` (`full`, `3/4`, `half`, `1/4`, `low` or `out`; a whole number for `count` tracking), `at`, `source` and `person`. |

No field says what is in the pantry now.

**`Week`** (KS-12)

| Field | Type | Meaning |
|---|---|---|
| `start_date` | date | A date on the household's `week_start` day. |
| `goals` | object | `cuisines_yes`, `cuisines_no`, `chips` (lists of tags), `effort_by_day` (`mon` … `sun` to an effort) and `notes`. |
| `overrides` | list | Attendance overrides: `person`, `date`, `home`. |
| `slots` | list of exactly seven | One per date of the week: `date`, `kind` (`cook`, `leftovers`, `eat_out`, `not_home`), `recipe` (required for `cook`, allowed for `leftovers`, absent otherwise), `servings`, `rationale` and `locked`. |
| `extra_items` | list | Additions to the shopping list: `text`, an optional `ingredient`, `category` (as an ingredient's, `other` by default) and `is_produce`. |
| `status` | `draft` \| `accepted` | Whether the week is frozen. |

Attendance, the shopping list and the pantry's status are computed from these on every call, in `src/autobot/kitchen/views.py`, and are stored nowhere (KS-13).

### Kitchen journal line

Defined in `src/autobot/kitchen/models.py` as `JournalLine`. One JSON object per line of `data/kitchen/journal.jsonl`, UTF-8, appended after the write's rename succeeds (KS-4). It is the audit trail, the pantry's history and what `undo` reads.

| Field | Type | Meaning |
|---|---|---|
| `at` | ISO 8601 string | When, with seconds and the UTC offset. |
| `source` | `voice` \| `web` \| `display` \| `agent` \| `import` | Who asked. |
| `person` | string | The person who asked; empty for an `import`. |
| `device` | string | The session the write was made in: `room`, or a device's MAC; empty for an `import`. |
| `operation` | object | `name`, the operation's name, and `args`, its arguments. |
| `collection` | object | `file`, the file the write changed; `version`, the version it left it at; and `key`, the document's name, ingredient or `start_date`, by which `undo` finds it again. |
| `replaced` | object, list or `null` | What the write replaced, as it was before; `null` when it made a new document. An `import` holds the collection's previous contents. |

An `undo` is journalled as `{"name": "undo", "args": {"line": n}}`, where `n` is the 1-based number of the line it reverted (KS-23).

### Document frontmatter

Defined in the YAML block at the top of every managed markdown file under `docs/` and at the repository root, except `AGENTS.md`. CR2 reads these fields to place each document on the board and to decide which actions it admits. The document types and their sections are configured in `.cr2/config.json`.

| Field | Type | Meaning |
|---|---|---|
| `type` | string | The document type, such as `brief`, `schema` or `spec`. It selects the sections the document must have. |
| `title` | string | The document's display title on the board. |
| `authority` | `prescriptive` \| `descriptive` \| `historical` | Which way a disagreement with the code is repaired. |
| `status` | string | The document's lifecycle state. |

## Open Questions

- In what format are rules and agent definitions stored on the local machine? Wake phrases are TOML in `config/autobot.toml`; whether rules and agent definitions join that file or get their own is not decided.
- How does a wake phrase's `target` name an agent or a rule set? It is a plain string today, and `ack` is its only value.
- What is the storage form of agent memory: files, a local database, or the ADK's own session storage pointed at local disk?
  Its first answer is the kitchen store: JSON document files under `data/kitchen/`, written atomically and journalled, behind the `KitchenStore` protocol (KS-1 to KS-5). Whether every later agent's memory takes the same form is still open.
- Does a session have a persisted shape of its own, or only the memory it leaves behind?
