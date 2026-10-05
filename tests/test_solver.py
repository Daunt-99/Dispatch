import random
from itertools import permutations

import pytest

from app.solver import solve_route


@pytest.mark.parametrize("closed", [True, False])
@pytest.mark.parametrize("seed", [4, 15, 99])
def test_exact_directed_cost_matches_exhaustive_search(closed, seed):
    rng = random.Random(seed)
    n = 6
    matrix = [[0 if i == j else rng.randrange(1, 2000) / 10 for j in range(n)] for i in range(n)]

    def cost(order):
        return sum(round(matrix[a][b] * 1000) for a, b in zip(order, order[1:]))

    expected = min(cost([0, *p] + ([0] if closed else [])) for p in permutations(range(1, n)))
    result = solve_route(matrix, closed)
    assert result["optimal"]
    assert cost(result["order"]) == expected
    assert sorted(result["order"][1:-1] if closed else result["order"][1:]) == list(range(1, n))
    assert result["order"][0] == 0


def test_ten_deliveries_are_all_visited():
    matrix = [[abs(i - j) * 12.3 for j in range(11)] for i in range(11)]
    result = solve_route(matrix)
    assert result["optimal"]
    assert len(result["order"]) == 12
    assert sorted(result["order"][1:-1]) == list(range(1, 11))


@pytest.mark.parametrize("matrix", [[[0, 1], [1, 0]], [[0, 1, None], [1, 0, 2], [2, 2, 0]]])
def test_invalid_matrix_rejected(matrix):
    with pytest.raises(ValueError):
        solve_route(matrix)
