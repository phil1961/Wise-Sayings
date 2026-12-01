# PROMPT.md: start here (Wise-Sayings, the Sayings Compendium Engine)

For an AI agent opening a session in this folder. `D:\Projects\PROMPT.md` sent you here; its
rules (scope, secrets, live services, git, ports, comms) apply and are not repeated. This file
is an index: it says what the project is, what must not be broken, and which document answers
which question. Verified 2026-11-30 against commit `5699b97`. Cold-reader test: run 2026-11-30 (six tasks; the
gaps it found are fixed here and in `README.md`).

## Identity card

| | |
|---|---|
| What it is | An offline compendium of documented sayings (apophthegms, aphorisms, maxims, proverbs, epigrams) used as a decision aid: describe a situation, get the most relevant sayings, what each makes you see, and the ones that pull against each other. It also lays sayings out on a sphere, by tags or by meaning, as a self-contained HTML page |
| Stack | Python standard library only (3.9+; run here on the system Python 3.13), one SQLite database. No packages, no server, no port |
| Front door | Command line only: `python sayings.py ...` (`compendium/cli.py`, 14 commands; `sphere` and `review` have subcommands) |
| AI calls | Through `claude_watcher` (`compendium/watcher.py`, caller `wise-sayings`): `consult --smart`, the sphere's meaning scores, the axis ratings. Everything else is offline |
| Repository | `https://github.com/phil1961/Wise-Sayings` (private), branch `master`, used through git only (so no File Version headers) |
| Database | `sayings.db`, **committed**. Schema version 5 (`PRAGMA user_version`); migrations run on every command |
| Collection | 151 sayings, all accepted; 30 counter-pairs; 39 tags (`tags.txt`); 6 meaning axes (`axes.txt`) |
| Paid-for cache | In `sayings.db`: 11,325 pair scores (every pair of the 151, model `claude-opus-5-5`) and 906 axis ratings (151 x 6) |
| Generated pages | `export\` (git-ignored): `sphere-<run>.html`, `compare-<id>.html` and `.md`, a local index and page list |
| Published pages | `https://www.toughguycomputing.com/demos/sayings-index.html`. Files are copies in `D:\AWS3\websites\toughguycomputing_net\www\demos`, named `sayings-<file>`. Static, no IIS application or pool of its own |
| Tests | `python -m unittest discover tests`: 68 tests (3 skipped unless the `anthropic` package is installed), about 20 seconds, offline, on a temporary database |
| Comms name | None registered |

## What must not be broken

1. **`sayings.db` holds what costs watcher calls to redo.** Do not delete, recreate or
   overwrite it. The full pair cache alone was 114 calls, over half of one day's shared
   allowance. Look at it read-only (`file:sayings.db?mode=ro`).
2. **Some commands write to that committed file.** `sphere run`, `sphere compare`, `sphere
   score`, `sphere rate-axes`, `consult --sphere`, `import`, `add`, `edit`, `set-status`, `settings
   KEY VALUE` and `review apply` change `sayings.db`, so `git status` shows it modified
   afterwards. That is a real change (a saved run, new scores), not noise: tell Phil, and do
   not `git checkout` it away without asking. `search`, `show`, `stats`, `tags`, `consult`
   (without `--sphere`), `sphere list`, `sphere render`, `export` and `dedupe` only read it
   ("Verified, and not" says which of these were checked by hash).
   To experiment, work on a copy: `--db <copy>`.
3. **Calls spend Phil's shared daily watcher allowance** (200 a day for all apps, one at a
   time). A cached pair or rating is free; a new or edited saying, an edited axis, or a
   different `SAYINGS_MODEL` is not. A run over 10 calls asks for `--yes` and is refused if it
   would leave other apps fewer than 50. Do not pass `--yes` without Phil's word, and tell him
   how many calls a piece of work spent. `SAYINGS_TRANSPORT=api` (billed per token) is not
   used unless he says so.
4. **Editing a saying's text or lens changes its fingerprint** (`fingerprint()` in
   `compendium/meaning.py`: text and lens, nothing else), which drops its cached pairs (150 of
   them) and its 6 axis ratings: 3 calls to redo for one saying. Variants, attribution,
   `documented_in`, tags and impact are not in the fingerprint and cost nothing to change.
   Editing a line of `axes.txt` re-rates that axis for every saying. Say what a change will
   cost before making it ("What a change costs" below).
5. **Correct a saying with `edit`, never by hand.** `python sayings.py edit ID --field ...`
   keeps the id, status and counter links and validates as an import does. A change to text
   or lens prints its cost and is made only with `--yes`: that `--yes` is Phil's word, like
   the one in rule 3. Do not `UPDATE` the database directly, and do not delete and re-add a
   saying (its id changes and its counter links and saved runs break).
6. **No fabrication.** A saying is imported only with `documented_in` naming where it is
   recorded, and attribution confidence is tracked apart from existence (README, "The
   no-fabrication rule"). Never add a saying from memory without a source Phil can check, and
   never relax `compendium/records.py`'s validation to get a batch in.
7. **`.env` holds `WATCHER_TOKEN`.** Git-ignored. Do not read, print or commit it; ask Phil
   whether a setting is present.
8. **Tests must never reach the real watcher.** `tests/test_compendium.py` points the client
   at an env file that does not exist and mocks the network; keep that when adding tests.
9. **Publishing touches a folder shared with other projects' demos.** Copy only this
   project's files, as `sayings-<file>`, then run `python tools/build_demos_index.py`. Never
   change or remove a file there that does not start with `sayings-`. `/demos/move` in that
   folder is another project.
10. **`compendium/vendor/three-r128.min.js` and the lattice numbering in
   `compendium/geodesic.py` come from Network Meaning** (`D:\Projects\network-meaning`, read
   only). Do not edit the vendored file. Saved runs store lattice vertex numbers, so
   renumbering the lattice makes old runs draw wrongly.

## Reading order

1. This file.
2. `README.md`: every command with examples, how consult and both sphere stages work, the
   viewer's controls, the schema versions, the file layout. It is kept current and is the
   best single map.
3. Then only what the task needs, from the table below.

## Where to look for X

| Question | Look in |
|---|---|
| A command's arguments | `python sayings.py <command> -h`; definitions in `build_parser()` in `compendium/cli.py` |
| What a valid saying is; import, search, dedupe, status | `compendium/records.py`; README "Import format" |
| Correcting a saying | README "Correcting a saying"; `plan_edit()` and `apply_edit()` in `compendium/records.py`, `cmd_edit()` in `compendium/cli.py` |
| Why the tool is shaped this way; forms, fields, the workflow | `docs/design-spec.md` |
| Tables and migrations; how `tags.txt` is synced in | `compendium/db.py` (`MIGRATIONS`); README "Database schema versions" |
| How consult ranks (tag weights, aliases, impact) | `compendium/consult.py`; README "How consult works". The tuning knob is aliases in `tags.txt` |
| Why a situation's word did not match a tag | `_stem()` in `compendium/consult.py`: it strips a suffix only when at least four letters remain, so "negotiating" reaches "negotiate" but "lying" does not reach "lie". Add the missing word as an alias in `tags.txt` (re-read on every command) and check with a plain `consult`, which is offline and writes nothing |
| `--smart` matching, a custom matcher | `compendium/llm_matcher.py`; `SAYINGS_MATCHER=module:function` |
| The watcher client: settings, retries, the daily limit, `/usage` | `compendium/watcher.py`; then `D:\Projects\claude_watcher\README.md` for the service |
| The layout: forces, restarts, triangulation, snapping, the situation in the centre | `compendium/sphere.py`; `docs/sphere-layout-spec.md` |
| Meaning scores, the cache, the words fallback, the comparison report | `compendium/meaning.py` (`SCORERS`, 100 pairs a call) |
| Meaning axes: the file, pole directions, ratings | `compendium/axes.py` (25 sayings a call), `axes.txt`. A seventh axis is refused when the file is loaded (`MAX_AXES`, `load()`): the poles are the icosahedron's six corner pairs, so more would need a new pole layout, not a bigger number |
| The geodesic lattice (1,002 points) | `compendium/geodesic.py` |
| The page: globe, controls panel, presets, keys, hover popups, Pages menu | `compendium/sphere_template.html` (one file: HTML, CSS and script); filled in by `compendium/render.py` |
| What a page opens with (opacity, which rows are on) | The defaults of the `look` object in `compendium/sphere_template.html` (search `lastSeeThrough`) and the Default preset beside the other presets. README "Defaults" and its "Presets" line both repeat the figures: change all together |
| The index page and the Pages-menu list | `compendium/pages.py` (local `export\`), `tools/build_demos_index.py` (published) |
| Markdown review round-trip | `compendium/review.py`; `review.md` is the last export, tracked |
| Full export and stats | `compendium/report.py` |
| The seed batches the collection came from | `seed/*.json` (five files) |
| Saved runs and what they sampled | `python sayings.py sphere list` (7 runs as of 2026-11-30) |
| Publishing pages | README "Published pages"; rule 9 above |
| Working with other agents | `D:\Projects\agent-comms\COMMS.md` |

## What a change costs

Watcher calls, worked out from the constants in the code (100 pairs a call in
`compendium/meaning.py`, 25 sayings a call in `compendium/axes.py`). Each count is rounded up.

| Change | Calls |
|---|---|
| Edit one saying's text or lens (n sayings in all) | (n - 1) / 100 for its pairs, plus 1 for its axes: 3 at 151 |
| Add k sayings to n | (k x n + k(k - 1) / 2) / 100 for pairs, plus k / 25 for axes. 30 added to 151: 4,965 pairs, 50 calls, plus 2 |
| Edit or add one axis | n / 25: 7 at 151 |
| A different `SAYINGS_MODEL` | Everything again: the cache is keyed by model |

`sphere score --all` and `sphere rate-axes --all` bring the caches up to date and score only
what is missing. Anything over 10 calls needs `--yes` (Phil's word, rule 3) and room in the
day's allowance, so a large import is scored in stages.

## How to work here

- **Check a change:** `python -m unittest discover tests`. One test file,
  `tests/test_compendium.py`; it prints layout chatter, so read the last lines (`Ran 68
  tests`, `OK`).
- **Page changes** are made in `compendium/sphere_template.html`, then a page is redrawn from
  a saved run with `python sayings.py sphere render <run> --open`. That reads the run and
  writes only into `export\`, and spends no calls. Open the page and look before telling Phil
  it works; say whether you clicked through or only read the code.
- **Already-published pages do not pick up a template change.** They are copies. Redraw,
  copy to the demos folder as `sayings-<file>`, rebuild the index, and remind Phil to hard
  refresh (Ctrl+Shift+R). Publish only on his word. Viewer settings live in the visitor's
  browser storage, so a changed default may not show for someone who has used the controls.
- **Where files go:** generated files default to this folder (`export\`, `review.md`)
  whatever the current directory; a path given on the command line is used as given.
- **If a published page is turned away to `/firewall/` or times out,** that is the
  iis-firewall (`D:\Projects\PROMPT.md`), not this project. As checked 2026-11-30 the main
  site and `/demos` were open and only `/demos/move` was protected.

## Verified, and not

Verified 2026-11-30 by reading or running: the identity card (remote, tracked files,
`.gitignore`, schema version, row counts read from the database read-only, the port registry
having no entry, the published index answering 200 from this server, the seven sphere pages
and two comparison pages in `export\` being byte-identical to their published copies), the
test count and time, the command list, the setting names in code, which read commands leave
`sayings.db` unchanged (`stats`, `sphere list`, `sphere render`, `export` and the test run,
by the file's hash before and after).

Taken from `README.md`, not re-checked line by line: the description of the layout forces,
the viewer's controls and presets, the per-run quality figures, and that 114 calls built the
pair cache.

Not checked: the contents of `.env`; that the watcher currently accepts this project's token;
the write commands in rule 2 (listed from `compendium/cli.py`, not run); the call counts in
"What a change costs" (arithmetic from the constants, not measured); `search`, `show`,
`tags`, plain `consult` and `dedupe` leaving the database unchanged (expected, not hashed).

Looked off:

- `bash.exe.stackdump` sits in the project root: a crash dump from a shell, git-ignored
  (`*.stackdump`), not part of the project. Left as found.

## Drift check

`git log --oneline 5699b97..HEAD -- compendium sayings.py tools tests tags.txt axes.txt sayings.db`

No output: the code and data are as this file describes. Output: read those commits, then
correct the identity card (counts, schema version, tests) and any row above they make false.

## Keeping this file current

- When a change makes a statement here false, fix it in the same piece of work. `README.md`
  is the detailed description and is updated first; this file only points.
- A new trap goes under "What must not be broken" only if a new session must know it before
  touching anything.
- This file describes how things are. History is in `git log`.
