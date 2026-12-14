"""Plain language:
    Advance ongoing faction commitments before new decisions.

Technical role:
    Count down active tracks, dispatch completed projects and release the occupied
    tracks.
"""

from src.actions.combat import complete_siege_project
from src.actions.development import complete_develop_project
from src.actions.expansion import complete_expansion_project
from src.politics.diplomacy import resolve_diplomacy_project


def advance_projects(world):
    """Advance all in-progress faction projects by one turn and complete finished ones."""
    for faction_name, faction in world.factions.items():
        if not faction.active_projects:
            continue
        for track in list(faction.active_projects):
            project = faction.active_projects[track]
            project.turns_remaining -= 1

            if track == "admin" and project.action_type == "develop":
                if project.target_region in world.regions:
                    world.regions[project.target_region].last_resource_project_turn = world.turn

            elif track == "military" and project.action_type == "attack":
                if project.target_region in world.regions:
                    world.regions[project.target_region].siege_turns_remaining = max(
                        0, project.turns_remaining
                    )

            elif track == "military" and project.action_type == "expand":
                pass  # settling_faction already set; just count down

            if project.turns_remaining <= 0:
                if track == "admin" and project.action_type == "develop":
                    complete_develop_project(faction_name, project, world)
                elif track == "military" and project.action_type == "attack":
                    complete_siege_project(faction_name, project, world)
                elif track == "military" and project.action_type == "expand":
                    complete_expansion_project(faction_name, project, world)
                elif track == "diplomacy":
                    resolve_diplomacy_project(faction_name, project, world)
                del faction.active_projects[track]
