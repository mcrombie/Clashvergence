/* Plain language: Show the selected faction and its doctrine.
 * Technical role: Render faction and doctrine panels using the selected faction context. */
    function formatAgendaLabel(agenda) {
      if (!agenda || !agenda.agenda_type) return null;
      const p = agenda.params || {};
      switch (agenda.agenda_type) {
        case "explore":
          return "Explore as much of the continent as possible";
        case "settle_region":
          return p.target_region ? `Settle in ${escapeHtml(p.target_region)}` : "Settle in a target region";
        case "hold_regions": {
          const regions = (p.regions || []).map((r) => escapeHtml(r));
          return regions.length ? `Hold ${regions.join(" and ")}` : "Hold key regions";
        }
        case "expand_territory":
          return "Expand territory as much as possible";
        case "contiguous_terrain":
          return p.terrain ? `Dominate a contiguous block of ${escapeHtml(p.terrain)} regions` : "Build a contiguous terrain bloc";
        case "trade":
          return "Pursue trade and diplomatic connections";
        case "defend_region":
          return p.region ? `Never lose ${escapeHtml(p.region)}` : "Defend a core region unconditionally";
        case "conquer":
          return "Conquer as much territory as possible";
        case "imperial": {
          const target = p.region_target ? ` to ${p.region_target}+ regions` : "";
          const trib = p.prefer_tributaries ? ", preferring tributaries" : "";
          return `Imperial expansion${target}${trib}`;
        }
        default:
          return escapeHtml(agenda.agenda_type);
      }
    }

    function renderSelectedFactionView(snapshot) {
      const selected = getSelectedFactionContext(snapshot);
      if (!selected) {
        selectedFactionView.innerHTML = `
          <article class="summary-card">
            <strong>No Faction Selected</strong>
            <p class="summary-copy">Choose a faction from the standings or from a selected region owner to inspect it here.</p>
          </article>
        `;
        return;
      }

      const {
        factionName,
        faction,
        metrics,
        standingsEntry,
        history,
        hasRecordedMetrics,
      } = selected;
      const doctrineShifts = history.filter((entry, index) => index > 0 && history[index - 1].doctrine_label !== entry.doctrine_label);
      const factionEvents = snapshot.events.filter((event) => isEventRelatedToFaction(event, factionName));
      const factionEventsMarkup = factionEvents.length
        ? factionEvents.map((event) => renderEventCardMarkup(event)).join("")
        : `<article class="event-item"><strong>No Faction Events</strong><div class="event-meta">Nothing directly touched this faction on the current turn.</div></article>`;
      const realmMiniMapMarkup = buildFactionRealmMiniMapSvg(factionName, snapshot);
      const factionEthnicComposition = buildFactionEthnicComposition(snapshot, factionName);
      const factionEthnicDistributionText = formatEthnicComposition(factionEthnicComposition, 6);
      const dynastyName = metrics.dynasty_name || faction.dynasty_name || "Unknown line";
      const rulerName = metrics.ruler_name || faction.ruler_name || "Unknown ruler";
      const heirName = metrics.heir_name || faction.heir_name || "No clear heir";
      const legitimacy = Number(metrics.legitimacy ?? faction.legitimacy ?? 0);
      const prestige = Number(metrics.dynasty_prestige ?? faction.dynasty_prestige ?? 0);
      const regencyTurns = Number(metrics.regency_turns ?? faction.regency_turns ?? 0);
      const successionCrisisTurns = Number(metrics.succession_crisis_turns ?? faction.succession_crisis_turns ?? 0);
      const claimantPressure = Number(metrics.claimant_pressure ?? faction.claimant_pressure ?? 0);
      const officialReligion = metrics.official_religion || faction.official_religion || "No state cult";
      const religiousLegitimacy = Number(metrics.religious_legitimacy ?? faction.religious_legitimacy ?? 0);
      const clergySupport = Number(metrics.clergy_support ?? faction.clergy_support ?? 0);
      const religiousTolerance = Number(metrics.religious_tolerance ?? faction.religious_tolerance ?? 0);
      const religiousZeal = Number(metrics.religious_zeal ?? faction.religious_zeal ?? 0);
      const stateCultStrength = Number(metrics.state_cult_strength ?? faction.state_cult_strength ?? 0);
      const reformPressure = Number(metrics.reform_pressure ?? faction.reform_pressure ?? 0);
      const sacredSitesControlled = Number(metrics.sacred_sites_controlled ?? faction.sacred_sites_controlled ?? 0);
      const totalSacredSites = Number(metrics.total_sacred_sites ?? faction.total_sacred_sites ?? 0);
      const civilizationalPhase = metrics.civilizational_phase || faction.civilizational_phase || "pioneers";
      const civilizationalStage = getCivilizationalStage(civilizationalPhase);
      const civilizationalStageColor = civilizationalStage.color;
      const civilizationalStageTurns = Number(metrics.civilizational_phase_turns ?? faction.civilizational_phase_turns ?? 0);
      const revivalSurgeTurns = Number(metrics.revival_surge_turns ?? faction.revival_surge_turns ?? 0);
      const campRegion = metrics.camp_region || faction.camp_region || null;
      const socialForm = metrics.social_form || faction.social_form || faction.polity_tier || "unknown";
      const homelandRegion = metrics.homeland_region || faction.homeland_region || null;
      const homelandAppeal = Number(metrics.homeland_appeal ?? faction.homeland_appeal ?? 0);
      const bestHomelandCandidate = metrics.best_homeland_candidate || faction.best_homeland_candidate || null;
      const bestHomelandAppeal = Number(metrics.best_homeland_appeal ?? faction.best_homeland_appeal ?? 0);
      const exploredRegions = metrics.band_explored_regions || faction.band_explored_regions || [];
      const identityRegions = metrics.nomadic_identity_regions || faction.nomadic_identity_regions || [];
      const fragmentationPressure = Number(metrics.nomadic_fragmentation_pressure ?? faction.nomadic_fragmentation_pressure ?? 0);
      const tribalizationProgress = Number(metrics.tribalization_progress ?? faction.tribalization_progress ?? 0);
      const bandSettledTurns = Number(metrics.band_settled_turns ?? faction.band_settled_turns ?? 0);
      const bandRoamingTurns = Number(metrics.band_roaming_turns ?? faction.band_roaming_turns ?? 0);
      const migrationPressure = Number(metrics.migration_pressure ?? faction.migration_pressure ?? 0);
      const migrationCooldownTurns = Number(metrics.migration_cooldown_turns ?? faction.migration_cooldown_turns ?? 0);
      const lastMigrationReason = metrics.last_migration_reason || faction.last_migration_reason || "None";
      const cycleMetricsMarkup = [
        ["Social Energy", Number(metrics.social_energy ?? faction.social_energy ?? 0)],
        ["Religious Vitality", Number(metrics.religious_vitality ?? faction.religious_vitality ?? 0)],
        ["Material Wealth", Number(metrics.material_accumulation ?? faction.material_accumulation ?? 0)],
        ["Intellectual Activity", Number(metrics.intellectual_activity ?? faction.intellectual_activity ?? 0)],
      ].map(([label, value]) => renderCycleMeter(label, value, civilizationalStageColor)).join("");
      const revivalNote = (
        ["decadence", "decline"].includes(civilizationalPhase)
        && revivalSurgeTurns > 0
      )
        ? `<div class="revival-note">Spiritual awakening stirring - revival surge: ${revivalSurgeTurns} / 5 turns</div>`
        : "";
      const doctrineHistoryMarkup = history.length
        ? history.map((entry, index) => {
            const prior = index > 0 ? history[index - 1] : null;
            const shifted = prior && prior.doctrine_label !== entry.doctrine_label;
            return `
              <article class="event-item">
                <strong>${escapeHtml(entry.turn_label || `Turn ${entry.turn}`)}</strong>
                <div>${formatDoctrineLabel(entry.doctrine_label)}${shifted ? " | doctrine shift" : ""}</div>
                <div class="event-meta">
                  Expansion ${entry.expansion_posture.toFixed(2)} / War ${entry.war_posture.toFixed(2)} / Development ${entry.development_posture.toFixed(2)} / Insularity ${entry.insularity.toFixed(2)}
                </div>
              </article>
            `;
          }).join("")
        : `<article class="event-item"><strong>No Doctrine History</strong><div class="event-meta">This faction has no recorded posture metrics yet.</div></article>`;
      const polityStatus = faction.is_rebel
        ? (
            faction.proto_state
              ? (faction.rebel_conflict_type === "civil_war" ? "Proto-state civil-war claimant" : "Proto-state rebellion")
              : (faction.rebel_conflict_type === "civil_war" ? "Civil-war claimant" : "Rebel successor")
          )
        : "Established faction";

      selectedFactionView.innerHTML = `
        <section class="region-focus-hero">
          <article class="region-portrait-card">
            <div class="region-portrait-frame">
              ${realmMiniMapMarkup}
            </div>
            <p class="region-portrait-caption">
              Territorial footprint for ${escapeHtml(faction.display_name || faction.name)} during ${escapeHtml(snapshot.date_label || `Turn ${snapshot.turn}`)}.
              Filled regions are currently inside the faction's realm.
            </p>
            <div class="summary-card" style="background:${faction.color}14; border-color:${faction.color}44;">
              <p class="summary-copy">${escapeHtml(polityStatus)} | ${escapeHtml(formatSocialForm(socialForm))}${homelandRegion ? ` with homeland at ${escapeHtml(homelandRegion)}` : " with no central homeland"}.</p>
              ${hasRecordedMetrics ? "" : `<div class="panel-note">Opening turn snapshot: posture and diplomacy metrics begin after the first turn resolves.</div>`}
            </div>
          </article>
          <div class="region-focus-main-column">
            <div class="region-focus-headline">
              <div class="card-header">
                <div>
                  <p class="settings-label" style="margin:0;">Selected Faction</p>
                  <h3 class="region-focus-title">${escapeHtml(faction.display_name || faction.name)}</h3>
                </div>
                <span class="pill" style="background:${faction.color}22; color:${faction.color};">${formatDoctrineLabel(metrics.doctrine_label)}</span>
              </div>
              <p class="region-focus-subtitle">
                ${escapeHtml(faction.government_form || "Unknown government")} polity | ${escapeHtml(formatSocialForm(socialForm))} |
                homeland ${escapeHtml(homelandRegion || "None")} |
                terrain identity ${escapeHtml(metrics.terrain_identity || "Unknown")}.
              </p>
              ${(() => {
                const agendaLabel = !faction.is_rebel && formatAgendaLabel(faction.agenda);
                return agendaLabel
                  ? `<div class="metric-line"><strong>Scenario Agenda:</strong> ${agendaLabel}</div>`
                  : "";
              })()}
              <div class="region-focus-kpis">
                <div class="stat-chip">
                  <div class="stat-label">Expansion</div>
                  <div class="stat-value">${formatPosture(metrics.expansion_posture)} (${metrics.expansion_posture.toFixed(2)})</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">War</div>
                  <div class="stat-value">${formatPosture(metrics.war_posture)} (${metrics.war_posture.toFixed(2)})</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">Development</div>
                  <div class="stat-value">${formatPosture(metrics.development_posture)} (${metrics.development_posture.toFixed(2)})</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">Insularity</div>
                  <div class="stat-value">${formatPosture(metrics.insularity)} (${metrics.insularity.toFixed(2)})</div>
                </div>
              </div>
              <div class="region-focus-actions">
                <button type="button" class="secondary" id="faction-focus-back">Back To Map</button>
              </div>
            </div>
            <article class="inspector-card region-focus-event-card">
              <h4 class="inspector-title">Current Turn Faction Events</h4>
              <div class="metric-line"><strong>${snapshot.turn_label}:</strong> events involving this faction directly are shown here.</div>
              <div class="region-event-list">${factionEventsMarkup}</div>
            </article>
          </div>
        </section>
        <section class="region-focus-grid">
          <article class="inspector-card prominent">
            <div class="card-header">
              <h4 class="inspector-title">Civilizational Age</h4>
              <span class="pill" style="background:${civilizationalStageColor}; color:white;">${escapeHtml(civilizationalStage.label)}</span>
            </div>
            <p class="summary-copy">${escapeHtml(civilizationalStage.summary)}</p>
            <div class="metric-line"><strong>Years in stage:</strong> Year ${civilizationalStageTurns} of this age</div>
            <div class="cycle-meter-grid">${cycleMetricsMarkup}</div>
            ${revivalNote}
          </article>
          <article class="inspector-card prominent">
            <h4 class="inspector-title">Realm Snapshot</h4>
            <div class="metric-strip">
              <div class="metric-block">
                <div class="metric-caption">Base Income</div>
                <div class="metric-number">${Number(metrics.base_income || 0).toFixed(0)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Nominal Income</div>
                <div class="metric-number">${Number(metrics.nominal_income || 0).toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Maintenance</div>
                <div class="metric-number">${Number(metrics.maintenance || 0).toFixed(0)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Total Surplus</div>
                <div class="metric-number">${Number(metrics.total_surplus || 0).toFixed(2)}</div>
              </div>
            </div>
            <div class="metric-line"><strong>Realm Structure:</strong> Homeland ${metrics.homeland_regions} / Core ${metrics.core_regions} / Frontier ${metrics.frontier_regions}</div>
            <div class="metric-line"><strong>Dynasty:</strong> ${escapeHtml(dynastyName)} | ruler ${escapeHtml(rulerName)} | heir ${escapeHtml(heirName)}</div>
            <div class="metric-line"><strong>Succession:</strong> legitimacy ${(legitimacy * 100).toFixed(0)}% | prestige ${(prestige * 100).toFixed(0)}% | regency ${regencyTurns} | crisis ${successionCrisisTurns} | claimant pressure ${(claimantPressure * 100).toFixed(0)}%</div>
            <div class="metric-line"><strong>Elite Blocs:</strong> strongest ${escapeHtml(metrics.strongest_elite_bloc_label || faction.strongest_elite_bloc_label || "None")} | alienated ${escapeHtml(metrics.alienated_elite_bloc_label || faction.alienated_elite_bloc_label || "None")} | pressure ${Number(metrics.elite_unrest_pressure || faction.elite_unrest_pressure || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Ideology:</strong> ${escapeHtml(metrics.dominant_ideology_label || faction.dominant_ideology_label || "Customary Pluralism")} | cohesion ${Number((metrics.ideology_cohesion ?? faction.ideology_cohesion ?? 0) * 100).toFixed(0)}% | radicalism ${Number((metrics.ideology_radicalism ?? faction.ideology_radicalism ?? 0) * 100).toFixed(0)}% | model ${escapeHtml(metrics.legitimacy_model || faction.legitimacy_model || "customary")}</div>
            <div class="metric-line"><strong>Religion:</strong> ${escapeHtml(officialReligion)} | sacred sites ${sacredSitesControlled} / ${totalSacredSites} | religious legitimacy ${(religiousLegitimacy * 100).toFixed(0)}%</div>
            <div class="metric-line"><strong>Cult Politics:</strong> clergy ${(clergySupport * 100).toFixed(0)}% | tolerance ${(religiousTolerance * 100).toFixed(0)}% | zeal ${(religiousZeal * 100).toFixed(0)}% | state cult ${(stateCultStrength * 100).toFixed(0)}% | reform pressure ${(reformPressure * 100).toFixed(0)}%</div>
            <div class="metric-line"><strong>Hierarchy:</strong> Overlord ${escapeHtml(metrics.overlord || "None")} | Top tributary ${escapeHtml(metrics.top_tributary || "None")} | Tributaries ${Number(metrics.tributary_count || 0)} (${Number(metrics.vassal_count || 0)} vassals)</div>
            <div class="metric-line"><strong>Food Stores:</strong> ${Number(metrics.food_stored || 0).toFixed(1)} / ${Number(metrics.food_storage_capacity || 0).toFixed(1)} | +${Number(metrics.food_produced || 0).toFixed(1)} / -${Number(metrics.food_consumption || 0).toFixed(1)}</div>
            <div class="metric-line"><strong>Food Pressure:</strong> Balance ${Number(metrics.food_balance || 0).toFixed(1)} / Deficit ${Number(metrics.food_deficit || 0).toFixed(1)} / Waste ${Number((metrics.food_spoilage || 0) + (metrics.food_overflow || 0)).toFixed(1)}</div>
            <div class="metric-line"><strong>Shock Ecology:</strong> Exposure ${Number(metrics.shock_exposure || faction.shock_exposure || 0).toFixed(2)} / Resilience ${Number(metrics.shock_resilience || faction.shock_resilience || 0).toFixed(2)} | Famine ${Number(metrics.famine_pressure || faction.famine_pressure || 0).toFixed(2)} / Epidemic ${Number(metrics.epidemic_pressure || faction.epidemic_pressure || 0).toFixed(2)} / Trade Collapse ${Number(metrics.trade_collapse_exposure || faction.trade_collapse_exposure || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Military Institution:</strong> Forces ${Number(metrics.standing_forces || faction.standing_forces || 0).toFixed(1)} / Manpower ${Number(metrics.manpower_pool || faction.manpower_pool || 0).toFixed(1)} of ${Number(metrics.manpower_capacity || faction.manpower_capacity || 0).toFixed(1)} | quality ${Number(metrics.army_quality || faction.army_quality || 0).toFixed(2)} / readiness ${Number(metrics.military_readiness || faction.military_readiness || 0).toFixed(2)} | logistics ${Number(metrics.logistics_capacity || faction.logistics_capacity || 0).toFixed(1)} range ${Number(metrics.logistics_radius || faction.logistics_radius || 0).toFixed(1)} / navy ${Number(metrics.naval_power || faction.naval_power || 0).toFixed(1)}</div>
            <div class="metric-line"><strong>Campaign Supply:</strong> Draw ${Number(metrics.campaign_supply_draw || faction.campaign_supply_draw || 0).toFixed(2)} / crisis ${Number(metrics.campaign_supply_crisis || faction.campaign_supply_crisis || 0).toFixed(2)} | weapon quality ${Number(metrics.weapons_quality_bonus || faction.weapons_quality_bonus || 0).toFixed(2)} | cost pressure ${Number(metrics.campaign_cost_pressure || faction.campaign_cost_pressure || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Migration:</strong> In ${Number(metrics.migration_inflow || 0).toFixed(0)} / Out ${Number(metrics.migration_outflow || 0).toFixed(0)} | Refugees ${Number(metrics.refugee_inflow || 0).toFixed(0)} in / ${Number(metrics.refugee_outflow || 0).toFixed(0)} out | Frontier settlers ${Number(metrics.frontier_settlers || 0).toFixed(0)}</div>
            <div class="metric-line"><strong>Social Form:</strong> ${escapeHtml(formatSocialForm(socialForm))} | homeland ${escapeHtml(homelandRegion || "None")} | appeal ${homelandAppeal.toFixed(2)}</div>
            <div class="metric-line"><strong>Band Mobility:</strong> pressure ${migrationPressure.toFixed(2)} | roaming years ${bandRoamingTurns} | settled years ${bandSettledTurns} | cooldown ${migrationCooldownTurns} | last ${escapeHtml(lastMigrationReason)}</div>
            <div class="metric-line"><strong>Homeland Search:</strong> best ${escapeHtml(bestHomelandCandidate || "None")} (${bestHomelandAppeal.toFixed(2)}) | explored ${exploredRegions.length ? exploredRegions.map((region) => escapeHtml(region)).join(", ") : "None"}</div>
            <div class="metric-line"><strong>Nomadic Identity:</strong> regions ${identityRegions.length ? identityRegions.map((region) => escapeHtml(region)).join(", ") : "None"} | fragmentation ${fragmentationPressure.toFixed(2)}</div>
            <div class="metric-line"><strong>Administration:</strong> Capacity ${Number(metrics.administrative_capacity || 0).toFixed(2)} / Load ${Number(metrics.administrative_load || 0).toFixed(2)} | Efficiency ${Number((metrics.administrative_efficiency || 0) * 100).toFixed(0)}% | Reach ${Number((metrics.administrative_reach || 0) * 100).toFixed(0)}%</div>
            <div class="metric-line"><strong>Overextension:</strong> ${Number(metrics.administrative_overextension || 0).toFixed(2)} | Penalty ${Number(metrics.administrative_overextension_penalty || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Trade Warfare:</strong> Damage ${Number(metrics.trade_warfare_damage || 0).toFixed(2)} | Blockade losses ${Number(metrics.trade_blockade_losses || 0).toFixed(2)} | Corridor exposure ${Number((metrics.trade_corridor_exposure || 0) * 100).toFixed(0)}%</div>
            <div class="metric-line"><strong>Tribute Flow:</strong> Income ${Number(metrics.tribute_income || 0).toFixed(2)} | Paid ${Number(metrics.tribute_paid || 0).toFixed(2)}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Ethnic Distribution</h4>
            <div class="metric-strip">
              <div class="metric-block">
                <div class="metric-caption">Primary</div>
                <div class="metric-number">${escapeHtml(faction.primary_ethnicity || "Unknown")}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Claim Peoples</div>
                <div class="metric-number">${Number((faction.ethnic_claims || []).length)}</div>
              </div>
            </div>
            <div class="metric-line"><strong>Realm Population Mix:</strong> ${factionEthnicDistributionText}</div>
            <div class="metric-line"><strong>Ethnic Claims:</strong> ${(faction.ethnic_claims || []).length ? faction.ethnic_claims.map((ethnicity) => escapeHtml(ethnicity)).join(", ") : "None"}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Resource Position</h4>
            <div class="metric-line"><strong>Economic Identity:</strong> ${escapeHtml(metrics.economic_identity || faction.economic_identity || "adaptive")}${(metrics.economic_identity_secondary || faction.economic_identity_secondary) ? ` / ${escapeHtml(metrics.economic_identity_secondary || faction.economic_identity_secondary)}` : ""}</div>
            <div class="metric-line"><strong>Access:</strong> Grain ${Number(metrics.grain_access || 0).toFixed(2)} / Livestock ${Number(metrics.livestock_access || 0).toFixed(2)} / Timber ${Number(metrics.timber_access || 0).toFixed(2)} / Horses ${Number(metrics.horse_access || 0).toFixed(2)} / Copper ${Number(metrics.copper_access || 0).toFixed(2)} / Iron ${Number(metrics.iron_access || 0).toFixed(2)} / Gold ${Number(metrics.gold_access || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Commerce:</strong> Salt ${Number(metrics.salt_access || 0).toFixed(2)} / Textiles ${Number(metrics.textiles_access || 0).toFixed(2)} / Merchant capacity ${Number(metrics.merchant_capacity || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Gross Output:</strong> Grain ${Number(metrics.gross_grain_output || 0).toFixed(2)} / Horses ${Number(metrics.gross_horse_output || 0).toFixed(2)} / Copper ${Number(metrics.gross_copper_output || 0).toFixed(2)} / Iron ${Number(metrics.gross_iron_output || 0).toFixed(2)} / Gold ${Number(metrics.gross_gold_output || 0).toFixed(2)} / Stone ${Number(metrics.gross_stone_output || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Isolated Output:</strong> Grain ${Number(metrics.isolated_grain_output || 0).toFixed(2)} / Horses ${Number(metrics.isolated_horse_output || 0).toFixed(2)} / Copper ${Number(metrics.isolated_copper_output || 0).toFixed(2)} / Iron ${Number(metrics.isolated_iron_output || 0).toFixed(2)} / Gold ${Number(metrics.isolated_gold_output || 0).toFixed(2)} / Stone ${Number(metrics.isolated_stone_output || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Produced Goods:</strong> Tools ${Number(metrics.tools_output || 0).toFixed(2)} / Iron Goods ${Number(metrics.iron_goods_output || 0).toFixed(2)} / Weapons ${Number(metrics.weapons_output || 0).toFixed(2)} / Provisions ${Number(metrics.provisions_output || 0).toFixed(2)} / Crafted ${Number(metrics.crafted_goods_output || 0).toFixed(2)} / Ships ${Number(metrics.ships_output || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Stockpiles:</strong> Grain ${Number(metrics.grain_stockpile || 0).toFixed(2)} / Copper ${Number(metrics.copper_stockpile || 0).toFixed(2)} / Iron ${Number(metrics.iron_stockpile || 0).toFixed(2)} / Salt ${Number(metrics.salt_stockpile || 0).toFixed(2)} / Weapons ${Number(metrics.weapons_stockpile || 0).toFixed(2)} / Provisions ${Number(metrics.provisions_stockpile || 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Prices:</strong> Grain ${Number(metrics.grain_price || 1).toFixed(2)} / Copper ${Number(metrics.copper_price || 1).toFixed(2)} / Iron ${Number(metrics.iron_price || 1).toFixed(2)} / Salt ${Number(metrics.salt_price || 1).toFixed(2)} / Textiles ${Number(metrics.textiles_price || 1).toFixed(2)}</div>
            <div class="metric-line"><strong>Shortages:</strong> Food ${Number(metrics.food_shortage || 0).toFixed(2)} / Mobility ${Number(metrics.mobility_shortage || 0).toFixed(2)} / Metal ${Number(metrics.metal_shortage || 0).toFixed(2)} / Construction ${Number(metrics.construction_shortage || 0).toFixed(2)} / Iron ${Number(metrics.iron_shortage || 0).toFixed(2)} / Salt ${Number(metrics.salt_shortage || 0).toFixed(2)} / Textiles ${Number(metrics.textiles_shortage || 0).toFixed(2)}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Diplomacy And Pressure</h4>
            <div class="metric-line"><strong>Top Ally:</strong> ${escapeHtml(metrics.top_ally || "None")}</div>
            <div class="metric-line"><strong>Top Rival:</strong> ${escapeHtml(metrics.top_rival || "None")}</div>
            <div class="metric-line"><strong>Overlord / Tributary:</strong> ${metrics.overlord ? escapeHtml(metrics.overlord) : "None"} / ${metrics.top_tributary ? `${escapeHtml(metrics.top_tributary)} (${Number((metrics.top_tributary_share || 0) * 100).toFixed(0)}%)` : "None"}</div>
            <div class="metric-line"><strong>Claim Dispute:</strong> ${metrics.top_claim_dispute ? `${escapeHtml(metrics.top_claim_dispute)} (${Number(metrics.top_claim_dispute_regions || 0)} regions)` : "None"}</div>
            <div class="metric-line"><strong>Diplomacy Counts:</strong> A${metrics.alliance_count || 0} / T${metrics.truce_count || 0} / P${metrics.pact_count || 0} / R${metrics.rival_count || 0} / S${metrics.tributary_count || 0} / C${metrics.claim_dispute_count || 0}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Doctrine Evolution</h4>
            <div class="metric-line"><strong>Opening Doctrine:</strong> ${formatDoctrineLabel(history[0]?.doctrine_label)}</div>
            <div class="metric-line"><strong>Current Doctrine:</strong> ${formatDoctrineLabel(metrics.doctrine_label)}</div>
            <div class="metric-line"><strong>Shifts So Far:</strong> ${doctrineShifts.length}</div>
            <div class="region-event-list">${doctrineHistoryMarkup}</div>
          </article>
        </section>
      `;

      document.getElementById("faction-focus-back")?.addEventListener("click", () => {
        state.playbackTab = "map";
        syncPlaybackPanels();
        renderPlaybackTabs();
      });
    }

    function renderDoctrinePanel(snapshot) {
      const previousSnapshot = state.currentTurn > 0 ? data.snapshots[state.currentTurn - 1] : null;
      const currentMetrics = snapshot.metrics ? snapshot.metrics.factions : null;
      const previousMetrics = previousSnapshot && previousSnapshot.metrics
        ? previousSnapshot.metrics.factions
        : null;

      doctrinePanel.innerHTML = data.factions.map((faction) => {
        const metrics = currentMetrics ? currentMetrics[faction.name] : null;
        const previous = previousMetrics ? previousMetrics[faction.name] : null;

        if (!metrics) {
          return `
            <article class="summary-card">
              <div class="card-header">
                <strong>${escapeHtml(faction.display_name || faction.name)}</strong>
                <span class="pill" style="background:${faction.color}22; color:${faction.color};">Forming</span>
              </div>
              <div class="subtle">${escapeHtml(faction.homeland_identity)} homeland</div>
              <p class="summary-copy">Doctrine is still forming from the starting terrain before the first turn resolves.</p>
            </article>
          `;
        }

        const doctrineShift = previous && previous.doctrine_label !== metrics.doctrine_label
          ? `<div class="event-meta">Shifted from ${escapeHtml(previous.doctrine_label)} on the previous turn.</div>`
          : "";
        const polityStatus = faction.is_rebel
          ? (
              (faction.proto_state
                ? (faction.rebel_conflict_type === "civil_war"
                    ? "Proto-state civil-war claimant"
                    : "Proto-state rebellion")
                : (faction.rebel_conflict_type === "civil_war"
                    ? `${escapeHtml(faction.government_type || "Council Realm")} claimant`
                    : `${escapeHtml(faction.government_type || "Council Realm")} successor`))
              + (faction.origin_faction ? ` from ${escapeHtml(getFactionDisplayName(faction.origin_faction))}` : "")
            )
          : "Established faction";
        const rebelLifecycle = faction.is_rebel
          ? `
              <div class="detail-row">
                <div class="detail-label">Rebel Age</div>
                <div class="detail-value">${Number(faction.rebel_age || 0)} turn${Number(faction.rebel_age || 0) === 1 ? "" : "s"}</div>
              </div>
              <div class="detail-row">
                <div class="detail-label">Independence</div>
                <div class="detail-value">${Number(faction.independence_score || 0).toFixed(1)}</div>
              </div>
            `
          : "";

        return `
          <article class="summary-card">
            <div class="card-header">
              <div>
                <strong>${escapeHtml(faction.display_name || faction.name)}</strong>
                <p class="panel-note">${polityStatus}</p>
              </div>
              <span class="pill" style="background:${faction.color}22; color:${faction.color};">${escapeHtml(metrics.doctrine_label)}</span>
            </div>
            ${doctrineShift}
            <div class="detail-section">
              <div class="detail-section-title">Identity</div>
              <div class="detail-grid detail-grid-two">
                <div class="detail-row">
                  <div class="detail-label">Tier / Government</div>
                  <div class="detail-value">${escapeHtml(faction.polity_tier || "tribe")} / ${escapeHtml(faction.government_form || "council")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Social Form</div>
                  <div class="detail-value">${escapeHtml(formatSocialForm(socialForm))}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Camp Region</div>
                  <div class="detail-value">${escapeHtml(campRegion || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Tribalization</div>
                  <div class="detail-value">${Math.round(tribalizationProgress * 100)}% / ${bandSettledTurns} settled years</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Primary Ethnicity</div>
                  <div class="detail-value">${escapeHtml(faction.primary_ethnicity || "Unknown")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Homeland</div>
                  <div class="detail-value">${escapeHtml(homelandRegion || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Homeland Appeal</div>
                  <div class="detail-value">${homelandAppeal.toFixed(2)} / best ${escapeHtml(bestHomelandCandidate || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Terrain Identity</div>
                  <div class="detail-value">${escapeHtml(metrics.terrain_identity)}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Climate Identity</div>
                  <div class="detail-value">${escapeHtml(metrics.climate_identity || faction.climate_identity || "Temperate")}</div>
                </div>
                ${rebelLifecycle}
              </div>
            </div>
            <div class="detail-section">
              <div class="detail-section-title">Pressure Map</div>
              <div class="detail-grid detail-grid-two">
                <div class="detail-row">
                  <div class="detail-label">Top Ally</div>
                  <div class="detail-value">${escapeHtml(metrics.top_ally || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Top Rival</div>
                  <div class="detail-value">${escapeHtml(metrics.top_rival || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Claim Dispute</div>
                  <div class="detail-value">
                    ${
                      metrics.top_claim_dispute
                        ? `${escapeHtml(metrics.top_claim_dispute)} (${Number(metrics.top_claim_dispute_regions || 0)} region${Number(metrics.top_claim_dispute_regions || 0) === 1 ? "" : "s"})`
                        : "None"
                    }
                  </div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Tier Tension</div>
                  <div class="detail-value">
                    ${
                      metrics.top_polity_tension
                        ? `${escapeHtml(getFactionDisplayName(metrics.top_polity_tension))} (${metrics.top_polity_tension_reason === "peer_state_rivalry" ? "peer rival" : "status gap"})`
                        : "None"
                    }
                  </div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Regime Tension</div>
                  <div class="detail-value">
                    ${
                      metrics.top_regime_tension
                        ? `${escapeHtml(getFactionDisplayName(metrics.top_regime_tension))} (${metrics.top_regime_tension_reason === "civil_war_legitimacy" ? "legitimacy struggle" : "regime split"})`
                        : "None"
                    }
                  </div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Regime Accord</div>
                  <div class="detail-value">
                    ${
                      metrics.top_regime_accommodation
                        ? `${escapeHtml(getFactionDisplayName(metrics.top_regime_accommodation))} (${metrics.top_regime_accommodation_reason === "same_people_accord" ? "same-people accord" : (metrics.top_regime_accommodation_reason === "legitimacy_accommodation" ? "negotiated channel" : "diplomatic restraint")})`
                        : "None"
                    }
                  </div>
                </div>
              </div>
            </div>
            <div class="detail-section">
              <div class="detail-section-title">Realm</div>
              <div class="detail-grid detail-grid-two">
                <div class="detail-row">
                  <div class="detail-label">Diplomacy</div>
                  <div class="detail-value">A${metrics.alliance_count || 0} / T${metrics.truce_count || 0} / P${metrics.pact_count || 0} / R${metrics.rival_count || 0} / S${metrics.tributary_count || 0} / C${metrics.claim_dispute_count || 0} / G${metrics.regime_tension_count || 0} / O${metrics.regime_accommodation_count || 0}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Realm Structure</div>
                  <div class="detail-value">H${metrics.homeland_regions} / C${metrics.core_regions} / F${metrics.frontier_regions}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Urban Network</div>
                  <div class="detail-value">${escapeHtml(faction.capital_region_display || "None")} / ${Number(faction.urban_network_value || 0).toFixed(2)} / ${escapeHtml(faction.urban_specialization_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Population</div>
                  <div class="detail-value">${Number(metrics.population || 0).toLocaleString()}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Total Surplus</div>
                  <div class="detail-value">${Number(metrics.total_surplus || 0).toFixed(2)}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Food Stores</div>
                  <div class="detail-value">${Number(metrics.food_stored || 0).toFixed(1)} / ${Number(metrics.food_storage_capacity || 0).toFixed(1)} | +${Number(metrics.food_produced || 0).toFixed(1)} / -${Number(metrics.food_consumption || 0).toFixed(1)}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Food Pressure</div>
                  <div class="detail-value">Balance ${Number(metrics.food_balance || 0).toFixed(1)} / Deficit ${Number(metrics.food_deficit || 0).toFixed(1)} / Waste ${Number((metrics.food_spoilage || 0) + (metrics.food_overflow || 0)).toFixed(1)}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Resource Access</div>
                  <div class="detail-value">${escapeHtml(faction.resource_access_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Gross Output</div>
                  <div class="detail-value">${escapeHtml(faction.resource_gross_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Isolated Output</div>
                  <div class="detail-value">${escapeHtml(faction.resource_isolated_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Produced Goods</div>
                  <div class="detail-value">${escapeHtml(faction.produced_goods_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Stockpiles</div>
                  <div class="detail-value">${escapeHtml(faction.resource_stockpile_summary || "None")} / ${escapeHtml(faction.produced_good_stockpile_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Prices</div>
                  <div class="detail-value">${escapeHtml(faction.resource_price_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Shortages</div>
                  <div class="detail-value">${escapeHtml(faction.resource_shortage_summary || "None")}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Trade Income</div>
                  <div class="detail-value">${Number(faction.trade_income || 0).toFixed(2)} / Transit ${Number(faction.trade_transit_value || 0).toFixed(2)} / Foreign ${Number(faction.trade_foreign_income || 0).toFixed(2)}</div>
                </div>
                <div class="detail-row">
                  <div class="detail-label">Trade Risk</div>
                  <div class="detail-value">Imports ${Number((faction.trade_import_dependency || 0) * 100).toFixed(0)}% / Exposure ${Number((faction.trade_corridor_exposure || 0) * 100).toFixed(0)}% / Foreign flow ${Number(faction.trade_foreign_imported_flow || 0).toFixed(2)}</div>
                </div>
              </div>
            </div>
            <div class="detail-section">
              <div class="detail-section-title">Posture</div>
              <div class="stat-grid compact">
                <div class="stat-chip">
                  <div class="stat-label">Expansion</div>
                  <div class="stat-value">${formatPosture(metrics.expansion_posture)} (${metrics.expansion_posture.toFixed(2)})</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">War</div>
                  <div class="stat-value">${formatPosture(metrics.war_posture)} (${metrics.war_posture.toFixed(2)})</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">Development</div>
                  <div class="stat-value">${formatPosture(metrics.development_posture)} (${metrics.development_posture.toFixed(2)})</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">Insularity</div>
                  <div class="stat-value">${formatPosture(metrics.insularity)} (${metrics.insularity.toFixed(2)})</div>
                </div>
              </div>
            </div>
          </article>
        `;
      }).join("");
    }
