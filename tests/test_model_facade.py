"""Facade completeness and contract tests for `rm_model`."""

from __future__ import annotations

import dataclasses
import importlib
import unittest
from types import ModuleType

from src import rm_model
from src.rm_model import AtsFinding, Outcome, Severity

_SUBMODULES = (
    "src.rm_model_enums",
    "src.rm_model_parse",
    "src.rm_model_ats",
    "src.rm_model_structured",
    "src.rm_model_config",
)


def _public_defined_names(module: ModuleType) -> set[str]:
    names: set[str] = set()
    for name, obj in vars(module).items():
        if name.startswith("_"):
            continue
        if getattr(obj, "__module__", None) == module.__name__:
            names.add(name)
    return names


class TestModelFacade(unittest.TestCase):
    """`rm_model.__all__` re-exports every public type from the model submodules."""

    def test_all_matches_submodule_public_definitions(self) -> None:
        expected = _public_defined_names(rm_model)
        for mod_name in _SUBMODULES:
            mod = importlib.import_module(mod_name)
            expected |= _public_defined_names(mod)
        self.assertEqual(set(rm_model.__all__), expected)

    def test_counts_as_failure_matrix(self) -> None:
        for outcome in Outcome:
            for sev in Severity:
                finding = AtsFinding(
                    check_id="x",
                    configured_severity=sev,
                    message="m",
                    suggestion="s",
                    outcome=outcome,
                )
                expected = outcome is Outcome.VIOLATED and sev != Severity.INFO
                self.assertEqual(rm_model.counts_as_failure(finding), expected)

    def test_dataclasses_are_frozen(self) -> None:
        finding = AtsFinding(
            check_id="x",
            configured_severity=Severity.WARN,
            message="m",
            suggestion="s",
            outcome=Outcome.VIOLATED,
        )
        with self.assertRaises(dataclasses.FrozenInstanceError):
            finding.message = "changed"  # type: ignore[misc]
