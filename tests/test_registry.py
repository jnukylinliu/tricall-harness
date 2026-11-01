import unittest

from tricall_harness import CapabilityRegistry, ContractError, StepProposal


class RegistryTests(unittest.TestCase):
    def test_scope_and_kind(self):
        registry = CapabilityRegistry()
        registry.register_tool("lookup", lambda q: q, description="Tool", scope="private")
        registry.register_skill("lookup", lambda q: q, description="Skill", scope="private")
        registry.register_retriever("search", lambda query: [], description="Retriever")
        self.assertEqual([c.name for c in registry.catalog()], ["search"])
        self.assertEqual(len(registry.catalog(["private"])), 3)
        self.assertIsNone(registry.resolve("tool", "lookup"))
        self.assertIsNotNone(registry.resolve("tool", "lookup", ["private"]))

    def test_duplicate_registration_rejected(self):
        registry = CapabilityRegistry()
        registry.register_tool("lookup", lambda: None, description="A")
        with self.assertRaises(ContractError):
            registry.register_tool("lookup", lambda: None, description="B")

    def test_non_json_or_non_finite_step_arguments_rejected(self):
        with self.assertRaises(ContractError):
            StepProposal("tool", "foo", {"unknown": object()})
        with self.assertRaises(ContractError):
            StepProposal("tool", "foo", {"invalid": float("nan")})


if __name__ == "__main__":
    unittest.main()
