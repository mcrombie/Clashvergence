/* Plain language: Load the local session and submit the selected action.
 * Technical role: Maintain browser state and exchange JSON with the local game endpoints. */
    const state = {
      payload: null,
      selectedActionId: null,
      selectedRegion: null,
    };

    const colors = {
      controlled: "#176b66",
      visible: "#c9822b",
      known: "#87919a",
    };

    const svg = document.getElementById("map");
    const actionsEl = document.getElementById("actions");
    const errorEl = document.getElementById("error");

    function escapeText(value) {
      return String(value ?? "");
    }

    async function loadState() {
      const response = await fetch("/api/state");
      const payload = await response.json();
      if (!payload.ok) {
        throw new Error(payload.error || "Could not load state.");
      }
      state.payload = payload;
      const actions = payload.state.available_actions || [];
      state.selectedActionId = actions[0]?.action_id || null;
      state.selectedRegion = payload.state.known_regions?.[0]?.name || null;
      render();
    }

    async function submitAction() {
      if (!state.selectedActionId) {
        errorEl.textContent = "Choose an action first.";
        return;
      }
      const button = document.getElementById("submit-action");
      button.disabled = true;
      errorEl.textContent = "Resolving turn...";
      try {
        const response = await fetch("/api/action", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({action_id: state.selectedActionId}),
        });
        const payload = await response.json();
        if (!payload.ok) {
          throw new Error(payload.error || "Action failed.");
        }
        state.payload = payload;
        const actions = payload.state.available_actions || [];
        state.selectedActionId = actions[0]?.action_id || null;
        if (!payload.state.known_regions.some((region) => region.name === state.selectedRegion)) {
          state.selectedRegion = payload.state.known_regions?.[0]?.name || null;
        }
        errorEl.textContent = `Advanced to turn ${payload.turn_result?.turn ?? payload.state.turn}.`;
        render();
      } catch (error) {
        errorEl.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    }
