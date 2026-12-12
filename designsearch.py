"""Cheapest feasible design by exhaustive search over discrete options.

The harness copies this file into the task container, where the agent imports
it. Stdlib only, because the task container may have nothing else.

    import sys; sys.path.insert(0, "/tmp/harness")
    from designsearch import search

    result = search(
        options={"deck": ["36/4", "36/7"], "spacing_in": range(12, 49, 6)},
        cost=lambda d: ...,       # installed cost of one design (a number)
        feasible=lambda d: ...,   # True/False, or (False, "why it fails")
    )
    result["best"]        # cheapest design that passes, or None
    result["rejected"]    # cheaper designs that failed, with the reasons

Every design gets a cost first; feasibility is then checked from the cheapest
up, so the first design that passes is the cheapest feasible one and the
search stops there (cost-first order checks as few designs as possible).
"""

import itertools

MAX_DESIGNS = 200_000  # beyond this, split independent choices or prune


def designs(options):
  """Yields every combination of `options` as a dict of name to value."""
  names = list(options)
  for values in itertools.product(*(list(options[n]) for n in names)):
    yield dict(zip(names, values))


def count(options):
  """Returns how many designs `options` spans."""
  total = 1
  for values in options.values():
    total *= len(list(values))
  return total


def _verdict(result):
  """Normalizes a feasibility result to `(ok, reason)`."""
  if isinstance(result, tuple):
    ok, reason = (bool(result[0]), str(result[1]) if len(result) > 1 else "")
  else:
    ok, reason = bool(result), ""
  return ok, reason or ("" if ok else "fails a check")


def search(options, cost, feasible, keep_rejected=10, max_designs=MAX_DESIGNS):
  """Finds the cheapest design that passes `feasible`.

  Args:
    options: Choice name -> iterable of allowed values.
    cost: Function of one design (dict) -> installed cost.
    feasible: Function of one design -> bool, or (bool, reason).
    keep_rejected: How many cheaper failing designs to report.
    max_designs: Refuse searches larger than this.

  Returns:
    Dict with `best` (design dict or None), `best_cost`, `checked` (designs
    whose feasibility was evaluated), `total` (designs in the space) and
    `rejected` (up to `keep_rejected` cheaper designs with cost and reason).

  Raises:
    ValueError: The space exceeds `max_designs`.
  """
  total = count(options)
  if total > max_designs:
    raise ValueError(
        f"{total} designs exceed {max_designs}: search independent choices"
        " separately, or drop values a quick check already rules out"
    )
  priced = sorted(
      ((float(cost(d)), n, d) for n, d in enumerate(designs(options))),
      key=lambda row: (row[0], row[1]),
  )
  rejected, checked = [], 0
  for price, _, design in priced:
    checked += 1
    ok, reason = _verdict(feasible(design))
    if ok:
      return {
          "best": design,
          "best_cost": price,
          "checked": checked,
          "total": total,
          "rejected": rejected,
      }
    if len(rejected) < keep_rejected:
      rejected.append({"design": design, "cost": price, "reason": reason})
  return {
      "best": None,
      "best_cost": None,
      "checked": checked,
      "total": total,
      "rejected": rejected,
  }
