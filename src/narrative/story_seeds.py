"""Plain language:
    Identify stories grounded in the simulated record.

Technical role:
    Select linked actors, regions and events to enrich the summary used for retrieval.
"""

from collections import defaultdict

from src.narrative.narrator import enrich_summary_with_narrator_origin_context


def _row_involves_actor(row: dict, actor: str | None) -> bool:
    if not actor:
        return False
    return actor in {
        row.get("actor"),
        row.get("actor_narrative"),
        row.get("counterpart"),
        row.get("counterpart_narrative"),
    }


def _row_region(row: dict) -> str | None:
    return row.get("region_display_name") or row.get("region") or row.get("region_reference")


def _format_seed_event(row: dict) -> dict:
    return {
        "year_label": row.get("year_label"),
        "type": row.get("type"),
        "actors": [
            value
            for value in [
                row.get("actor_narrative") or row.get("actor"),
                row.get("counterpart_narrative") or row.get("counterpart"),
            ]
            if value
        ],
        "region": _row_region(row),
        "brief": row.get("brief"),
    }


def _append_story_seed(seeds: list[dict], seen_titles: set[str], seed: dict) -> None:
    title = str(seed.get("title", "")).strip()
    if not title or title in seen_titles:
        return
    seed.setdefault(
        "prose_instruction",
        "Treat this as an interpretive episode. Use the events as evidence, then invent only small human-scale connective tissue that does not contradict the data.",
    )
    seed.setdefault(
        "avoid",
        "Do not mention raw treasury totals, raw region counts, score, rank, or other game-mechanical measures.",
    )
    seen_titles.add(title)
    seeds.append(seed)


def _build_story_seed_digest_from_summary(summary: dict, *, limit: int = 8) -> list[dict]:
    seeds: list[dict] = []
    seen_titles: set[str] = set()
    events = list(summary.get("centerpiece_episodes", [])) + list(summary.get("key_event_digest", []))
    events = [row for row in events if isinstance(row, dict)]
    events.sort(key=lambda row: int(row.get("turn") or 10**9))

    narrator_context = summary.get("narrator_origin_context") or {}
    if narrator_context:
        early_events = narrator_context.get("early_boueni_events") or []
        _append_story_seed(
            seeds,
            seen_titles,
            {
                "seed_type": "ancestral_loss",
                "title": "The Boueni opening wound",
                "interpretive_frame": (
                    "Begin with inherited Boueni first-arrival memory in the old homeland, then make the Year 11 Riesov break feel like a family catastrophe remembered through ships, songs, and lost ritual authority."
                ),
                "anchoring_events": early_events[:3],
                "scene_material": [
                    narrator_context.get("ancestral_homeland"),
                    narrator_context.get("ancestral_religion"),
                    "family songs",
                    "a homeland whose name outlived Boueni rule",
                ],
            },
        )

    martial_rows = [
        row
        for row in events
        if row.get("type") in {"attack", "war_declared", "war_peace", "expand"}
    ]
    fracture_rows = [
        row
        for row in events
        if row.get("type") in {"unrest_secession", "rebel_independence", "succession_crisis", "diplomacy_rivalry", "religious_reform"}
    ]
    for martial in martial_rows:
        actor = martial.get("actor_narrative") or martial.get("actor")
        region = _row_region(martial)
        martial_turn = int(martial.get("turn") or 0)
        later_rows = [
            row
            for row in fracture_rows
            if int(row.get("turn") or 0) >= martial_turn
            and (
                _row_involves_actor(row, actor)
                or (region and _row_region(row) == region)
            )
        ]
        if not later_rows:
            continue
        later = later_rows[0]
        _append_story_seed(
            seeds,
            seen_titles,
            {
                "seed_type": "ambition_backfire",
                "title": f"{actor} wins ground and inherits anger",
                "interpretive_frame": (
                    "Narrate the first event as ambition or hard necessity, then let the later unrest, rivalry, succession strain, or cult reform show the cost of forcing new people into obedience."
                ),
                "anchoring_events": [_format_seed_event(martial), _format_seed_event(later)],
                "scene_material": [
                    region,
                    "new tolls",
                    "unpaid garrisons",
                    "local elders weighing obedience against revolt",
                ],
            },
        )
        if len(seeds) >= limit:
            return seeds[:limit]

    factions = [row for row in summary.get("factions", []) if isinstance(row, dict)]
    strained_realms = [
        row
        for row in factions
        if int(row.get("regions") or 0) >= 5 and int(row.get("treasury") or 0) < 0
    ]
    strained_realms.sort(key=lambda row: (int(row.get("regions") or 0), -int(row.get("treasury") or 0)), reverse=True)
    for realm in strained_realms[:3]:
        _append_story_seed(
            seeds,
            seen_titles,
            {
                "seed_type": "overextended_realm",
                "title": f"{realm.get('display_name')} becomes too broad for its counting-houses",
                "interpretive_frame": (
                    "Use the realm's large territorial reach and poor finances as evidence of overextension. Show roads, garrisons, tax collectors, and winter stores failing before you mention abstract decline."
                ),
                "anchoring_events": [
                    row
                    for row in [_format_seed_event(event) for event in events if _row_involves_actor(event, realm.get("display_name"))]
                    if row.get("brief")
                ][:3],
                "scene_material": [
                    realm.get("homeland_region"),
                    realm.get("official_religion"),
                    realm.get("government"),
                    "thin garrisons",
                    "empty storehouses",
                    "roads that cost more than they returned",
                ],
            },
        )
        if len(seeds) >= limit:
            return seeds[:limit]

    religion_digest = summary.get("religion_digest") or {}
    reform_rows = [
        row
        for row in religion_digest.get("reforms", [])
        if isinstance(row, dict)
    ]
    by_faction: dict[str, list[dict]] = defaultdict(list)
    for row in reform_rows:
        faction = row.get("faction")
        if faction:
            by_faction[str(faction)].append(row)
    for faction, rows in sorted(by_faction.items(), key=lambda item: (-len(item[1]), item[0]))[:2]:
        if len(rows) < 2:
            continue
        _append_story_seed(
            seeds,
            seen_titles,
            {
                "seed_type": "sacred_legitimacy",
                "title": f"{faction} searches for a rite that will hold obedience",
                "interpretive_frame": (
                    "Treat repeated religious reform as a political and spiritual negotiation. Show priests, household gods, old carvings, and new oaths rather than listing reform names mechanically."
                ),
                "anchoring_events": rows[:5],
                "scene_material": ["shrine reform", "old gods renamed", "clergy bargaining with rulers"],
            },
        )
        if len(seeds) >= limit:
            return seeds[:limit]

    for lineage in summary.get("successor_lineages", [])[:5]:
        if not isinstance(lineage, dict) or not lineage.get("descendants"):
            continue
        parent = lineage.get("parent")
        descendants = lineage.get("descendants", [])
        _append_story_seed(
            seeds,
            seen_titles,
            {
                "seed_type": "house_splintering",
                "title": f"{parent} survives through disobedient descendants",
                "interpretive_frame": (
                    "Make the lineage feel genealogical and emotional: daughter realms, renamed peoples, old rites carried into new courts, and parent houses losing control of their own memory."
                ),
                "anchoring_events": descendants[:4],
                "scene_material": ["family quarrel made territorial", "borrowed rites", "new banners using old names"],
            },
        )
        if len(seeds) >= limit:
            return seeds[:limit]

    return seeds[:limit]


def enrich_summary_for_narrative_rag(summary: dict) -> dict:
    enriched = enrich_summary_with_narrator_origin_context(summary)
    if enriched.get("story_seed_digest"):
        return enriched
    story_seeds = _build_story_seed_digest_from_summary(enriched)
    if not story_seeds:
        return enriched
    if enriched is summary:
        enriched = dict(summary)
    enriched["story_seed_digest"] = story_seeds
    return enriched
