# Clashvergence evaluation contract v1

The authoritative contract is [`evaluation/contract-v1.json`](evaluation/contract-v1.json). This document explains it; it does not add defaults or alter any denominator. A result is reconstructable from its materialized contract, Git commit, canonical config hash, declared seed, environment record, artifact manifest, and raw observations.

This harness evaluates mechanics, not histories. Clashvergence has no ground-truth timeline and v1 contains no accuracy metric, desirability score, historical-plausibility rubric, or narrative-quality judgment.

## Valid runs and publication

A run of record uses the committed contract unchanged and a clean Git working tree. The selected contract must be inside the repository, tracked at the producing `HEAD`, and byte-identical to that committed blob. The contract's `implementation_base_commit` is the frozen source-lineage baseline, and the producing `HEAD` must be that commit or a descendant. The materialized contract records that exact producing commit; the baseline is not misrepresented as the producing revision. It also records the contract SHA-256, canonical config SHA-256, seed, Python/runtime identity, relevant behavior environment, and SHA-256 plus byte count for every artifact. Diagnostic runs from a dirty tree or uncommitted measurement input are allowed only when explicitly requested and are never runs of record; their provenance mismatch is retained.

Identity is not checked only at startup. The harness revalidates immediately before launching a suite or its workers and again immediately before result and manifest serialization: it re-observes the same producing `HEAD`, requires a run-of-record tree still to be clean, and rereads the contract and every declared committed input to require exact equality with their producing-commit blobs. Dirty diagnostics instead require the original `HEAD`, dirty-tree fingerprint, and source bytes to remain unchanged. Any drift forces terminal status `invalid`; a requested `pass` or `complete` is retained only as an invalidated-status failure and is never published as the result status. For a live narrative run, the same fail-closed check runs before the pricing manifest is loaded and again immediately before every provider attempt. Thus a drift discovered during request preparation prevents the API call and bill.

Each run gets a new append-only directory under `reports/evaluation`; an existing run is never overwritten. Crashes, mismatches, invariant violations, provider errors, and missing provider usage are published as outcomes. They are not replaced with another seed, retried, averaged away, or used to widen a tolerance. A malformed identity, wrong hash, missing artifact, or incomplete audit journal makes the run invalid rather than passing or failing the simulation.

## Determinism

For every declared seed and configuration, three clean Python processes run under `PYTHONHASHSEED=11`, `22`, and `33`; a fourth execution stops at the declared split turn, serializes the world and pseudorandom-generator state, resumes in a new process, and completes. The declared artifacts must all exist and must be byte-identical. The result is pass or fail per `(config, seed)`. There is no tolerance: the first differing byte is a defect locator.

JSON comparison uses canonical UTF-8 with sorted keys, compact separators, finite numbers, and one LF terminator. Text uses UTF-8 and LF endings. The manifest reports every digest and, on failure, the artifact and first differing byte offset.

## Conservation invariants

The auditor takes an independent opening and closing snapshot around every turn and reconciles it to a typed, append-only posting journal. A mutation omitted from the journal produces a nonzero residual. Population and territory are exact integers/categorical identities. Resource and currency quantities are quantized to the contract's integer milliunits before posting; no epsilon is permitted and a rounding change must be an explicit `quantization` posting. Cause names and their permitted signs are frozen: a correctly balanced posting with a backwards source/sink sign is still a violation.

### Population

For every region and turn:

`closing = opening + external arrivals + demographic net - combat losses - shock losses - unrest/crisis losses - secession losses + migration in - migration out + expansion transfer in - expansion transfer out`.

Migration and expansion are paired transfers and cancel in the world account. Ownership changes transfer the entire region population between faction-control accounts but never change the world total. Population must be a nonnegative integer. When ethnicity or religion maps are nonempty, their values must be nonnegative integers and sum exactly to the region population; empty maps are valid for unowned regions.

### Territory

The initialized region-ID set, region count, and topology hash never change. At every boundary, each region has exactly one owner: an extant faction or the explicit `UNOWNED` account, and `total regions = unowned + sum(faction owned)`. Each owner change is a paired one-region debit/credit for the same ID. The independent boundary diff catches direct writes that bypass an ownership helper.

### Resources

Resource types are reconciled independently; heterogeneous values are never added into a single “resources” total. `region.resources`, access, effective output, trade value, and other derived flows are deliberately not treated as inventory.

- Seeded fixed endowments, wild endowments, and suitability are immutable after initialization. Established capacity closes exactly from growth, diffusion, development, decay, and explicit quantization postings, and must remain between zero and suitability.
- Local food follows `closing stored = opening stored + produced - satisfied consumption - spoilage - overflow - capacity clip - abandonment discard` for each region.
- Each faction stockpile for grain, copper, iron, salt, provisions, and weapons follows `closing = opening + fill - draw - spoilage - capacity clip - military consumption`.
- Every recorded resource trade has one exporter debit and one importer credit with the same transaction ID, resource type, and exact milliunit amount.
- Treasury is a separate currency ledger across every extant faction and nested subfaction stored balance: `closing = opening + income + minted grants + refunds - costs - penalties - maintenance + transfer in - transfer out - retirement sink`. Grants and sinks explicitly cross the system boundary because v1 has no stored escrow or system-balance object. Every monetary transfer pairs by ID.

A violation is one unique `(seed, turn, invariant, account, resource type, region)` occurrence. Results preserve its phase, faction, opening value, all postings, closing value, and exact residual. The only rate is `1,000 × occurrences / completed audited turns`; both numerator and denominator are printed. The frozen suite declares 10,000 scheduled audited turns (two configurations × five seeds × 1,000 turns), while a crash uses the smaller, explicitly reported completed-turn denominator.

## Performance

Timing reports every repetition and the median for each cell. Elapsed wall time is the sum of intervals read with `perf_counter_ns` immediately before and after each successfully completed normal turn. The failed-turn interval, setup, declared warmup, and between-turn active-faction observation are excluded. Turns per second is exactly `measured successful turns / summed elapsed wall seconds`. Map scaling holds factions at four and uses 24, 48, and 96 regions. Faction scaling holds the map at 96 regions and uses 2, 4, 8, and 16 factions. There are five repetitions of 250 measured turns per cell.

For each adjacent doubling, the runtime ratio is `median doubled-input runtime / median previous-input runtime`. All ratios at or below 2.0 are labeled `linear-or-better`; any ratio above 2.0 is `worse-than-linear`; a failed or missing cell is `uncomputable`. These are descriptive classifications, not quality thresholds. V1 intentionally has no runtime or memory acceptance ceiling.

Memory is measured in three fresh processes over 1,000 turns. At turn zero, the process performs two garbage collections without advancing the simulation. The RSS sample after the first collection is a diagnostic included only in the observed peak. `baseline_rss_bytes` is the post-stabilization-GC sample taken immediately after the second collection and before the first normal turn. RSS is then sampled immediately after every completed turn; retained-RSS checkpoints are taken before and after garbage collection every ten turns. Observed peak RSS is the maximum over every published `rss_samples` row, including both turn-zero rows and post-GC checkpoint rows. The report includes every process plus the median (and observed denominator) for peak RSS bytes, peak traced Python allocation bytes, and post-warmup retained-RSS growth as a Theil–Sen slope in bytes per turn. Raw samples remain in the artifact; report serialization is outside the measured process boundary.

## Narrative API accounting

The measured generator is only the end-of-run interpretive narrative (`interpretive_narrative.txt`). The local chronicle is a determinism artifact, not a billed API generation. Public-demo focal history, optional AI faction naming, and embeddings are excluded unless a later frozen profile names them explicitly.

Each declared case permits exactly one provider attempt: application retries and SDK retries are both zero, with a 180-second timeout. A live run is blocked before calling unless its exact model has a frozen USD pricing entry and the owner has set a non-null spend authorization. The record uses provider-reported input, cached-input, output, reasoning, and total tokens; unavailable categories are `null`, never estimated. Dollar cost is calculated with decimal arithmetic from the frozen pricing manifest and its hash is recorded. Wall time spans immediately before provider-adapter invocation through complete response receipt or terminal error, including SDK setup performed inside that adapter; end-to-end time additionally includes output persistence. Provider failures and missing usage are retained.

The checked-in pricing file is deliberately an inert owner-input template. A model row uses decimal strings named `uncached_input_usd_per_million_tokens`, `cached_input_usd_per_million_tokens`, and `output_usd_per_million_tokens`; a frozen file also declares its effective time, HTTPS provenance, and `authorized_spend_usd`. A narrative run binds that file as a declared committed input. Live billing is permitted only for a run of record, so a dirty tree, external pricing file, untracked file, or byte mismatch blocks before provider invocation. That authorization is reconciled against cumulative provider-reported cost. Unknown accounting stops all later calls. Because providers report billable usage after a response, the authorization is not represented as a provider-enforced hard cap: one call can cross it, and that crossing is published rather than hidden.

## Explicitly out of scope

V1 deliberately does not attempt:

- seed-sensitivity analysis;
- calibration toward authored historical outcomes;
- any judgment of narrative quality;
- accuracy metrics, run-quality scores, or historical-plausibility rubrics.

Those omissions are boundaries of this evaluation, not missing work.
