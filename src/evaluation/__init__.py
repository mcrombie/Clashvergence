"""Plain language:
    Expose the evaluation contract to callers.

Technical role:
    Export the schema, validation and loading functions from the contract module.
"""

from src.evaluation.contract import (
    CONTRACT_SCHEMA,
    DEFAULT_CONTRACT_PATH,
    ContractError,
    LoadedContract,
    load_contract,
    materialize_contract,
    validate_contract,
)

__all__ = [
    "CONTRACT_SCHEMA",
    "DEFAULT_CONTRACT_PATH",
    "ContractError",
    "LoadedContract",
    "load_contract",
    "materialize_contract",
    "validate_contract",
]
