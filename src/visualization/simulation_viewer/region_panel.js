/* Plain language: Show the selected region and its recent history.
 * Technical role: Populate region details and event cards from the active snapshot and selection. */
    function renderRegionDetail(snapshot) {
      const selected = getSelectedRegionContext(snapshot);
      if (!selected) {
        regionDetail.innerHTML = `<strong>No Region Selected</strong><p class="summary-copy">Click a region on the map to inspect its terrain, resources, and development.</p>`;
        return;
      }

      const {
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
      } = selected;

      regionDetail.innerHTML = `
        <div class="card-header">
          <div>
            <strong>${escapeHtml(regionSnapshot.display_name || staticRegion.display_name || regionName)}</strong>
            <p class="panel-note">${escapeHtml(regionSnapshot.terrain_label || staticRegion.terrain_label || "Plains")} terrain, ${escapeHtml(regionSnapshot.climate_label || staticRegion.climate_label || "Temperate")} climate.</p>
            ${seasonalTerrainNote ? `<p class="panel-note">${escapeHtml(seasonalTerrainNote)}</p>` : ""}
          </div>
          <span class="pill" style="background:${ownerColor}22; color:${ownerColor};">${escapeHtml(ownerText)}</span>
        </div>
        <div class="detail-section">
          <div class="detail-section-title">Identity</div>
          <div class="detail-grid detail-grid-two">
            <div class="detail-row">
              <div class="detail-label">Region Code</div>
              <div class="detail-value">${escapeHtml(regionName)}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Homeland Of</div>
              <div class="detail-value">${escapeHtml(regionSnapshot.homeland_faction_id || "None")}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Owner</div>
              <div class="detail-value">${escapeHtml(ownerText)}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Founding Name</div>
              <div class="detail-value">${foundingText}</div>
            </div>
          </div>
        </div>
        <div class="detail-section">
          <div class="detail-section-title">Land And People</div>
          <div class="detail-grid detail-grid-two">
            <div class="detail-row">
              <div class="detail-label">Terrain</div>
              <div class="detail-value">
                <span class="terrain-chip" style="background:${getTerrainColor(regionSnapshot.terrain_tags || staticRegion.terrain_tags)}; display:inline-block; margin-right:8px; vertical-align:middle;"></span>
                ${escapeHtml(regionSnapshot.terrain_label || staticRegion.terrain_label)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Climate</div>
              <div class="detail-value">
                <span class="terrain-chip" style="background:${getClimateColor(regionSnapshot.climate || staticRegion.climate)}; display:inline-block; margin-right:8px; vertical-align:middle;"></span>
                ${escapeHtml(regionSnapshot.climate_label || staticRegion.climate_label || "Temperate")}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Seasonal Terrain</div>
              <div class="detail-value">${escapeHtml(seasonalTerrainNote || "No special seasonal terrain pressure right now.")}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Settlement</div>
              <div class="detail-value">${escapeHtml(regionSnapshot.settlement_level || staticRegion.settlement_level || "wild")}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Urban Role</div>
              <div class="detail-value">
                ${escapeHtml(regionSnapshot.urban_specialization_label || staticRegion.urban_specialization_label || "None")}
                / Network ${Number(regionSnapshot.urban_network_value ?? staticRegion.urban_network_value ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Dominant Ethnicity</div>
              <div class="detail-value">${escapeHtml(regionSnapshot.dominant_ethnicity || staticRegion.dominant_ethnicity || "None")}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Ruling Affinity</div>
              <div class="detail-value">
                ${Number((regionSnapshot.ruling_ethnic_affinity ?? staticRegion.ruling_ethnic_affinity ?? 0) * 100).toFixed(0)}%
                ${(regionSnapshot.owner_primary_ethnicity || staticRegion.owner_primary_ethnicity) ? ` (${
                  escapeHtml(regionSnapshot.owner_primary_ethnicity || staticRegion.owner_primary_ethnicity)
                })` : ""}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Ethnic Claims</div>
              <div class="detail-value">${claimsText}</div>
            </div>
          </div>
        </div>
        <div class="detail-section">
          <div class="detail-section-title">Economy And Stability</div>
          <div class="detail-grid detail-grid-two">
            <div class="detail-row">
              <div class="detail-label">Taxable / Legacy</div>
              <div class="detail-value">
                ${Number(regionSnapshot.taxable_value ?? staticRegion.taxable_value ?? 0).toFixed(2)}
                / R${regionSnapshot.resources}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Resource Base</div>
              <div class="detail-value">${escapeHtml(regionSnapshot.resource_profile || staticRegion.resource_profile || "None")}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Population</div>
              <div class="detail-value">${Number(regionSnapshot.population || staticRegion.population || 0).toLocaleString()}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Surplus</div>
              <div class="detail-value">
                ${Number(regionSnapshot.surplus ?? staticRegion.surplus ?? 0).toFixed(2)}
                (${escapeHtml(regionSnapshot.surplus_label || staticRegion.surplus_label || "stable")})
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Capacity / Pressure</div>
              <div class="detail-value">
                ${Number(regionSnapshot.productive_capacity ?? staticRegion.productive_capacity ?? 0).toFixed(2)}
                / ${Number(regionSnapshot.population_pressure ?? staticRegion.population_pressure ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Raw / Retained</div>
              <div class="detail-value">
                ${escapeHtml(regionSnapshot.resource_output_summary || staticRegion.resource_output_summary || "None")}
                / ${escapeHtml(regionSnapshot.resource_retained_output_summary || staticRegion.resource_retained_output_summary || "None")}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Routed / Monetized</div>
              <div class="detail-value">
                ${escapeHtml(regionSnapshot.resource_routed_output_summary || staticRegion.resource_routed_output_summary || regionSnapshot.resource_output_summary || staticRegion.resource_output_summary || "None")}
                / ${Number(regionSnapshot.resource_monetized_value ?? staticRegion.resource_monetized_value ?? regionSnapshot.taxable_value ?? staticRegion.taxable_value ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Trade Role</div>
              <div class="detail-value">
                ${escapeHtml(regionSnapshot.trade_route_role || staticRegion.trade_route_role || "local")}
                / Bonus ${Number(regionSnapshot.trade_value_bonus ?? staticRegion.trade_value_bonus ?? 0).toFixed(2)}
                / Throughput ${Number(regionSnapshot.trade_throughput ?? staticRegion.trade_throughput ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Development</div>
              <div class="detail-value">
                Infra ${Number(regionSnapshot.infrastructure_level ?? staticRegion.infrastructure_level ?? 0).toFixed(2)}
                / Road ${Number(regionSnapshot.road_level ?? staticRegion.road_level ?? 0).toFixed(2)}
                / Granary ${Number(regionSnapshot.granary_level ?? staticRegion.granary_level ?? 0).toFixed(2)}
                / Store ${Number(regionSnapshot.storehouse_level ?? staticRegion.storehouse_level ?? 0).toFixed(2)}
                / Market ${Number(regionSnapshot.market_level ?? staticRegion.market_level ?? 0).toFixed(2)}
                / Irrig. ${Number(regionSnapshot.irrigation_level ?? staticRegion.irrigation_level ?? 0).toFixed(2)}
                / Pasture ${Number(regionSnapshot.pasture_level ?? staticRegion.pasture_level ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Sites</div>
              <div class="detail-value">
                Logging ${Number(regionSnapshot.logging_camp_level ?? staticRegion.logging_camp_level ?? 0).toFixed(2)}
                / Agri ${Number(regionSnapshot.agriculture_level ?? staticRegion.agriculture_level ?? 0).toFixed(2)}
                / Copper ${Number(regionSnapshot.copper_mine_level ?? staticRegion.copper_mine_level ?? 0).toFixed(2)}
                / Iron ${Number(regionSnapshot.iron_mine_level ?? staticRegion.iron_mine_level ?? 0).toFixed(2)}
                / Gold ${Number(regionSnapshot.gold_mine_level ?? staticRegion.gold_mine_level ?? 0).toFixed(2)}
                / Quarry ${Number(regionSnapshot.stone_quarry_level ?? staticRegion.stone_quarry_level ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Local Food</div>
              <div class="detail-value">
                ${Number(regionSnapshot.food_stored ?? staticRegion.food_stored ?? 0).toFixed(1)}
                / ${Number(regionSnapshot.food_storage_capacity ?? staticRegion.food_storage_capacity ?? 0).toFixed(1)}
                | +${Number(regionSnapshot.food_produced ?? staticRegion.food_produced ?? 0).toFixed(1)}
                / -${Number(regionSnapshot.food_consumption ?? staticRegion.food_consumption ?? 0).toFixed(1)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Food Outcome</div>
              <div class="detail-value">
                Balance ${Number(regionSnapshot.food_balance ?? staticRegion.food_balance ?? 0).toFixed(1)}
                / Deficit ${Number(regionSnapshot.food_deficit ?? staticRegion.food_deficit ?? 0).toFixed(1)}
                / Waste ${Number(((regionSnapshot.food_spoilage ?? staticRegion.food_spoilage ?? 0) + (regionSnapshot.food_overflow ?? staticRegion.food_overflow ?? 0))).toFixed(1)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Route / Isolation</div>
              <div class="detail-value">
                ${(regionSnapshot.resource_route_anchor || staticRegion.resource_route_anchor) ? `${escapeHtml(regionSnapshot.resource_route_anchor || staticRegion.resource_route_anchor)} @ depth ${Number(regionSnapshot.resource_route_depth ?? staticRegion.resource_route_depth ?? 0)} via ${escapeHtml(regionSnapshot.resource_route_mode || staticRegion.resource_route_mode || "land")} / ` : ""}
                ${Number((regionSnapshot.resource_isolation_factor ?? staticRegion.resource_isolation_factor ?? 0) * 100).toFixed(0)}%
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Cost / Bottleneck</div>
              <div class="detail-value">
                ${Number(regionSnapshot.resource_route_cost ?? staticRegion.resource_route_cost ?? 0).toFixed(2)}
                / ${Number((regionSnapshot.resource_route_bottleneck ?? staticRegion.resource_route_bottleneck ?? 0) * 100).toFixed(0)}%
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Route Damage</div>
              <div class="detail-value">
                ${escapeHtml(formatResourceDamage(regionSnapshot.resource_damage || staticRegion.resource_damage || {}))}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Depletion / Recovery / Prices</div>
              <div class="detail-value">
                ${escapeHtml(formatResourceDamage(regionSnapshot.resource_depletion_by_resource || staticRegion.resource_depletion_by_resource || {}))}
                / ${escapeHtml(formatResourceDamage(regionSnapshot.resource_recovery_rate || staticRegion.resource_recovery_rate || {}))}
                / ${escapeHtml(formatResourceDamage(regionSnapshot.resource_prices || staticRegion.resource_prices || {}))}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Integration</div>
              <div class="detail-value">${escapeHtml(regionSnapshot.core_status || "frontier")} (${Number(regionSnapshot.integration_score || 0).toFixed(1)})</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Administration</div>
              <div class="detail-value">
                Capture ${Number((regionSnapshot.administrative_tax_capture ?? staticRegion.administrative_tax_capture ?? 1) * 100).toFixed(0)}%
                / Autonomy ${Number(regionSnapshot.administrative_autonomy ?? staticRegion.administrative_autonomy ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Capital Link</div>
              <div class="detail-value">
                ${escapeHtml(regionSnapshot.capital_connection_mode ?? staticRegion.capital_connection_mode ?? "none")}
                / depth ${regionSnapshot.capital_connection_depth ?? staticRegion.capital_connection_depth ?? "n/a"}
                / cut ${Number(regionSnapshot.capital_disconnection_turns ?? staticRegion.capital_disconnection_turns ?? 0).toFixed(0)}
                / penalty ${Number(regionSnapshot.capital_fragment_penalty ?? staticRegion.capital_fragment_penalty ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Burden / Support</div>
              <div class="detail-value">
                ${Number(regionSnapshot.administrative_burden ?? staticRegion.administrative_burden ?? 0).toFixed(2)}
                / ${Number(regionSnapshot.administrative_support ?? staticRegion.administrative_support ?? 0).toFixed(2)}
                / Dist ${Number(regionSnapshot.administrative_distance ?? staticRegion.administrative_distance ?? 0).toFixed(2)}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Unrest</div>
              <div class="detail-value">
                <span class="terrain-chip" style="background:${getUnrestColor(regionSnapshot)}; display:inline-block; margin-right:8px; vertical-align:middle;"></span>
                ${escapeHtml(getUnrestLabel(regionSnapshot))}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Unrest Event</div>
              <div class="detail-value">
                ${escapeHtml(regionSnapshot.unrest_event_level || "none")}
                ${Number(regionSnapshot.unrest_event_turns_remaining || 0) > 0 ? ` (${Number(regionSnapshot.unrest_event_turns_remaining)} turn${Number(regionSnapshot.unrest_event_turns_remaining) === 1 ? "" : "s"} left)` : ""}
              </div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Regime Agitation</div>
              <div class="detail-value">${agitationText}</div>
            </div>
            <div class="detail-row">
              <div class="detail-label">Neighbors</div>
              <div class="detail-value">${staticRegion.neighbors.length}</div>
            </div>
          </div>
        </div>
        <div class="detail-section">
          <div class="detail-section-title">Focused View</div>
          <button type="button" class="secondary" id="open-region-focus">Open Selected Region Tab</button>
          <p class="panel-note">Switch to a dedicated region view with a miniature portrait and a cleaner data-first layout.</p>
        </div>
      `;

      document.getElementById("open-region-focus")?.addEventListener("click", () => {
        state.playbackTab = "region";
        syncPlaybackPanels();
        renderPlaybackTabs();
        renderSelectedRegionView(snapshot);
      });
    }

    function renderEventCardMarkup(event) {
      const icon = getEventIconData(event.type);
      if (event.type === "unrest_disturbance" || event.type === "unrest_crisis") {
        icon.symbol = "!";
        icon.className = "event-icon-unrest";
        icon.label = "Unrest";
      } else if (event.type === "unrest_secession") {
        icon.symbol = "x";
        icon.className = "event-icon-secession";
        icon.label = "Secession";
      } else if (event.type === "rebel_independence") {
        icon.symbol = "*";
        icon.className = "event-icon-success";
        icon.label = "Independence";
      } else if (event.type === "migration_wave") {
        icon.symbol = ">";
        icon.className = "event-icon-develop";
        icon.label = "Migration";
      } else if (event.type === "refugee_wave") {
        icon.symbol = ">>";
        icon.className = "event-icon-unrest";
        icon.label = "Refugees";
      } else if (
        event.type === "diplomacy_rivalry"
        || event.type === "diplomacy_pact"
        || event.type === "diplomacy_alliance"
        || event.type === "diplomacy_tributary"
        || event.type === "diplomacy_truce"
        || event.type === "diplomacy_truce_end"
        || event.type === "diplomacy_tributary_break"
        || event.type === "diplomacy_break"
      ) {
        icon.symbol = "=";
        icon.className = "event-icon-develop";
        icon.label = "Diplomacy";
      }
      return `
        <article class="event-item">
          <div class="event-header">
            <span class="event-icon ${icon.className}" title="${escapeHtml(icon.label)}">${icon.symbol}</span>
            <strong>${colorizeFactionNames(event.title)}</strong>
          </div>
          <div>${colorizeFactionNames(event.summary)}</div>
          <div class="event-meta">Type: ${escapeHtml(event.type)}${event.region_reference ? ` - Region ${escapeHtml(event.region_reference)}` : ""}${event.terrain_label ? ` - Terrain ${escapeHtml(event.terrain_label)}` : ""}</div>
        </article>
      `;
    }

    function isEventRelatedToFaction(event, factionName) {
      if (!factionName || !event) {
        return false;
      }
      const sponsors = Array.isArray(event.sponsors) ? event.sponsors : [];
      return (
        event.faction === factionName
        || event.defender === factionName
        || event.counterpart === factionName
        || event.origin_faction === factionName
        || event.rebel_faction === factionName
        || event.lead_sponsor === factionName
        || event.restored_faction === factionName
        || sponsors.includes(factionName)
        || event.context?.owner_before === factionName
      );
    }

    function renderSelectedRegionView(snapshot) {
      const selected = getSelectedRegionContext(snapshot);
      if (!selected) {
        selectedRegionView.innerHTML = `
          <article class="summary-card">
            <strong>No Region Selected</strong>
            <p class="summary-copy">Stay in Map View, click a region, and then open this tab for a focused inspection screen.</p>
          </article>
        `;
        return;
      }

      const {
        regionName,
        staticRegion,
        regionSnapshot,
        ownerText,
        ownerColor,
        foundingText,
        nameHistoryText,
        claimsText,
        agitationText,
      } = selected;
      const rawTotal = sumResourceMap(regionSnapshot.resource_output || staticRegion.resource_output);
      const retainedTotal = sumResourceMap(regionSnapshot.resource_retained_output || staticRegion.resource_retained_output);
      const routedTotal = sumResourceMap(regionSnapshot.resource_routed_output || staticRegion.resource_routed_output);
      const monetizedValue = Number(
        regionSnapshot.resource_monetized_value
        ?? staticRegion.resource_monetized_value
        ?? regionSnapshot.taxable_value
        ?? staticRegion.taxable_value
        ?? 0
      );
      const foodWaste = Number(
        (regionSnapshot.food_spoilage ?? staticRegion.food_spoilage ?? 0)
        + (regionSnapshot.food_overflow ?? staticRegion.food_overflow ?? 0)
      );
      const developmentSummary = getDevelopmentOverlayEntries(regionSnapshot, staticRegion)
        .slice(0, 6)
        .map(([label, value]) => `${label} ${value.toFixed(2)}`)
        .join(" / ");
      const routeAnchor = regionSnapshot.resource_route_anchor || staticRegion.resource_route_anchor;
      const routeText = routeAnchor
        ? `${escapeHtml(routeAnchor)} at depth ${Number(regionSnapshot.resource_route_depth ?? staticRegion.resource_route_depth ?? 0)} via ${escapeHtml(regionSnapshot.resource_route_mode || staticRegion.resource_route_mode || "land")}`
        : "Locally anchored";
      const portraitMarkup = buildRegionPortraitSvg(regionName, regionSnapshot, staticRegion, ownerColor);
      const relatedEvents = snapshot.events.filter((event) => event.region === regionName);
      const relatedEventsMarkup = relatedEvents.length
        ? relatedEvents.map((event) => renderEventCardMarkup(event)).join("")
        : `<article class="event-item"><strong>No Region Events</strong><div class="event-meta">Nothing directly affected this region on the current turn.</div></article>`;
      const ethnicComposition = regionSnapshot.ethnic_composition || staticRegion.ethnic_composition || {};
      const ethnicDistributionText = formatEthnicComposition(ethnicComposition, 5);

      selectedRegionView.innerHTML = `
        <section class="region-focus-hero">
          <article class="region-portrait-card">
            <div class="region-portrait-frame">
              ${portraitMarkup}
            </div>
            <p class="region-portrait-caption">
              ${escapeHtml(regionSnapshot.terrain_label || staticRegion.terrain_label || "Plains")}
              in a ${escapeHtml(regionSnapshot.climate_label || staticRegion.climate_label || "Temperate")} climate.
              This vignette is meant to keep the territory in view while the numbers get room to breathe.
            </p>
          </article>
          <div class="region-focus-main-column">
            <div class="region-focus-headline">
              <div class="card-header">
                <div>
                  <p class="settings-label" style="margin:0;">Selected Region</p>
                  <h3 class="region-focus-title">${escapeHtml(regionSnapshot.display_name || staticRegion.display_name || regionName)}</h3>
                </div>
                <span class="pill" style="background:${ownerColor}22; color:${ownerColor};">${escapeHtml(ownerText)}</span>
              </div>
              <p class="region-focus-subtitle">
                ${foundingText} | ${escapeHtml(regionSnapshot.settlement_level || staticRegion.settlement_level || "wild")} settlement |
                dominant ethnicity ${escapeHtml(regionSnapshot.dominant_ethnicity || staticRegion.dominant_ethnicity || "None")}.
              </p>
              <div class="metric-line"><strong>Name strata:</strong><br>${nameHistoryText}</div>
              <div class="region-focus-kpis">
                <div class="stat-chip">
                  <div class="stat-label">Taxable Value</div>
                  <div class="stat-value">${Number(regionSnapshot.taxable_value ?? staticRegion.taxable_value ?? 0).toFixed(2)}</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">Population</div>
                  <div class="stat-value">${Number(regionSnapshot.population || staticRegion.population || 0).toLocaleString()}</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">Food Balance</div>
                  <div class="stat-value">${Number(regionSnapshot.food_balance ?? staticRegion.food_balance ?? 0).toFixed(1)}</div>
                </div>
                <div class="stat-chip">
                  <div class="stat-label">Unrest</div>
                  <div class="stat-value">${escapeHtml(getUnrestLabel(regionSnapshot))}</div>
                </div>
              </div>
              <div class="region-focus-actions">
                <button type="button" class="secondary" id="region-focus-back">Back To Map</button>
                <button type="button" class="secondary" id="region-focus-owner" ${regionSnapshot.owner ? "" : "disabled"}>View Owner Faction</button>
              </div>
            </div>
            <article class="inspector-card region-focus-event-card">
              <h4 class="inspector-title">Current Turn Region Events</h4>
              <div class="metric-line"><strong>${snapshot.turn_label}:</strong> only events directly recorded against this region are shown here.</div>
              <div class="region-event-list">${relatedEventsMarkup}</div>
            </article>
          </div>
        </section>
        <section class="region-focus-grid">
          <article class="inspector-card prominent">
            <h4 class="inspector-title">Economic Pipeline</h4>
            <div class="metric-strip">
              <div class="metric-block">
                <div class="metric-caption">Raw Output</div>
                <div class="metric-number">${rawTotal.toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Retained Output</div>
                <div class="metric-number">${retainedTotal.toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Routed Output</div>
                <div class="metric-number">${routedTotal.toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Monetized Value</div>
                <div class="metric-number">${monetizedValue.toFixed(2)}</div>
              </div>
            </div>
            <div class="metric-line"><strong>Resource Base:</strong> ${escapeHtml(regionSnapshot.resource_profile || staticRegion.resource_profile || "None")}</div>
            <div class="metric-line"><strong>Raw Flow:</strong> ${escapeHtml(regionSnapshot.resource_output_summary || staticRegion.resource_output_summary || "None")}</div>
            <div class="metric-line"><strong>Retained Flow:</strong> ${escapeHtml(regionSnapshot.resource_retained_output_summary || staticRegion.resource_retained_output_summary || "None")}</div>
            <div class="metric-line"><strong>Routed Flow:</strong> ${escapeHtml(regionSnapshot.resource_routed_output_summary || staticRegion.resource_routed_output_summary || regionSnapshot.resource_output_summary || staticRegion.resource_output_summary || "None")}</div>
            <div class="metric-line"><strong>Technology:</strong> ${escapeHtml(regionSnapshot.technology_summary || staticRegion.technology_summary || "None")}</div>
            <div class="metric-line"><strong>Trade Layer:</strong> ${escapeHtml(regionSnapshot.trade_route_role || staticRegion.trade_route_role || "local")} | throughput ${Number(regionSnapshot.trade_throughput ?? staticRegion.trade_throughput ?? 0).toFixed(2)} | trade bonus ${Number(regionSnapshot.trade_value_bonus ?? staticRegion.trade_value_bonus ?? 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Import / Transit:</strong> ${Number(regionSnapshot.trade_import_value ?? staticRegion.trade_import_value ?? 0).toFixed(2)} / ${Number(regionSnapshot.trade_transit_value ?? staticRegion.trade_transit_value ?? 0).toFixed(2)} | disruption ${Number((regionSnapshot.trade_disruption_risk ?? staticRegion.trade_disruption_risk ?? 0) * 100).toFixed(0)}%</div>
            <div class="metric-line"><strong>Trade Warfare:</strong> pressure ${Number(regionSnapshot.trade_warfare_pressure ?? staticRegion.trade_warfare_pressure ?? 0).toFixed(2)} for ${Number(regionSnapshot.trade_warfare_turns ?? staticRegion.trade_warfare_turns ?? 0).toFixed(0)} turn(s) | blockade ${Number(regionSnapshot.trade_blockade_strength ?? staticRegion.trade_blockade_strength ?? 0).toFixed(2)} for ${Number(regionSnapshot.trade_blockade_turns ?? staticRegion.trade_blockade_turns ?? 0).toFixed(0)} turn(s) | denied ${Number(regionSnapshot.trade_value_denied ?? staticRegion.trade_value_denied ?? 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Military Works:</strong> Fort ${Number(regionSnapshot.fortification_level ?? staticRegion.fortification_level ?? 0).toFixed(2)} / Garrison ${Number(regionSnapshot.garrison_strength ?? staticRegion.garrison_strength ?? 0).toFixed(2)} / Logistics ${Number(regionSnapshot.logistics_node_level ?? staticRegion.logistics_node_level ?? 0).toFixed(2)} / Naval Base ${Number(regionSnapshot.naval_base_level ?? staticRegion.naval_base_level ?? 0).toFixed(2)} | damage ${Number(regionSnapshot.military_damage ?? staticRegion.military_damage ?? 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Foreign Gateway:</strong> ${escapeHtml(regionSnapshot.trade_gateway_role || staticRegion.trade_gateway_role || "none")}${(regionSnapshot.trade_foreign_partner || staticRegion.trade_foreign_partner) ? ` with ${escapeHtml(regionSnapshot.trade_foreign_partner || staticRegion.trade_foreign_partner)}` : ""}${(regionSnapshot.trade_foreign_partner_region || staticRegion.trade_foreign_partner_region) ? ` via ${escapeHtml(regionSnapshot.trade_foreign_partner_region || staticRegion.trade_foreign_partner_region)}` : ""} | flow ${Number(regionSnapshot.trade_foreign_flow ?? staticRegion.trade_foreign_flow ?? 0).toFixed(2)} | value ${Number(regionSnapshot.trade_foreign_value ?? staticRegion.trade_foreign_value ?? 0).toFixed(2)}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Food And Population</h4>
            <div class="metric-strip">
              <div class="metric-block">
                <div class="metric-caption">Food Stored</div>
                <div class="metric-number">${Number(regionSnapshot.food_stored ?? staticRegion.food_stored ?? 0).toFixed(1)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Storage Capacity</div>
                <div class="metric-number">${Number(regionSnapshot.food_storage_capacity ?? staticRegion.food_storage_capacity ?? 0).toFixed(1)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Surplus</div>
                <div class="metric-number">${Number(regionSnapshot.surplus ?? staticRegion.surplus ?? 0).toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Pressure</div>
                <div class="metric-number">${Number(regionSnapshot.population_pressure ?? staticRegion.population_pressure ?? 0).toFixed(2)}</div>
              </div>
            </div>
            <div class="metric-line"><strong>Turn Flow:</strong> +${Number(regionSnapshot.food_produced ?? staticRegion.food_produced ?? 0).toFixed(1)} produced / -${Number(regionSnapshot.food_consumption ?? staticRegion.food_consumption ?? 0).toFixed(1)} consumed</div>
            <div class="metric-line"><strong>Outcome:</strong> Balance ${Number(regionSnapshot.food_balance ?? staticRegion.food_balance ?? 0).toFixed(1)} / Deficit ${Number(regionSnapshot.food_deficit ?? staticRegion.food_deficit ?? 0).toFixed(1)} / Waste ${foodWaste.toFixed(1)}</div>
            <div class="metric-line"><strong>Long-Cycle Stress:</strong> ${escapeHtml(regionSnapshot.shock_summary || staticRegion.shock_summary || "None")} | exposure ${Number(regionSnapshot.shock_exposure ?? staticRegion.shock_exposure ?? 0).toFixed(2)} / resilience ${Number(regionSnapshot.shock_resilience ?? staticRegion.shock_resilience ?? 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Ecology:</strong> soil ${Number(regionSnapshot.soil_health ?? staticRegion.soil_health ?? 1).toFixed(2)} / ecosystem ${Number(regionSnapshot.ecological_integrity ?? staticRegion.ecological_integrity ?? 1).toFixed(2)} / disease ${Number(regionSnapshot.disease_burden ?? staticRegion.disease_burden ?? 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Productive Capacity:</strong> ${Number(regionSnapshot.productive_capacity ?? staticRegion.productive_capacity ?? 0).toFixed(2)} (${escapeHtml(regionSnapshot.surplus_label || staticRegion.surplus_label || "stable")})</div>
            <div class="metric-line"><strong>Migration:</strong> In ${Number(regionSnapshot.migration_inflow ?? staticRegion.migration_inflow ?? 0).toFixed(0)} / Out ${Number(regionSnapshot.migration_outflow ?? staticRegion.migration_outflow ?? 0).toFixed(0)} | Refugees ${Number(regionSnapshot.refugee_inflow ?? staticRegion.refugee_inflow ?? 0).toFixed(0)} in / ${Number(regionSnapshot.refugee_outflow ?? staticRegion.refugee_outflow ?? 0).toFixed(0)} out | Frontier settlers ${Number(regionSnapshot.frontier_settler_inflow ?? staticRegion.frontier_settler_inflow ?? 0).toFixed(0)}</div>
            <div class="metric-line"><strong>Migration Push / Pull:</strong> pressure ${Number(regionSnapshot.migration_pressure ?? staticRegion.migration_pressure ?? 0).toFixed(2)} / attraction ${Number(regionSnapshot.migration_attraction ?? staticRegion.migration_attraction ?? 0).toFixed(2)}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Ethnic Distribution</h4>
            <div class="metric-strip">
              <div class="metric-block">
                <div class="metric-caption">Dominant</div>
                <div class="metric-number">${escapeHtml(regionSnapshot.dominant_ethnicity || staticRegion.dominant_ethnicity || "None")}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Ruling Affinity</div>
                <div class="metric-number">${Number((regionSnapshot.ruling_ethnic_affinity ?? staticRegion.ruling_ethnic_affinity ?? 0) * 100).toFixed(0)}%</div>
              </div>
            </div>
            <div class="metric-line"><strong>Population Mix:</strong> ${ethnicDistributionText}</div>
            <div class="metric-line"><strong>Owner Ethnicity:</strong> ${escapeHtml(regionSnapshot.owner_primary_ethnicity || staticRegion.owner_primary_ethnicity || "None")}</div>
            <div class="metric-line"><strong>Claimant Peoples:</strong> ${claimsText}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Logistics And Stability</h4>
            <div class="metric-strip">
              <div class="metric-block">
                <div class="metric-caption">Route Cost</div>
                <div class="metric-number">${Number(regionSnapshot.resource_route_cost ?? staticRegion.resource_route_cost ?? 0).toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Bottleneck</div>
                <div class="metric-number">${Number((regionSnapshot.resource_route_bottleneck ?? staticRegion.resource_route_bottleneck ?? 0) * 100).toFixed(0)}%</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Isolation</div>
                <div class="metric-number">${Number((regionSnapshot.resource_isolation_factor ?? staticRegion.resource_isolation_factor ?? 0) * 100).toFixed(0)}%</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Integration</div>
                <div class="metric-number">${Number(regionSnapshot.integration_score || 0).toFixed(1)}</div>
              </div>
            </div>
            <div class="metric-line"><strong>Route Anchor:</strong> ${routeText}</div>
            <div class="metric-line"><strong>Route Damage:</strong> ${escapeHtml(formatResourceDamage(regionSnapshot.resource_damage || staticRegion.resource_damage || {}))}</div>
            <div class="metric-line"><strong>Depletion / Recovery / Prices:</strong> ${escapeHtml(formatResourceDamage(regionSnapshot.resource_depletion_by_resource || staticRegion.resource_depletion_by_resource || {}))} / ${escapeHtml(formatResourceDamage(regionSnapshot.resource_recovery_rate || staticRegion.resource_recovery_rate || {}))} / ${escapeHtml(formatResourceDamage(regionSnapshot.resource_prices || staticRegion.resource_prices || {}))}</div>
            <div class="metric-line"><strong>Urbanization Pressure:</strong> ${Number(regionSnapshot.urbanization_pressure ?? staticRegion.urbanization_pressure ?? 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Regime Agitation:</strong> ${agitationText}</div>
          </article>
          <article class="inspector-card">
            <h4 class="inspector-title">Development</h4>
            <div class="metric-strip">
              <div class="metric-block">
                <div class="metric-caption">Granary</div>
                <div class="metric-number">${Number(regionSnapshot.granary_level ?? staticRegion.granary_level ?? 0).toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Storehouse</div>
                <div class="metric-number">${Number(regionSnapshot.storehouse_level ?? staticRegion.storehouse_level ?? 0).toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Market</div>
                <div class="metric-number">${Number(regionSnapshot.market_level ?? staticRegion.market_level ?? 0).toFixed(2)}</div>
              </div>
              <div class="metric-block">
                <div class="metric-caption">Roads</div>
                <div class="metric-number">${Number(regionSnapshot.road_level ?? staticRegion.road_level ?? 0).toFixed(2)}</div>
              </div>
            </div>
            <div class="metric-line"><strong>Development Spine:</strong> ${developmentSummary || "No major developments yet."}</div>
            <div class="metric-line"><strong>Production Sites:</strong> Logging ${Number(regionSnapshot.logging_camp_level ?? staticRegion.logging_camp_level ?? 0).toFixed(2)} / Copper ${Number(regionSnapshot.copper_mine_level ?? staticRegion.copper_mine_level ?? 0).toFixed(2)} / Iron ${Number(regionSnapshot.iron_mine_level ?? staticRegion.iron_mine_level ?? 0).toFixed(2)} / Gold ${Number(regionSnapshot.gold_mine_level ?? staticRegion.gold_mine_level ?? 0).toFixed(2)} / Quarry ${Number(regionSnapshot.stone_quarry_level ?? staticRegion.stone_quarry_level ?? 0).toFixed(2)}</div>
            <div class="metric-line"><strong>Support Works:</strong> Infra ${Number(regionSnapshot.infrastructure_level ?? staticRegion.infrastructure_level ?? 0).toFixed(2)} / Irrigation ${Number(regionSnapshot.irrigation_level ?? staticRegion.irrigation_level ?? 0).toFixed(2)} / Pasture ${Number(regionSnapshot.pasture_level ?? staticRegion.pasture_level ?? 0).toFixed(2)} / Agriculture ${Number(regionSnapshot.agriculture_level ?? staticRegion.agriculture_level ?? 0).toFixed(2)}</div>
          </article>
        </section>
      `;

      document.getElementById("region-focus-back")?.addEventListener("click", () => {
        state.playbackTab = "map";
        syncPlaybackPanels();
        renderPlaybackTabs();
      });
      document.getElementById("region-focus-owner")?.addEventListener("click", () => {
        if (!regionSnapshot.owner) {
          return;
        }
        selectFaction(regionSnapshot.owner, true);
      });
    }
