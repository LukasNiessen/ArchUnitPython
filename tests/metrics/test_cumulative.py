"""Hand-checked CCD, ACD, RACD and NCCD values."""

import math

from archunitpython.metrics.calculation.cumulative import (
    calculate_cumulative_dependency_metrics,
)


def _tree_acd(count: int) -> float:
    size = count + 1
    return size * math.log2(size) / count - 1.0


class TestCumulativeDependencyMetrics:
    def test_empty_graph_is_zero(self) -> None:
        metrics = calculate_cumulative_dependency_metrics({})
        assert metrics.component_count == 0
        assert (metrics.ccd, metrics.acd, metrics.racd, metrics.nccd) == (0.0, 0.0, 0.0, 0.0)

    def test_single_component(self) -> None:
        metrics = calculate_cumulative_dependency_metrics({"a": set()})
        assert metrics.component_count == 1
        assert metrics.ccd == 1.0
        assert metrics.acd == 1.0
        assert metrics.racd == 1.0
        assert metrics.nccd == 1.0

    def test_chain_of_three(self) -> None:
        # a -> b -> c. Depends-on counts are 3, 2 and 1.
        metrics = calculate_cumulative_dependency_metrics(
            {"a": {"b"}, "b": {"c"}, "c": set()}
        )
        assert metrics.ccd == 6.0
        assert metrics.acd == 2.0
        assert metrics.racd == 2.0 / 3.0
        assert metrics.nccd == 2.0 / _tree_acd(3)

    def test_cycle_counts_every_member(self) -> None:
        # a -> b -> c -> a. Each component reaches all three.
        metrics = calculate_cumulative_dependency_metrics(
            {"a": {"b"}, "b": {"c"}, "c": {"a"}}
        )
        assert metrics.ccd == 9.0
        assert metrics.acd == 3.0
        assert metrics.racd == 1.0
        assert math.isclose(metrics.nccd, 3.0 / _tree_acd(3))

    def test_disconnected_components_do_not_reach_each_other(self) -> None:
        metrics = calculate_cumulative_dependency_metrics(
            {"a": {"b"}, "b": set(), "c": set()}
        )
        # a reaches a and b; b and c reach only themselves: 2 + 1 + 1.
        assert metrics.component_count == 3
        assert metrics.ccd == 4.0
        assert metrics.acd == 4.0 / 3.0

    def test_binary_tree_is_the_nccd_baseline(self) -> None:
        #       a
        #      / \
        #     b   c
        #    / \
        #   d   e
        edges = {
            "d": {"b"},
            "e": {"b"},
            "b": {"a"},
            "c": {"a"},
            "a": set(),
        }
        metrics = calculate_cumulative_dependency_metrics(edges)
        # d and e reach 3, b and c reach 2, a reaches 1: 3+3+2+2+1 = 11.
        # Five nodes are not a complete tree, so NCCD is the closed form, not 1.
        assert metrics.ccd == 11.0
        assert metrics.acd == 11.0 / 5.0
        assert math.isclose(metrics.nccd, (11.0 / 5.0) / _tree_acd(5))

    def test_complete_tree_of_seven_has_nccd_one(self) -> None:
        # A complete balanced tree: the root reaches 1, two nodes reach 2,
        # four leaves reach 3. CCD is 17 and NCCD is exactly 1.
        edges = {
            "a": set(),
            "b": {"a"},
            "c": {"a"},
            "d": {"b"},
            "e": {"b"},
            "f": {"c"},
            "g": {"c"},
        }
        metrics = calculate_cumulative_dependency_metrics(edges)
        assert metrics.ccd == 17.0
        assert math.isclose(metrics.acd, 17.0 / 7.0)
        assert math.isclose(metrics.nccd, 1.0)

    def test_edges_outside_the_selected_set_are_ignored(self) -> None:
        metrics = calculate_cumulative_dependency_metrics({"a": {"missing"}})
        assert metrics.component_count == 1
        assert metrics.ccd == 1.0
