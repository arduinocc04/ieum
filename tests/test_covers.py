import unittest

from ieum.generator.covers import CoverCandidate, minimum_cover


class MinimumCoverTests(unittest.TestCase):
    def test_virtual_candidate_can_cover_real_posts(self):
        candidates = [
            CoverCandidate("a", frozenset({"a"}), True, ("A",)),
            CoverCandidate("b", frozenset({"b"}), True, ("B",)),
            CoverCandidate(
                "missing",
                frozenset({"a", "b"}),
                False,
                ("missing",),
            ),
        ]

        self.assertEqual(
            minimum_cover(candidates, ["a", "b"]),
            ["missing"],
        )

    def test_virtual_candidate_is_not_required_to_be_covered(self):
        candidates = [
            CoverCandidate("a", frozenset({"a"}), True, ("A",)),
            CoverCandidate("b", frozenset({"b"}), True, ("B",)),
            CoverCandidate("unused", frozenset(), False, ("unused",)),
        ]

        self.assertEqual(
            set(minimum_cover(candidates, ["a", "b"])),
            {"a", "b"},
        )

    def test_chain_needs_two_entries(self):
        candidates = [
            CoverCandidate("a", frozenset({"a"}), True, ("A",)),
            CoverCandidate("b", frozenset({"a", "b"}), True, ("B",)),
            CoverCandidate("c", frozenset({"b", "c"}), True, ("C",)),
        ]

        selected = minimum_cover(candidates, ["a", "b", "c"])

        self.assertEqual(selected, ["b", "c"])

    def test_removes_dominated_candidates(self):
        candidates = [
            CoverCandidate("small", frozenset({"a"}), True, ("A",)),
            CoverCandidate(
                "large",
                frozenset({"a", "b"}),
                True,
                ("B",),
            ),
            CoverCandidate("other", frozenset({"c"}), True, ("C",)),
        ]

        selected = minimum_cover(candidates, ["a", "b", "c"])

        self.assertEqual(set(selected), {"large", "other"})
        self.assertEqual(len(selected), 2)

    def test_forced_candidates_combine_with_remaining_cover(self):
        candidates = [
            CoverCandidate("a", frozenset({"a"}), True, ("A",)),
            CoverCandidate("b", frozenset({"b"}), True, ("B",)),
            CoverCandidate("c", frozenset({"b", "c"}), True, ("C",)),
        ]

        self.assertEqual(
            set(minimum_cover(candidates, ["a", "b", "c"])),
            {"a", "c"},
        )


if __name__ == "__main__":
    unittest.main()
