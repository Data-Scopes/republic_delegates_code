# Republic delegates: build and review code

Code that builds the attendance releases of the delegates to the States General of the Dutch Republic
(1705–1795, and the 1610–1630 track), and the tools used to review them. The data itself is published on
Zenodo: [10.5281/zenodo.25599630](https://doi.org/10.5281/zenodo.25599630) (release 1.0, 2026-12-23; code at tag `v20261223`).
Release 1.1.0 (2026-12-29): [10.5281/zenodo.25761002](https://doi.org/10.5281/zenodo.25761002); code at tag `v1.1.0`.

**Versions.** From 1.1.0 on the dataset has one semantic version, MAJOR.MINOR.PATCH, the step set by what happens
to identifiers: MAJOR when an id changes meaning (a G number names another man) or a field is renamed, removed
or retyped; MINOR for corrections and additions that keep every id's meaning (relinked rows, new G numbers, G
numbers retired with a successor in `retired_g_numbers.json`, merges); PATCH when no row changes its man. Release
1.0 is 1.0.0. Code tags carry the same version.

This repository holds code and documentation only. The release files (attendance and delegate JSON, G
numbers, correction logs) are on Zenodo; the release notes there describe what each release changed.

## What the code does (1705–1795)

`scripts/build_1705_1795_from_source.py` runs the whole chain and records checksums of inputs, code and
outputs (`build_provenance.json` in the release):

| step | what | script |
|---|---|---|
| bake | apply the correction layers to the attendance occurrences | the Delegate QA worksheet's `bake_headless.py` (not here) |
| rebuild | the same steps written independently, with a per-row trace | `rebuild_bake_1705_1795.py` |
| compare | bake and rebuild must agree on every row | `build_1705_1795_from_source.py` |
| release | G numbers, one row per person and day, presidents, splits, person fields → JSON | `build_release_1705_1795_rc6.py` |

See `docs/BUILD_FROM_SOURCE_1705_1795.md` for the steps and for what was wrong in the earlier path.

## Review tools

Rows linked to a person who cannot have sat (a child, someone dead) were reviewed against the RAA
(Repertorium van ambtsdragers en ambtenaren):

- `remaining_problems_1705_1795.py`, `review_rest_1705_1795.py`: the problem rows, grouped by person, form and
  period, and the review sheet whose verdicts go into the correction file;
- `decide_view_1705_1795.py`: a colour-coded Excel view (life and SG terms per year) for deciding a group;
- `rule_choice_1705_1795.py`: the rules (lordship, only SG term, nearby rows, appointment, categories, mangled
  surnames, most plausible);
- `add_raa_evidence.py`: RAA persons, SG terms (capped, bridged, carried on by attendance), name matching;
- `split_view_1705_1795.py`: rows whose written form holds two delegates run together;
- `family_rule_1705_1795.py`, `lookup_family_1705_1795.py`: a family's rows around a date, and moving rows of a
  family name to the member in the SG that day.

The 1610–1630 track has its own build and check scripts (`build_*_1610_1630.py`, `check_join_1610_1630.py`).

## Running

The scripts declare their dependencies inline (PEP 723); run them with [uv](https://docs.astral.sh/uv/):

    uv run scripts/build_1705_1795_from_source.py --ws <worksheet> --date YYYYMMDD

**Inputs not included.** The build reads the Delegate QA worksheet (the attendance occurrences as parquet, the
correction files and the bake code) and an extract of the RAA. These are not public, so the build cannot be
rerun from this repository alone. Inputs outside the repository are named in `scripts/local_paths.py` (e.g.
`worksheet`, `raa_extab`, `raa_abbrd`); each is found through the environment variable `REPUBLIC_<NAME>`, else
`local_paths.toml` at the repository root (copy `local_paths.example.toml`; not tracked), else `inputs/<name>` in
the repository. Many scripts also take the paths as options. In the docs, `<worksheet>` and the like stand for
these inputs. The code documents exactly how each release was made; the checksums in
`build_provenance.json` tie a release to a commit of the working repository this code was exported from: release
2026-12-23 names commit `495b567` (builder unchanged since `9cec3c4`), which this repository's tag `v20261223` contains. Release 1.1.0 names commit `5db6400`, whose build
and release scripts this repository's tag `v1.1.0` contains.

## Tests

    uv run --with pytest --with pandas --with pyarrow --with tabulate --with openpyxl pytest tests/

The tests use small fixtures and run without the inputs.

## AI assistance

Code, documentation and parts of the review were developed with the help of AI assistants (large language
models, among them Claude by Anthropic). All editorial decisions were made and checked by the editor.

## Licence

The code is licensed under the European Union Public Licence v. 1.2 (EUPL-1.2); see `LICENSE`. The data
(Zenodo: release 1.0 [10.5281/zenodo.25599630](https://doi.org/10.5281/zenodo.25599630), release 1.1.0
[10.5281/zenodo.25761002](https://doi.org/10.5281/zenodo.25761002)) is licensed under CC BY 4.0.
