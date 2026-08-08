# Graph Report - .  (2026-08-07)

## Corpus Check
- 135 files · ~275,173 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 2399 nodes · 9212 edges · 94 communities (88 shown, 6 thin omitted)
- Extraction: 97% EXTRACTED · 3% INFERRED · 0% AMBIGUOUS · INFERRED: 279 edges (avg confidence: 0.69)
- Token cost: 328,201 input · 0 output

## Community Hubs (Navigation)
- World State & Civilization Cycle
- Diplomacy & Relationships
- Resource Economy & Trade Routes
- Region Resources & Development
- Agent Action Selection
- World Creation & Heartland Integration
- Internal Politics & Elite Blocs
- CLI Entry Points & Game Server
- Rebellion & Language Contact
- Chronicle Narrative Generation
- Player Actions
- Nomadic Social Forms
- Procedural Map Generation
- AI Action Scoring
- AI Interpretive Summaries
- Shocks & Disasters
- Faction Naming & Proto-Languages
- Narrative RAG Retrieval
- Climate Classification
- Player View Snapshots
- Urban Specialization
- Ethnicity & Region Integration
- Faction Naming Tests
- Dynastic Succession
- Military Institutions
- Balance Dashboard Diagnostics
- Polity Naming & Faction Arrivals
- Faction Doctrine & Terrain Affinity
- Calendar & Date Formatting
- Map Rendering & SVG Layout
- Administration & Maritime Movement
- Chronicle & Narrator Design Docs
- Session Persistence
- Subfaction Spawning
- Population Scaling Design
- Azhora Calibration Experiment
- Comparison Experiments
- Simulation UI View Model
- Technology Diffusion
- Core Data Models
- Region Naming Layers
- Debug Playback & GIF Rendering
- Faction Visibility & Exploration
- Turn Loop Orchestration
- Atlas Viewer Map Image
- Dual-Track Action Design
- World Serialization
- Population Dynamics
- Economy Deepening Design
- Hex Terrain Noise Rendering
- Live Lore HTML Output
- Seasonal Terrain Effects
- Experiment Batch Runner
- Static Map Definitions
- Territorial Cohesion Design
- Project Overview & Release
- Civilization Cycle Theory
- Resource Production Chain Phases
- Language Drift & Name Uniqueness
- Religion & Legitimacy
- Atlas Map Reference Image
- Unrest & Region Transfer
- Maritime Expansion Tests
- HTTP Game Server Handler
- AI Narrative Generation CLI
- Event Log Rankings
- Doctrine & HTML View Tests
- Balance Dashboard Tests
- Event Replay Scoring
- Opening Phase Analysis
- Claude Simulation UI Variant
- Region Naming Tests
- Event Importance Scoring
- Governance Modifiers
- Faction Standings
- Expansion Event Analysis
- Azhora Live Run Automation
- Region Climate State
- Technology Diffusion Tests
- Pressure Diagnostics Design
- Opening Replay State
- Faction Configuration
- Balance Report Comparison
- World Config Translation
- Main CLI Tests
- Style Corpus Fetching
- RAG Index Design
- Doctrine State Accessors
- Key Event Selection
- Testing Philosophy
- Religious Vitality Field

## God Nodes (most connected - your core abstractions)
1. `WorldState` - 538 edges
2. `Region` - 387 edges
3. `Faction` - 284 edges
4. `create_world()` - 213 edges
5. `Event` - 113 edges
6. `update_faction_resource_economy()` - 101 edges
7. `HeartlandSystemTests` - 86 edges
8. `get_region_core_status()` - 73 edges
9. `seed_region_resource_profile()` - 72 edges
10. `get_attack_target_score_components()` - 71 edges

## Surprising Connections (you probably didn't know these)
- `_apply_phase_effects` --semantically_similar_to--> `apply_isolation_unrest`  [INFERRED] [semantically similar]
  CIVILIZATION_CYCLE_PLAN.md → TERRITORIAL_COHESION_PLAN.md
- `Identity-Driven AI Priorities` --semantically_similar_to--> `get_bloc_action_biases`  [INFERRED] [semantically similar]
  ECONOMY_DEEPENING_PLAN_2.md → archive/implemented/DUAL_TRACK_ACTIONS_PLAN.md
- `POPULATION_GROWTH_MAX Clamp` --semantically_similar_to--> `Pre-Industrial Exponential Growth Calibration`  [INFERRED] [semantically similar]
  POPULATION_BUGS_PLAN.md → POPULATION_SCALING_PLAN.md
- `Phase 3: Political and Legitimacy Deepening` --conceptually_related_to--> `Territorial Cohesion Plan`  [INFERRED]
  ROADMAP.md → TERRITORIAL_COHESION_PLAN.md
- `material_accumulation` --semantically_similar_to--> `Faction Economic Identity`  [INFERRED] [semantically similar]
  CIVILIZATION_CYCLE_PLAN.md → ECONOMY_DEEPENING_PLAN_2.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Civilization Cycle Year-End Update Pipeline** — civilization_cycle_plan_update_civilization_cycle, civilization_cycle_plan_update_material_accumulation, civilization_cycle_plan_update_social_energy, civilization_cycle_plan_update_religious_vitality, civilization_cycle_plan_update_intellectual_activity, civilization_cycle_plan_check_revival_surge, civilization_cycle_plan_check_phase_transitions, civilization_cycle_plan_apply_phase_effects [EXTRACTED 1.00]
- **Narrative Generation Stack (RAG, Chronicle, Language History)** — narrative_rag_plan_narrative_rag, narrative_rag_plan_elagos_narrator_persona, narrative_rag_plan_build_generation_queries, living_chronicle_plan_living_chronicle, living_chronicle_plan_narrator_disposition, living_chronicle_plan_build_epoch_rag_queries, language_drift_plan_languagesplitrecord, territorial_cohesion_plan_isolation_events, readme_ai_narrative [INFERRED 0.85]
- **Economy Phase Dependency Chain (V1 Resources through Prices)** — resource_build_spec_specific_resources, economy_deepening_plan_phase2_resource_completion, economy_deepening_plan_phase3_iron_and_gold, economy_deepening_plan_phase4_production_chains, economy_deepening_plan_phase5_stockpiles, economy_deepening_plan_phase6_depletion, economy_deepening_plan_phase7_prices_trade_flows, economy_deepening_plan_2_price_gradient_trade_routing [EXTRACTED 1.00]
- **Four Concentric Board Layers (16/12/8/1)** — examples_atlas_map_reference_outer_ring, examples_atlas_map_reference_middle_ring, examples_atlas_map_reference_inner_ring, examples_atlas_map_reference_center_region [EXTRACTED 1.00]
- **Per-Region Record Fields (owner, resource, links/neighbors)** — examples_atlas_map_reference_faction_ownership, examples_atlas_map_reference_resource_tier, examples_atlas_map_reference_region_adjacency_model, examples_atlas_map_reference_regions_table [INFERRED 0.95]
- **Atlas Reference Page Composition (board, toggle modes, legend, table)** — examples_atlas_map_reference_atlas_reference_ui, examples_atlas_map_reference_thirty_seven_region_ring, examples_atlas_map_reference_shared_borders_view, examples_atlas_map_reference_connection_lines_view, examples_atlas_map_reference_legend_panel, examples_atlas_map_reference_regions_table [EXTRACTED 1.00]
- **Four-Band Concentric Ring Topology (C / I / M / O)** — examples_atlas_viewer_map_core_tile_c, examples_atlas_viewer_map_inner_ring, examples_atlas_viewer_map_middle_ring, examples_atlas_viewer_map_outer_ring, examples_atlas_viewer_map_concentric_ring_layout [EXTRACTED 1.00]
- **Named Provinces Occupying Evenly Spaced Middle-Ring Slots** — examples_atlas_viewer_map_senoaren, examples_atlas_viewer_map_nornoand, examples_atlas_viewer_map_noriarnor, examples_atlas_viewer_map_muduanan, examples_atlas_viewer_map_middle_ring, examples_atlas_viewer_map_named_province_highlight [INFERRED 0.95]
- **Terrain Glyph Vocabulary** — examples_atlas_viewer_map_forest_terrain, examples_atlas_viewer_map_mountain_terrain, examples_atlas_viewer_map_water_terrain, examples_atlas_viewer_map_grassland_terrain, examples_atlas_viewer_map_hill_terrain, examples_atlas_viewer_map_terrain_glyph_overlay [EXTRACTED 1.00]

## Communities (94 total, 6 thin omitted)

### Community 0 - "World State & Civilization Cycle"
Cohesion: 0.05
Nodes (51): get_region_administrative_burden(), get_region_administrative_distance(), _apply_phase_effects(), _check_phase_transitions(), _check_revival_surge(), _clamp(), infer_initial_phase(), initialize_established_civilization_cycle() (+43 more)

### Community 1 - "Diplomacy & Relationships"
Cohesion: 0.06
Nodes (46): _apply_war_settlement(), canonical_relationship_pair(), _clamp(), _count_shared_borders(), _derive_status(), _determine_war_settlement(), _emit_status_change_event(), _emit_subordination_change_event() (+38 more)

### Community 2 - "Resource Economy & Trade Routes"
Cohesion: 0.08
Nodes (84): RouteState, _choose_regime_agitation_backlash_region(), get_region_core_status(), get_region_income_factor(), advance_long_run_economic_dynamics(), advance_region_domesticable_resources(), _advance_region_resource_damage(), _apply_faction_trade_state() (+76 more)

### Community 3 - "Region Resources & Development"
Cohesion: 0.09
Nodes (22): develop(), get_development_target_score_components(), get_invest_target_score_components(), invest(), Backward-compatible alias for development project scoring., Starts or advances development in the target region. For instant projects (not…, Backward-compatible alias for regional development projects., estimate_region_population_from_resource_profile() (+14 more)

### Community 4 - "Agent Action Selection"
Cohesion: 0.06
Nodes (70): get_developable_regions(), get_expand_target_score_components(), get_explore_target_score_components(), _get_unowned_frontier_component_size(), Count the connected unowned frontier opened by claiming this target., Returns scoring details for scouting from a known frontier region., Returns the scoring breakdown for an expansion target., Returns a list of Regions the Faction owns and can currently develop. (+62 more)

### Community 5 - "World Creation & Heartland Integration"
Cohesion: 0.07
Nodes (13): apply_unrest_secession(), estimate_region_population(), seed_region_ethnicity(), update_rebel_faction_status(), update_region_integration(), get_region_attack_projection_modifier(), get_region_effective_income(), get_region_maintenance_cost() (+5 more)

### Community 6 - "Internal Politics & Elite Blocs"
Cohesion: 0.08
Nodes (47): _average(), _bloc_alienation(), _bloc_influence(), _bloc_support(), _build_ideology_context(), _build_ideology_state(), _choose_dominant_ideology(), _clamp() (+39 more)

### Community 7 - "CLI Entry Points & Game Server"
Cohesion: 0.09
Nodes (52): build_ai_narrative_rag_context(), build_map_generation_overrides(), _create_player_session_from_args(), headless_advance(), _inject_map_file(), main(), parse_args(), _print_player_turn_summary() (+44 more)

### Community 8 - "Rebellion & Language Contact"
Cohesion: 0.08
Nodes (49): initialize_rebel_civilization_cycle(), _add_contact_borrowing(), apply_language_contact_borrowing(), _apply_successor_sound_changes(), _build_initial_religion_state(), _build_rebel_faction_name(), _build_successor_language_profile(), _choose_civil_war_successor_structure() (+41 more)

### Community 9 - "Chronicle Narrative Generation"
Cohesion: 0.12
Nodes (39): get_faction_metrics_history(), Returns one faction's metrics across all recorded turns., build_chronicle(), _build_driver_breakdown(), _build_faction_epilogue(), _build_faction_snapshot_series(), _build_final_standings(), _classify_outcome() (+31 more)

### Community 10 - "Player Actions"
Cohesion: 0.08
Nodes (44): attack(), Attempts a simple attack on an adjacent enemy-held region., Register a siege as an in-progress military project. Treasury already deducted…, Register a 2-turn harsh/maritime expansion. Treasury already deducted by caller., _start_harsh_expansion(), _start_siege(), demand_tribute(), get_diplomacy_candidates() (+36 more)

### Community 11 - "Nomadic Social Forms"
Cohesion: 0.11
Nodes (35): complete_expansion_project(), expand(), get_expand_event_tags(), get_expandable_regions(), Returns interpretation tags for an expansion event., Returns whether the Faction successfully expanded into the target Region., Returns a list of Regions the given faction is capable of expanding into., Resolve a completed harsh/maritime expansion. (+27 more)

### Community 12 - "Procedural Map Generation"
Cohesion: 0.12
Nodes (35): _add_bidirectional_neighbor(), _allocate_landmass_sizes(), _assign_starting_regions(), _assign_terrain_and_climate(), build_generated_map_definition(), build_generation_config(), _build_land_graph(), _build_links() (+27 more)

### Community 13 - "AI Action Scoring"
Cohesion: 0.07
Nodes (39): _apply_defender_siege_supply_draw(), _apply_trade_warfare_pressure(), _choose_expansion_population_source(), _choose_war_objective(), _estimate_campaign_depth(), _get_active_war_target_bonus(), get_attack_target_score_components(), _get_best_resource_source_region() (+31 more)

### Community 14 - "AI Interpretive Summaries"
Cohesion: 0.13
Nodes (41): _append_story_seed(), build_ai_interpretation_summary(), _build_centerpiece_episodes(), _build_elimination_digest(), _build_event_brief(), _build_key_event_digest(), _build_narrator_origin_context(), _build_phase_event_digest() (+33 more)

### Community 15 - "Shocks & Disasters"
Cohesion: 0.16
Nodes (31): get_climate_anomaly_food_loss_factor(), get_climate_anomaly_vulnerability(), ShockState, _active_region_shocks(), _age_active_shocks(), apply_shock_population_losses(), _clamp(), _emit_shock_event() (+23 more)

### Community 16 - "Faction Naming & Proto-Languages"
Cohesion: 0.14
Nodes (36): _extract_response_text(), Returns the plain text from an OpenAI responses API result., _apply_replacements(), _blend_fragments(), _build_family_lexical_roots(), _build_language_profile(), _build_proto_language_family(), _build_semantic_root_token() (+28 more)

### Community 17 - "Narrative RAG Retrieval"
Cohesion: 0.12
Nodes (31): _build_chunks(), build_generation_queries(), build_rag_index(), build_style_context_for_summary(), _chunk_source_text(), _cosine_similarity(), _dedupe_preserving_order(), _embed_query() (+23 more)

### Community 18 - "Climate Classification"
Cohesion: 0.11
Nodes (24): _clamp(), _get_climate_harshness(), _get_expansion_climate_components(), classify_koppen_climate(), format_climate_code_label(), get_climate_expansion_modifier(), get_climate_food_spoilage_modifier(), get_climate_group() (+16 more)

### Community 19 - "Player View Snapshots"
Cohesion: 0.15
Nodes (32): is_faction_inactive(), build_observer_snapshot(), build_player_view_model(), build_world_builder_snapshot(), _estimate_band(), _estimate_unrest(), _known_resource_summary(), _latest_metrics_for() (+24 more)

### Community 20 - "Urban Specialization"
Cohesion: 0.15
Nodes (26): get_region_administrative_support(), get_region_resource_development_factor(), get_region_technology_adoption(), _average_technology(), build_empty_urban_specialization_counts(), choose_faction_capital(), choose_region_urban_specialization(), _clamp() (+18 more)

### Community 21 - "Ethnicity & Region Integration"
Cohesion: 0.15
Nodes (27): Ethnicity, claims, regime agitation, and language-contact boundary., build_region_snapshot(), _emit_regime_agitation_event(), faction_has_ethnic_claim(), factions_have_same_ethnicity_regime_tension(), get_faction_ethnic_claims(), get_regime_agitation_government_bias(), get_regime_agitation_mode_multipliers() (+19 more)

### Community 22 - "Faction Naming Tests"
Cohesion: 0.11
Nodes (7): generate_faction_identities(), create_factions(), _build_test_language_overrides(), FactionNamingTests, _FakeOpenAIClient, _FakeResponse, _FakeResponsesAPI

### Community 23 - "Dynastic Succession"
Cohesion: 0.12
Nodes (30): _apply_succession_unrest(), _build_initial_succession_state(), _can_have_regency(), _choose_succession_claimant_region(), _clamp(), evolve_faction_religion_politics(), evolve_faction_succession_politics(), _generate_dynasty_name() (+22 more)

### Community 24 - "Military Institutions"
Cohesion: 0.13
Nodes (23): _apply_develop_mutations(), Apply the field mutations for a completed development project. Returns…, apply_battle_military_losses(), apply_campaign_supply_draw(), apply_military_development_project(), _clamp(), _frontier_edges(), get_attack_military_profile() (+15 more)

### Community 25 - "Balance Dashboard Diagnostics"
Cohesion: 0.17
Nodes (30): _aggregate_counter_path(), _aggregate_phase_metrics(), _aggregate_selected_action_counts(), _average(), _average_nested(), build_action_incentive_diagnostics(), build_late_war_cadence(), build_pressure_diagnostics() (+22 more)

### Community 26 - "Polity Naming & Faction Arrivals"
Cohesion: 0.14
Nodes (29): _activate_faction_arrival(), _add_colonial_population(), _apply_arrival_technologies(), apply_due_faction_arrivals(), _culture_name_tokens(), extract_culture_root(), get_culture_name_signature(), Return a normalized culture label while preserving meaningful qualifiers. (+21 more)

### Community 27 - "Faction Doctrine & Terrain Affinity"
Cohesion: 0.16
Nodes (23): _build_doctrine_summary(), _clamp(), compute_faction_doctrine_profile(), _get_behavior_label(), _get_compact_climate_doctrine_label(), get_faction_climate_affinity(), get_faction_region_alignment(), get_faction_terrain_affinity() (+15 more)

### Community 28 - "Calendar & Date Formatting"
Cohesion: 0.14
Nodes (25): build_results_report(), build_simulation_setup(), format_event(), _get_faction_display_name(), Formats one simulation event for the results report., Builds a detailed simulation report., Builds the simulation setup section for the results report., _climate_band() (+17 more)

### Community 29 - "Map Rendering & SVG Layout"
Cohesion: 0.19
Nodes (28): build_annular_sector(), build_explicit_position_layout(), build_force_layout(), build_map_layout(), build_multi_ring_coastline_polygon(), build_multi_ring_layout(), build_multi_ring_region_geometry(), build_ring_layout() (+20 more)

### Community 30 - "Administration & Maritime Movement"
Cohesion: 0.15
Nodes (24): _apply_capital_connectivity(), _build_capital_connection_adjacency(), _capital_fragment_penalty(), _count_capital_connection_components(), _ensure_faction_capital(), _owned_region_names(), _split_realm_government_factor(), _walk_capital_connections() (+16 more)

### Community 31 - "Chronicle & Narrator Design Docs"
Cohesion: 0.10
Nodes (27): Archaic Ethnicity Flag, create_subfamily, Language Drift System, LanguageSplitRecord, Place-Name Stratigraphy, Language Subfamily, append_chronicle_entry, build_epoch_rag_queries (+19 more)

### Community 32 - "Session Persistence"
Cohesion: 0.23
Nodes (25): create_game_server(), _append_jsonl(), _append_new_events(), create_session(), create_session_from_world(), _default_run_dir(), _jsonl_line_count(), load_session() (+17 more)

### Community 33 - "Subfaction Spawning"
Cohesion: 0.12
Nodes (26): A semi-autonomous settler group that acts on behalf of a parent faction., Subfaction, register_culture_name(), _advance_subfaction(), _build_subfaction_name(), _check_spawn(), _climate_harshness(), _owned_region_count() (+18 more)

### Community 34 - "Population Scaling Design"
Cohesion: 0.09
Nodes (26): Annual Dominant Season, get_annual_campaign_modifier, get_annual_food_variance, Per-Turn Rate Recalibration, Saved World Incompatibility, TURNS_PER_YEAR = 1, _update_material_accumulation, Famine As Compounding Feedback Loop (+18 more)

### Community 35 - "Azhora Calibration Experiment"
Cohesion: 0.19
Nodes (25): _average(), _build_starting_family_labels(), _build_suspicious_findings(), _count_region_owner_changes(), _default_source_map(), _faction_family_label(), _format_float(), _format_percent() (+17 more)

### Community 36 - "Comparison Experiments"
Cohesion: 0.15
Nodes (22): main(), parse_args(), build_report(), build_report_with_skips(), count_owned_regions(), format_result_table(), get_starting_region_counts(), main() (+14 more)

### Community 37 - "Simulation UI View Model"
Cohesion: 0.20
Nodes (23): format_climate_label(), get_final_standings(), Returns sorted faction standings by treasury., get_turn_metrics(), Returns the metrics snapshot for a one-based turn number., get_region_display_name(), format_resource_map(), get_region_shock_summary() (+15 more)

### Community 38 - "Technology Diffusion"
Cohesion: 0.23
Nodes (23): _adjacent_technology_pressure(), apply_development_technology_experience(), _apply_technology_experience(), build_empty_technology_map(), _clamp(), ensure_faction_technology_state(), ensure_region_technology_state(), get_region_technology_presence() (+15 more)

### Community 39 - "Core Data Models"
Cohesion: 0.18
Nodes (11): serialize_faction_identity(), FactionIdentity, get_default_government_form(), infer_government_structure(), normalize_government_form(), normalize_polity_tier(), Religion, resolve_government_type() (+3 more)

### Community 40 - "Region Naming Layers"
Cohesion: 0.22
Nodes (20): summarize_place_name_strata(), apply_region_name_layer(), assign_region_founding_name(), _build_layered_conquest_candidates(), _build_profile(), _build_terrain_naming_profile(), _candidate_names(), _collect_region_semantic_roots() (+12 more)

### Community 41 - "Debug Playback & GIF Rendering"
Cohesion: 0.17
Nodes (21): build_snapshot(), create_debug_world(), draw_snapshot(), format_metrics_text(), get_color_label(), get_faction_turn_summary(), import_matplotlib(), infer_num_factions() (+13 more)

### Community 42 - "Faction Visibility & Exploration"
Cohesion: 0.18
Nodes (18): explore(), get_explorable_regions(), _get_exploration_known_regions(), get_exploration_reveal_regions(), Scout from a known owned or unclaimed region, revealing nearby unknown regions., Return unknown regions a faction would learn by scouting a known target., Return known owned or unclaimed regions that can reveal unknown neighbors., establish_faction_contact() (+10 more)

### Community 43 - "Turn Loop Orchestration"
Cohesion: 0.15
Nodes (17): refresh_administrative_state(), apply_tributary_flows(), get_active_faction_names(), Appends the latest per-turn metrics snapshot to the world state., record_turn_metrics(), Population migration system boundary., advance_trade_warfare_state(), _build_turn_order() (+9 more)

### Community 44 - "Atlas Viewer Map Image"
Cohesion: 0.16
Nodes (22): Concentric Ring Map Layout, Core Tile C (T0.2), Forest Terrain Glyph, Grassland / Reed Terrain Glyph, Hill / Dune Terrain Glyph, Inner Ring (I1-I8), Middle Ring (M1-M12), Mountain Terrain Glyph (+14 more)

### Community 45 - "Dual-Track Action Design"
Cohesion: 0.12
Nodes (20): Elite Bloc Competition For Action Selection, choose_action (single-track compatibility), choose_actions, _choose_admin_action, _choose_military_action, Doctrinal Inflation Risk, get_bloc_action_biases, _score_developable_regions (+12 more)

### Community 46 - "World Serialization"
Cohesion: 0.24
Nodes (15): main(), Convert a saved world_state.json to sim_world.json (SimWorldState format for…, Ethnicity, _build_dataclass(), _deserialize_ethnicity(), _deserialize_faction(), _deserialize_identity(), _deserialize_links() (+7 more)

### Community 47 - "Population Dynamics"
Cohesion: 0.18
Nodes (17): apply_region_population_loss(), change_region_population(), get_faction_settlement_profile(), get_region_population_pressure(), get_region_productive_capacity(), get_region_settlement_level(), get_region_surplus(), get_region_surplus_label() (+9 more)

### Community 48 - "Economy Deepening Design"
Cohesion: 0.13
Nodes (19): _get_agenda_region_bonus, Development Path Interactions, Economy Deepening: Further Development Plan, Economy Deepening Plan (Phases 2-7), Economy Plan Out-Of-Scope Set, Downstream Normalizer Rescaling (x50), Copper-First Metal Commitment, Derived Capacities (+11 more)

### Community 49 - "Hex Terrain Noise Rendering"
Cohesion: 0.19
Nodes (18): blend(), classify(), draw_label(), fbm(), generate_world(), _hash(), hex_corners(), hex_key() (+10 more)

### Community 50 - "Live Lore HTML Output"
Cohesion: 0.21
Nodes (15): _build_factions(), build_live_lore_state(), _build_recent_events(), _display_name(), _faction_region_counts(), _format_live_event(), Any, Path (+7 more)

### Community 51 - "Seasonal Terrain Effects"
Cohesion: 0.22
Nodes (10): _clamp(), get_seasonal_terrain_attack_projection_modifier(), get_seasonal_terrain_defense_bonus(), get_seasonal_terrain_migration_attraction_multiplier(), get_seasonal_terrain_migration_capacity_multiplier(), get_seasonal_terrain_unrest_multiplier(), get_terrain_profile(), _normalize_tags_from_input() (+2 more)

### Community 52 - "Experiment Batch Runner"
Cohesion: 0.17
Nodes (17): aggregate_summaries(), count_owned_regions(), format_aggregate_summary(), get_winner(), Runs one batch of simulations and returns the aggregate., Runs multiple batches and aggregates the batch-level results., Returns a summary dictionary for the final state of the world., Runs multiple batch experiments across different turn horizons. (+9 more)

### Community 53 - "Static Map Definitions"
Cohesion: 0.14
Nodes (8): add_bidirectional_neighbor(), build_multi_ring_symmetry(), Builds a large symmetric map with three rings and a single center., Adds an undirected connection between two regions., render_index_html(), main(), parse_args(), validate_maps()

### Community 54 - "Territorial Cohesion Design"
Cohesion: 0.15
Nodes (17): Logistics Radius, Provisions Shortage and Campaign Range, faction_separation_start Tracking, update_separation_tracking, Frontier Friction, V1.5 Gross Output vs Effective Access, V1.6 Explicit Internal Route Distribution, V1.7 Corridor Throughput and Bottlenecks (+9 more)

### Community 55 - "Project Overview & Release"
Cohesion: 0.15
Nodes (16): Dual-Track Actions, get_available_tracks, Public Demo Commands, Clashvergence, v0.9.0 Known Limitations, Map Generator UI (--map-lab), Annual Turn Loop, v0.9.0 Release Checklist (+8 more)

### Community 56 - "Civilization Cycle Theory"
Cohesion: 0.15
Nodes (16): Season-Turns To Year-Turns Migration, _apply_phase_effects, Brooks Adams, Law of Civilization and Decay (1895), _check_phase_transitions, _check_revival_surge, CIVI_STAGES Civilizational Age UI Card, Civilization Cycle System, Glubb's Seven Ages (Fate of Empires, 1977) (+8 more)

### Community 57 - "Resource Production Chain Phases"
Cohesion: 0.18
Nodes (16): Behavioral-Gaps-First Build Sequence, Campaign Supply Draw, Depletion-Aware Targeting, Gold Administrative Effects, Military Economy Integration, Phase 1 Implementation Assessment, Price-Gradient Trade Routing, Price Spike Events (+8 more)

### Community 58 - "Language Drift & Name Uniqueness"
Cohesion: 0.14
Nodes (16): build_subfamily_name, compute_drift_score, detect_ethnic_branches, EthnicBranch, evaluate_language_drift, find_dominant_contact, Administrative Lexical Borrowing, select_contact_weighted_sound_changes (+8 more)

### Community 59 - "Religion & Legitimacy"
Cohesion: 0.22
Nodes (14): _generate_religion_name(), get_region_dominant_religion(), _get_region_religious_alignment(), _get_religion_root_concepts(), initialize_faction_religion_state(), initialize_religious_legitimacy(), _iter_regions_sacred_to_religion(), _maybe_reform_state_religion() (+6 more)

### Community 60 - "Atlas Map Reference Image"
Cohesion: 0.23
Nodes (15): Atlas Map Reference UI, Center Region C, Concentric Ring Topology, Connection Lines View Mode, Faction Ownership Model, Inner Ring (I1-I8), Faction Legend Panel, Middle Ring (M1-M12) (+7 more)

### Community 61 - "Unrest & Region Transfer"
Cohesion: 0.24
Nodes (14): complete_siege_project(), Resolve a completed siege: roll outcome and apply consequences., _apply_regime_agitation_sponsor_costs(), clear_region_unrest_event(), get_region_unrest_event_cost(), handle_region_owner_change(), initialize_heartlands(), reset_region_crisis_streak() (+6 more)

### Community 62 - "Maritime Expansion Tests"
Cohesion: 0.22
Nodes (8): complete_develop_project(), Apply the completion effects of a finished development ActionProject., Advance all in-progress faction projects by one turn and complete finished ones., _run_advance_projects_phase(), _complete_projects(), _make_maritime_world(), MaritimeMovementTests, _complete_projects()

### Community 63 - "HTTP Game Server Handler"
Cohesion: 0.31
Nodes (6): BaseHTTPRequestHandler, HTTPStatus, build_game_state_payload(), GameRequestHandler, Any, Build the JSON payload consumed by the local game UI.

### Community 64 - "AI Narrative Generation CLI"
Cohesion: 0.21
Nodes (12): main(), parse_args(), One-shot script: generate interpretive narrative from a saved input JSON.…, build_boueni_narrator_prompt(), enrich_summary_for_narrative_rag(), _format_rag_passages(), generate_ai_interpretation(), _generate_ai_paragraph() (+4 more)

### Community 65 - "Event Log Rankings"
Cohesion: 0.18
Nodes (12): get_event_log(), get_events_by_faction(), get_faction_event_counts(), get_rank_map(), get_rankings(), get_unique_leader(), Returns one-based faction ranks for the current replay state., Returns the sole leader when one exists, otherwise None. (+4 more)

### Community 67 - "Balance Dashboard Tests"
Cohesion: 0.21
Nodes (10): build_dual_track_observability(), build_phase_action_counts(), build_report(), build_system_activity(), count_owned_regions(), format_setting_report(), summarize_setting(), _track_size_bucket() (+2 more)

### Community 68 - "Event Replay Scoring"
Cohesion: 0.20
Nodes (12): apply_event_to_replay_state(), clone_replay_state(), ensure_event_importance_scores(), get_event_phase_name(), get_scored_major_events(), Returns a shallow copy of the replay state., Applies one event to a replay state and returns the resulting copy., Scores major events once and attaches analysis metadata to each event. (+4 more)

### Community 69 - "Opening Phase Analysis"
Cohesion: 0.18
Nodes (12): get_events_for_turn_range(), get_opening_development_leaders(), get_opening_expansion_leaders(), get_opening_investment_leaders(), get_opening_phase_summary(), get_opening_treasury_leaders(), Returns events whose turn falls within the given range., Returns the factions with the most expansions in the opening turns. (+4 more)

### Community 70 - "Claude Simulation UI Variant"
Cohesion: 0.32
Nodes (11): get_metrics_log(), Returns the raw metrics log., _build_faction_meta(), _build_lean_turns(), _build_region_static(), _build_sparklines(), _event_title(), _fdname() (+3 more)

### Community 71 - "Region Naming Tests"
Cohesion: 0.24
Nodes (3): get_attackable_regions(), Returns adjacent enemy-owned regions the faction can attack., RegionNamingTests

### Community 72 - "Event Importance Scoring"
Cohesion: 0.20
Nodes (11): get_event_importance_tier(), get_region_margin(), get_region_profile(), is_close_contest(), _is_development_event(), Returns the current top-two region margin., Returns whether multiple factions remain close on the board., Returns strategic metadata for the event's target region. (+3 more)

### Community 73 - "Governance Modifiers"
Cohesion: 0.51
Nodes (10): get_faction_administrative_capacity_modifier(), get_faction_administrative_reach_modifier(), get_faction_government_form_modifiers(), get_faction_income_modifier(), get_faction_integration_modifier(), get_faction_maintenance_modifier(), get_faction_polity_modifiers(), get_faction_realm_size_unrest_factor() (+2 more)

### Community 74 - "Faction Standings"
Cohesion: 0.22
Nodes (10): get_faction_rank(), get_faction_rankings(), get_faction_score(), get_owned_region_counts(), has_unique_lead(), Returns current owned region counts by faction., Returns faction names sorted by a simple treasury/territory ranking., Returns one-based rank for a faction with shared ranks for ties. (+2 more)

### Community 75 - "Expansion Event Analysis"
Cohesion: 0.24
Nodes (10): get_expand_event_importance(), get_high_value_expansions(), get_short_term_follow_up(), get_top_scoring_opening_claim(), Returns the importance score recorded on an expansion event., Returns the next short-term expansion by the same faction, if any., Returns a normalized interpreted summary for an expansion event., Returns expansion events into strategically important regions. (+2 more)

### Community 76 - "Azhora Live Run Automation"
Cohesion: 0.28
Nodes (9): azhora_sc4_live Run Directory, Daily Azhora Advance Workflow, sim_world.json Web Viewer Export, Headless Advance Step, Local Game Server Browser Mode, Shared Interactive Driver, Limited Faction View, Incremental JSONL Run Snapshots (+1 more)

### Community 77 - "Region Climate State"
Cohesion: 0.33
Nodes (8): _clamp(), get_region_climate_affinity(), get_region_climate_income_factor(), get_region_climate_integration_modifier(), get_region_climate_maintenance_factor(), get_region_core_defense_bonus(), get_region_unrest_income_factor(), get_region_resource_climate_factor()

### Community 79 - "Pressure Diagnostics Design"
Cohesion: 0.32
Nodes (8): build_pressure_diagnostics, Pressure Diagnostics, Pressure Propagation Checks, Runaway Context Diagnostics, Deferred Tuning Candidates, Observe Before Tuning, Phase 1: Observation and Pressure Tuning, Capital Fragmentation Diagnostics

### Community 80 - "Opening Replay State"
Cohesion: 0.25
Nodes (8): build_initial_opening_state(), build_replay_state(), get_region_counts_from_owners(), Builds the initial replay state used for event-level analysis., Returns initial ownership and native economic values for replay analysis., Replays the opening turns and returns treasury snapshots after each turn., Returns owned-region counts from an owner map., replay_opening_treasury_snapshots()

### Community 81 - "Faction Configuration"
Cohesion: 0.43
Nodes (7): get_configured_faction_internal_ids(), get_faction_internal_id(), _get_language_family_override(), get_configured_faction_names(), get_faction_name(), get_map_starting_region_counts(), validate_map_factions()

### Community 82 - "Balance Report Comparison"
Cohesion: 0.48
Nodes (6): build_delta_report(), main(), parse_args(), parse_numeric(), parse_report(), Path

### Community 83 - "World Config Translation"
Cohesion: 0.33
Nodes (5): FactionAgenda, _get_authored_region_name_fields(), _translate_faction_agendas(), _translate_faction_arrivals(), _translate_faction_initial_technologies()

### Community 85 - "Style Corpus Fetching"
Cohesion: 0.60
Nodes (4): fetch_first_available(), main(), Fetch the public-domain style corpus for interpretive narrative RAG. Run from…, strip_gutenberg_boilerplate()

### Community 86 - "RAG Index Design"
Cohesion: 0.50
Nodes (4): build_rag_index, RagIndex, retrieve_style_context, Syncretic Blending Floor

### Community 88 - "Key Event Selection"
Cohesion: 0.50
Nodes (4): get_first_expansions(), get_key_events(), Returns the first expansion event for each faction., Returns a curated set of important events for summary purposes.

## Knowledge Gaps
- **18 isolated node(s):** `Map Generator UI (--map-lab)`, `Azhora Calibration Experiment`, `religious_vitality`, `CIVI_STAGES Civilizational Age UI Card`, `Wild Resources (wild_food)` (+13 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **6 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `WorldState` connect `World State & Civilization Cycle` to `Diplomacy & Relationships`, `Resource Economy & Trade Routes`, `Region Resources & Development`, `Agent Action Selection`, `World Creation & Heartland Integration`, `Internal Politics & Elite Blocs`, `Rebellion & Language Contact`, `Chronicle Narrative Generation`, `Player Actions`, `Nomadic Social Forms`, `Shocks & Disasters`, `Climate Classification`, `Player View Snapshots`, `Urban Specialization`, `Ethnicity & Region Integration`, `Dynastic Succession`, `Military Institutions`, `Polity Naming & Faction Arrivals`, `Faction Doctrine & Terrain Affinity`, `Administration & Maritime Movement`, `Subfaction Spawning`, `Technology Diffusion`, `Core Data Models`, `Region Naming Layers`, `Faction Visibility & Exploration`, `Turn Loop Orchestration`, `World Serialization`, `Population Dynamics`, `Religion & Legitimacy`, `Unrest & Region Transfer`, `Maritime Expansion Tests`, `Balance Dashboard Tests`, `Region Climate State`, `World Config Translation`?**
  _High betweenness centrality (0.133) - this node is a cross-community bridge._
- **Why does `create_world()` connect `World Creation & Heartland Integration` to `World State & Civilization Cycle`, `Diplomacy & Relationships`, `Region Resources & Development`, `Internal Politics & Elite Blocs`, `CLI Entry Points & Game Server`, `Rebellion & Language Contact`, `Player Actions`, `Nomadic Social Forms`, `Procedural Map Generation`, `Climate Classification`, `Player View Snapshots`, `Urban Specialization`, `Ethnicity & Region Integration`, `Faction Naming Tests`, `Dynastic Succession`, `Balance Dashboard Diagnostics`, `Polity Naming & Faction Arrivals`, `Faction Doctrine & Terrain Affinity`, `Calendar & Date Formatting`, `Session Persistence`, `Azhora Calibration Experiment`, `Comparison Experiments`, `Simulation UI View Model`, `Technology Diffusion`, `Region Naming Layers`, `Debug Playback & GIF Rendering`, `Faction Visibility & Exploration`, `Turn Loop Orchestration`, `World Serialization`, `Population Dynamics`, `Hex Terrain Noise Rendering`, `Live Lore HTML Output`, `Seasonal Terrain Effects`, `Experiment Batch Runner`, `Religion & Legitimacy`, `Unrest & Region Transfer`, `Doctrine & HTML View Tests`, `Balance Dashboard Tests`, `Region Naming Tests`, `Technology Diffusion Tests`, `Faction Configuration`, `World Config Translation`?**
  _High betweenness centrality (0.089) - this node is a cross-community bridge._
- **Why does `Region` connect `Region Resources & Development` to `World State & Civilization Cycle`, `Diplomacy & Relationships`, `Resource Economy & Trade Routes`, `Agent Action Selection`, `World Creation & Heartland Integration`, `Internal Politics & Elite Blocs`, `Rebellion & Language Contact`, `Chronicle Narrative Generation`, `Player Actions`, `Nomadic Social Forms`, `Shocks & Disasters`, `Climate Classification`, `Urban Specialization`, `Ethnicity & Region Integration`, `Dynastic Succession`, `Military Institutions`, `Polity Naming & Faction Arrivals`, `Administration & Maritime Movement`, `Simulation UI View Model`, `Technology Diffusion`, `Core Data Models`, `Region Naming Layers`, `Faction Visibility & Exploration`, `World Serialization`, `Population Dynamics`, `Seasonal Terrain Effects`, `Religion & Legitimacy`, `Unrest & Region Transfer`, `Maritime Expansion Tests`, `Region Climate State`, `World Config Translation`?**
  _High betweenness centrality (0.072) - this node is a cross-community bridge._
- **Are the 18 inferred relationships involving `WorldState` (e.g. with `TechnologyDefinition` and `AgentActionChoiceTests`) actually correct?**
  _`WorldState` has 18 INFERRED edges - model-reasoned connections that need verification._
- **Are the 15 inferred relationships involving `Region` (e.g. with `TechnologyDefinition` and `AgentActionChoiceTests`) actually correct?**
  _`Region` has 15 INFERRED edges - model-reasoned connections that need verification._
- **Are the 19 inferred relationships involving `Faction` (e.g. with `TechnologyDefinition` and `AgentActionChoiceTests`) actually correct?**
  _`Faction` has 19 INFERRED edges - model-reasoned connections that need verification._
- **Are the 8 inferred relationships involving `create_world()` (e.g. with `apply_language_contact_borrowing()` and `initialize_dynastic_politics()`) actually correct?**
  _`create_world()` has 8 INFERRED edges - model-reasoned connections that need verification._