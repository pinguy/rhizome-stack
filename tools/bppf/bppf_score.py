#!/usr/bin/env python3
"""Offline BPPF v1: python3 bppf_score.py [FILE|-] (default: stdin).

Example JSON for one evaluation arm, pooled across the declared batch:
{"forecasts":[{"p":0.8,"y":1}], "confusion":{"tp":1,"fp":0,"fn":0,"tn":1},
 "solutions":[{"quality":1,"cost":2}], "budget":4,"lambda":1,
 "feynman":{"A":[1],"T":[0.5],"S":[1]}}

Outcomes, error labels, solution quality and A/T/S observations must come from
independent verification upstream; this calculator does not verify provenance.
Each solution's raw cost and the fixed positive budget use the same unit.
Supply nonnegative lambda and the budget whenever there are solutions.
Each Feynman list contains equally weighted rubric/transfer observations in
[0,1]. F uses the geometric mean of the three separate arithmetic means.
Missing/null components or empty observation lists mean no evidence. An
incomplete row in a supplied observations list is an input error, not a zero.
"""

import argparse
from fractions import Fraction
import json
import math
import sys


def fields(value, allowed, where, required=()):
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object")
    unknown = value.keys() - set(allowed)
    missing = set(required) - value.keys()
    if missing or unknown:
        raise ValueError(f"{where}: missing {sorted(missing)}, unknown {sorted(unknown)}")
    return value


def observations(value, where):
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{where}: expected a list")
    return value


def number(value, where, upper=None):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{where}: expected a finite number")
    if value < 0 or (upper is not None and value > upper):
        raise ValueError(f"{where}: out of range")
    return value


def mean(values):
    return math.fsum(values) / len(values) if values else None


def geometric_mean(values):
    if None in values:
        return None
    if 0 in values:
        return 0.0
    return math.exp(mean([math.log(value) for value in values]))


def score(data):
    fields(data, ("forecasts", "confusion", "solutions", "budget", "lambda", "feynman"), "input")
    losses = []
    for i, row in enumerate(observations(data.get("forecasts"), "forecasts")):
        where = f"forecasts[{i}]"
        fields(row, ("p", "y"), where, required=("p", "y"))
        probability = number(row["p"], where + ".p", 1)
        if type(row["y"]) is not int or row["y"] not in (0, 1):
            raise ValueError(f"{where}.y: expected integer 0 or 1")
        losses.append((probability - row["y"]) ** 2)
    brier = mean(losses)
    bayes = None if brier is None else 1 - brier

    confusion = data.get("confusion")
    popper = false_positive_rate = None
    if confusion is not None:
        keys = ("tp", "fp", "fn", "tn")
        fields(confusion, keys, "confusion", required=keys)
        for key, count in confusion.items():
            if type(count) is not int or count < 0:
                raise ValueError(f"confusion.{key}: expected a nonnegative integer")
        tp, fp, fn, tn = (confusion[key] for key in keys)
        denominator = 2 * tp + fp + fn
        popper = 2 * tp / denominator if denominator else None
        false_positive_rate = fp / (fp + tn) if fp + tn else None

    solutions = observations(data.get("solutions"), "solutions")
    budget, penalty = data.get("budget"), data.get("lambda")
    if budget is not None or solutions:
        if not number(budget, "budget"):
            raise ValueError("budget: expected a positive number")
    if penalty is not None or solutions:
        number(penalty, "lambda")
    raw_costs, utilities = [], []
    for i, row in enumerate(solutions):
        where = f"solutions[{i}]"
        fields(row, ("quality", "cost"), where, required=("quality", "cost"))
        quality = number(row["quality"], where + ".quality", 1)
        cost = number(row["cost"], where + ".cost")
        # Divide only at the end; even extreme finite costs/budgets cannot
        # overflow an intermediate or turn a zero penalty into NaN.
        divisor = 1 + Fraction(penalty) * Fraction(cost) / Fraction(budget)
        utilities.append(float(Fraction(quality) / divisor))
        raw_costs.append(cost)
    polya = mean(utilities)

    components = data.get("feynman")
    if components is None:
        components = {}
    fields(components, ("A", "T", "S"), "feynman")
    averages, counts = {}, {}
    for key in ("A", "T", "S"):
        where = f"feynman.{key}"
        items = observations(components.get(key), where)
        averages[key] = mean([number(item, where, 1) for item in items])
        counts[key] = len(items)
    feynman = geometric_mean(list(averages.values()))
    return {
        "version": "bppf-pooled-v1",
        "B": bayes, "P": popper, "G": polya, "F": feynman,
        "R": geometric_mean([bayes, popper, polya, feynman]),
        "brier": brier, "confusion": confusion, "false_positive_rate": false_positive_rate,
        "raw_costs": raw_costs, "budget": budget, "lambda": penalty, "feynman_means": averages,
        "counts": {"forecasts": len(losses), "decisions": sum(confusion.values()) if confusion else 0,
                   "solutions": len(solutions), "feynman": counts},
    }


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", nargs="?", default="-")
    args = parser.parse_args()
    try:
        if args.file == "-":
            data = json.load(sys.stdin, object_pairs_hook=unique_object)
        else:
            with open(args.file, encoding="utf-8") as source:
                data = json.load(source, object_pairs_hook=unique_object)
        print(json.dumps(score(data), indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError, RecursionError) as error:
        parser.exit(2, f"invalid input: {error}\n")


if __name__ == "__main__":
    main()
