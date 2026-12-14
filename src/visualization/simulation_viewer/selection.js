/* Plain language: Find the facts relevant to the current selection.
 * Technical role: Join the selected faction or region to the active snapshot and summarize its population. */
    function getSelectedRegionContext(snapshot) {
      const regionName = state.focusRegionName;
      if (!regionName) {
        return null;
      }

      const staticRegion = getRegionDataByName(regionName);
      const regionSnapshot = snapshot.regions[regionName];
      if (!staticRegion || !regionSnapshot) {
        return null;
      }

      const ownerText = getFactionDisplayName(regionSnapshot.owner);
      const ownerColor = colorByFaction[regionSnapshot.owner] || unclaimedColor;
      const foundingText = regionSnapshot.founding_name
        ? `${escapeHtml(regionSnapshot.founding_name)}${regionSnapshot.founding_name !== regionName ? ` <span class="subtle">(${escapeHtml(regionName)})</span>` : ""}`
        : escapeHtml(regionName);
      const claimants = regionSnapshot.ethnic_claimants || staticRegion.ethnic_claimants || [];
      const claimsText = claimants.length
        ? claimants.map((factionName) => escapeHtml(getFactionDisplayName(factionName))).join(", ")
        : "None";
      const agitators = regionSnapshot.external_regime_agitators || staticRegion.external_regime_agitators || [];
      const agitationPressure = Number(regionSnapshot.external_regime_agitation ?? staticRegion.external_regime_agitation ?? 0);
      const agitationText = (!agitators.length || agitationPressure <= 0)
        ? "None"
        : `${agitators.map((factionName) => escapeHtml(getFactionDisplayName(factionName))).join(", ")} (${agitationPressure.toFixed(3)})`;
      const nameHistoryText = Array.isArray(regionSnapshot.name_history_summary) && regionSnapshot.name_history_summary.length
        ? regionSnapshot.name_history_summary.map((line) => escapeHtml(line)).join("<br>")
        : "No recorded renamings.";
      const seasonalTerrainNote = regionSnapshot.seasonal_terrain_note || "";

      return {
        regionName,
        staticRegion,
        regionSnapshot,
        ownerText,
        ownerColor,
        foundingText,
        nameHistoryText,
        claimsText,
        agitationText,
        seasonalTerrainNote,
      };
    }

    function getSelectedFactionContext(snapshot) {
      const factionName = state.focusFactionName;
      if (!factionName) {
        return null;
      }

      const faction = getFactionDataByName(factionName);
      if (!faction) {
        return null;
      }

      const standingsEntry = snapshot.standings.find((entry) => entry.faction === factionName) || null;
      const recordedMetrics = snapshot.metrics?.factions?.[factionName] || null;
      const ownedRegions = Object.values(snapshot.regions || {})
        .filter((region) => region.owner === factionName);
      const openingMetrics = {
        doctrine_label: faction.doctrine_label || "Forming",
        homeland_identity: faction.homeland_identity || "Unknown",
        terrain_identity: faction.terrain_identity || "Unknown",
        expansion_posture: 0,
        war_posture: 0,
        development_posture: 0,
        insularity: 0,
        dynasty_name: faction.dynasty_name || "Unknown line",
        ruler_name: faction.ruler_name || "Unknown ruler",
        ruler_age: Number(faction.ruler_age || 0),
        ruler_reign_turns: Number(faction.ruler_reign_turns || 0),
        heir_name: faction.heir_name || "No clear heir",
        heir_age: Number(faction.heir_age || 0),
        heir_preparedness: Number(faction.heir_preparedness || 0),
        legitimacy: Number(faction.legitimacy || 0),
        dynasty_prestige: Number(faction.dynasty_prestige || 0),
        regency_turns: Number(faction.regency_turns || 0),
        succession_crisis_turns: Number(faction.succession_crisis_turns || 0),
        claimant_pressure: Number(faction.claimant_pressure || 0),
        last_succession_turn: faction.last_succession_turn,
        last_succession_type: faction.last_succession_type || "founding",
        official_religion: faction.official_religion || "No state cult",
        religious_legitimacy: Number(faction.religious_legitimacy || 0),
        clergy_support: Number(faction.clergy_support || 0),
        religious_tolerance: Number(faction.religious_tolerance || 0),
        religious_zeal: Number(faction.religious_zeal || 0),
        state_cult_strength: Number(faction.state_cult_strength || 0),
        reform_pressure: Number(faction.reform_pressure || 0),
        sacred_sites_controlled: Number(faction.sacred_sites_controlled || 0),
        total_sacred_sites: Number(faction.total_sacred_sites || 0),
        last_reform_turn: faction.last_reform_turn,
        population: ownedRegions.reduce((total, region) => total + Number(region.population || 0), 0),
        net_income: 0,
        base_income: 0,
        nominal_income: ownedRegions.reduce((total, region) => total + Number(region.taxable_value || 0), 0),
        maintenance: 0,
        total_surplus: ownedRegions.reduce((total, region) => total + Number(region.surplus || 0), 0),
        homeland_regions: ownedRegions.filter((region) => region.core_status === "homeland").length,
        core_regions: ownedRegions.filter((region) => region.core_status === "core").length,
        frontier_regions: ownedRegions.filter((region) => !["homeland", "core"].includes(region.core_status)).length,
        food_stored: ownedRegions.reduce((total, region) => total + Number(region.food_stored || 0), 0),
        food_storage_capacity: ownedRegions.reduce((total, region) => total + Number(region.food_storage_capacity || 0), 0),
        food_produced: ownedRegions.reduce((total, region) => total + Number(region.food_produced || 0), 0),
        food_consumption: ownedRegions.reduce((total, region) => total + Number(region.food_consumption || 0), 0),
        food_balance: ownedRegions.reduce((total, region) => total + Number(region.food_balance || 0), 0),
        food_deficit: ownedRegions.reduce((total, region) => total + Number(region.food_deficit || 0), 0),
        food_spoilage: ownedRegions.reduce((total, region) => total + Number(region.food_spoilage || 0), 0),
        food_overflow: ownedRegions.reduce((total, region) => total + Number(region.food_overflow || 0), 0),
        grain_access: 0,
        timber_access: 0,
        horse_access: 0,
        copper_access: 0,
        stone_access: 0,
        gross_grain_output: 0,
        gross_horse_output: 0,
        gross_copper_output: 0,
        gross_stone_output: 0,
        isolated_grain_output: 0,
        isolated_horse_output: 0,
        isolated_copper_output: 0,
        isolated_stone_output: 0,
        food_shortage: 0,
        mobility_shortage: 0,
        metal_shortage: 0,
        construction_shortage: 0,
        tribute_income: 0,
        tribute_paid: 0,
        civilizational_phase: faction.civilizational_phase || "pioneers",
        civilizational_phase_turns: Number(faction.civilizational_phase_turns || 0),
        social_energy: Number(faction.social_energy || 0),
        religious_vitality: Number(faction.religious_vitality || 0),
        material_accumulation: Number(faction.material_accumulation || 0),
        intellectual_activity: Number(faction.intellectual_activity || 0),
        revival_surge_turns: Number(faction.revival_surge_turns || 0),
        top_ally: "None",
        top_rival: "None",
        overlord: null,
        top_tributary: null,
        top_tributary_share: 0,
        top_claim_dispute: null,
        top_claim_dispute_regions: 0,
        alliance_count: 0,
        truce_count: 0,
        pact_count: 0,
        rival_count: 0,
        tributary_count: 0,
        vassal_count: 0,
        claim_dispute_count: 0,
      };
      const metrics = recordedMetrics || openingMetrics;
      const history = data.snapshots
        .filter((turnSnapshot) => turnSnapshot.turn <= snapshot.turn)
        .map((turnSnapshot) => {
          const turnMetrics = turnSnapshot.metrics?.factions?.[factionName];
          return turnMetrics
            ? { turn: turnSnapshot.turn, ...turnMetrics }
            : null;
        })
        .filter(Boolean);
      return {
        factionName,
        faction,
        metrics,
        standingsEntry,
        history: history.length
          ? history
          : [{
              turn: snapshot.turn,
              doctrine_label: metrics.doctrine_label,
              expansion_posture: metrics.expansion_posture,
              war_posture: metrics.war_posture,
              development_posture: metrics.development_posture,
              insularity: metrics.insularity,
            }],
        hasRecordedMetrics: Boolean(recordedMetrics),
      };
    }

    function getEthnicCompositionTotal(ethnicComposition) {
      return Object.values(ethnicComposition || {})
        .reduce((total, value) => total + Number(value || 0), 0);
    }

    function formatEthnicComposition(ethnicComposition, limit = 4) {
      const entries = Object.entries(ethnicComposition || {})
        .filter(([, value]) => Number(value || 0) > 0)
        .sort((left, right) => Number(right[1]) - Number(left[1]));
      if (!entries.length) {
        return "None";
      }
      const total = getEthnicCompositionTotal(ethnicComposition);
      return entries
        .slice(0, limit)
        .map(([ethnicity, value]) => {
          const numericValue = Number(value || 0);
          const share = total > 0 ? (numericValue / total) * 100 : 0;
          return `${escapeHtml(ethnicity)} ${share.toFixed(0)}% (${numericValue.toLocaleString()})`;
        })
        .join(" / ");
    }

    function buildFactionEthnicComposition(snapshot, factionName) {
      const aggregate = {};
      for (const region of Object.values(snapshot.regions || {})) {
        if (region.owner !== factionName) {
          continue;
        }
        for (const [ethnicity, value] of Object.entries(region.ethnic_composition || {})) {
          aggregate[ethnicity] = Number(aggregate[ethnicity] || 0) + Number(value || 0);
        }
      }
      return aggregate;
    }

    function formatResourceDamage(resourceDamage) {
      const entries = Object.entries(resourceDamage || {})
        .filter(([, value]) => Number(value || 0) > 0.04)
        .sort((left, right) => Number(right[1]) - Number(left[1]));
      if (!entries.length) {
        return "Low";
      }
      const [resourceName, value] = entries[0];
      return `${escapeHtml(resourceName.replaceAll("_", " "))} ${Number(value).toFixed(2)}`;
    }
