"""Strict, auditable nearest-time matching used by offline and online pipelines."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from typing import Any, Iterable

import pandas as pd


ALIGNMENT_RULE_VERSION = "nearest-v1-max60s-no-fill-no-conflict-one-to-one"
MAX_ALIGNMENT_SECONDS = 60.0


def normalize_timestamp(value: Any) -> pd.Timestamp:
    """Normalize timestamps to timezone-naive Beijing wall time for comparison."""
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp):
        raise ValueError("时间为空")
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert("Asia/Shanghai").tz_localize(None)
    return timestamp


def prepare_series(
    frame: pd.DataFrame,
    *,
    time_column: str,
    value_columns: Iterable[str],
) -> list[dict[str, Any]]:
    """Collapse identical duplicates and retain conflicting timestamps as unusable."""
    value_columns = list(value_columns)
    required = [time_column, *value_columns]
    source = frame[required].copy()
    source = source.dropna(subset=[time_column])
    source[time_column] = source[time_column].map(normalize_timestamp)
    source = source.dropna(subset=value_columns).sort_values(time_column, kind="stable")

    records: list[dict[str, Any]] = []
    for timestamp, group in source.groupby(time_column, sort=True):
        distinct = group[value_columns].drop_duplicates()
        conflict = len(distinct) != 1
        values = distinct.iloc[0].to_dict() if not distinct.empty else {}
        records.append({
            "time": normalize_timestamp(timestamp),
            "values": values,
            "conflict": conflict,
            "duplicate_count": int(len(group)),
        })
    return records


def match_requests(
    requests: Iterable[dict[str, Any]],
    series: list[dict[str, Any]],
    *,
    max_delta_seconds: float = MAX_ALIGNMENT_SECONDS,
) -> list[dict[str, Any]]:
    """Match requests to unique nearest samples without interpolation or filling.

    Every request must contain ``request_id`` and ``desired_time``. A source sample
    may be used by at most one request. Equal-distance source candidates and equal-
    distance requests competing for one source are excluded instead of guessed.
    """
    if max_delta_seconds < 0:
        raise ValueError("max_delta_seconds 不能为负数")
    ordered = sorted(series, key=lambda item: item["time"])
    times = [item["time"] for item in ordered]
    results: list[dict[str, Any]] = []

    for position, request in enumerate(requests):
        desired = normalize_timestamp(request["desired_time"])
        result = {
            "request_id": str(request["request_id"]),
            "desired_time": desired,
            "matched_time": None,
            "delta_seconds": None,
            "abs_delta_seconds": None,
            "status": "no_candidate",
            "rule_version": ALIGNMENT_RULE_VERSION,
            "values": None,
            "_request_position": position,
            "_source_index": None,
        }
        insertion = bisect_left(times, desired)
        candidate_indices = []
        if insertion > 0:
            candidate_indices.append(insertion - 1)
        if insertion < len(times):
            candidate_indices.append(insertion)
        in_range = []
        for index in candidate_indices:
            delta = (ordered[index]["time"] - desired).total_seconds()
            if abs(delta) <= max_delta_seconds:
                in_range.append((index, delta))
        if not in_range:
            results.append(result)
            continue
        minimum = min(abs(delta) for _, delta in in_range)
        nearest = [(index, delta) for index, delta in in_range if abs(delta) == minimum]
        if len(nearest) != 1:
            result["status"] = "ambiguous_equidistant"
            results.append(result)
            continue
        source_index, delta = nearest[0]
        source = ordered[source_index]
        result.update(
            matched_time=source["time"],
            delta_seconds=float(delta),
            abs_delta_seconds=float(abs(delta)),
            status="source_conflict" if source["conflict"] else "matched",
            values=source["values"] if not source["conflict"] else None,
            _source_index=source_index,
        )
        results.append(result)

    claims: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for result in results:
        if result["status"] == "matched":
            claims[result["_source_index"]].append(result)
    for contenders in claims.values():
        if len(contenders) < 2:
            continue
        best_delta = min(item["abs_delta_seconds"] for item in contenders)
        winners = [item for item in contenders if item["abs_delta_seconds"] == best_delta]
        if len(winners) != 1:
            for item in contenders:
                item["status"] = "duplicate_source_tie"
                item["values"] = None
        else:
            winner = winners[0]
            for item in contenders:
                if item is not winner:
                    item["status"] = "duplicate_source"
                    item["values"] = None

    for result in results:
        result.pop("_request_position", None)
        result.pop("_source_index", None)
    return results
