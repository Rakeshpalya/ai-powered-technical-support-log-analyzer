import csv
import json
import re
from collections import Counter
from io import StringIO


TIMESTAMP_PATTERN = re.compile(r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s+(?P<level>TRACE|DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|CRITICAL|FATAL)\b(?:\s+(?:\[?(?P<service>[^\]\s]+)\]?)?)?\s*(?P<message>.*)$", re.I)
LEVEL_PATTERN = re.compile(r"\b(TRACE|DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|CRITICAL|FATAL)\b", re.I)


def parse_log_text(text: str, filename: str) -> list[dict]:
    text = text.lstrip("\ufeff")
    if filename.lower().endswith(".json"):
        try:
            data = json.loads(text)
            rows = data if isinstance(data, list) else data.get("logs", data.get("entries", [data]))
            parsed = []
            for index, row in enumerate(rows, 1):
                if isinstance(row, dict):
                    level = str(row.get("level", row.get("severity", "INFO"))).upper()
                    message = str(row.get("message", row.get("msg", row.get("error", ""))))
                    parsed.append({"timestamp": str(row.get("timestamp", row.get("time", ""))) or None,
                                   "level": normalize_level(level), "service": str(row.get("service", row.get("logger", ""))) or None,
                                   "message": message, "line_number": index, "original": json.dumps(row, ensure_ascii=False)})
            if parsed:
                return parsed
        except json.JSONDecodeError:
            pass
    if filename.lower().endswith(".csv"):
        reader = csv.DictReader(StringIO(text))
        parsed = []
        for index, row in enumerate(reader, 1):
            level = str(row.get("level", row.get("severity", "INFO"))).upper()
            message = str(row.get("message", row.get("msg", row.get("error", ""))))
            parsed.append({"timestamp": str(row.get("timestamp", row.get("time", ""))) or None,
                           "level": normalize_level(level), "service": str(row.get("service", row.get("logger", ""))) or None,
                           "message": message, "line_number": index + 1, "original": ",".join(row.values())})
        if parsed:
            return parsed

    parsed = []
    for line_number, original in enumerate(text.splitlines(), 1):
        line = original.strip()
        if not line:
            continue
        match = TIMESTAMP_PATTERN.match(line)
        level_match = LEVEL_PATTERN.search(line)
        if match:
            timestamp = match.group("timestamp")
            level = normalize_level(match.group("level"))
            service = match.group("service")
            message = match.group("message").strip() or line
        else:
            timestamp = None
            level = normalize_level(level_match.group(1)) if level_match else "INFO"
            service = None
            message = line
        parsed.append({"timestamp": timestamp, "level": level, "service": service,
                       "message": message, "line_number": line_number, "original": original})
    return parsed


def normalize_level(level: str) -> str:
    level = level.upper()
    if level in ("WARN", "WARNING"):
        return "WARNING"
    if level in ("FATAL", "CRITICAL"):
        return "CRITICAL"
    return level if level in ("TRACE", "DEBUG", "INFO", "NOTICE", "ERROR", "CRITICAL") else "INFO"


def classify_entries(entries: list[dict]) -> dict:
    counts = Counter(normalize_level(e["level"]) for e in entries)
    error_messages = [e["message"] for e in entries if e["level"] in ("ERROR", "CRITICAL", "FATAL")]
    patterns = Counter(error_messages)
    distribution = {level: counts[level] for level in ("TRACE", "DEBUG", "INFO", "NOTICE", "WARNING", "ERROR", "CRITICAL")}
    trend = Counter(str(e["timestamp"])[:13] for e in entries if e["timestamp"])
    return {
        "total_entries": len(entries),
        "error_count": counts["ERROR"],
        "warning_count": counts["WARNING"],
        "critical_count": counts["CRITICAL"],
        "error_distribution": distribution,
        "most_frequent_errors": [{"message": message, "count": count} for message, count in patterns.most_common(10)],
        "error_trends": [{"bucket": bucket, "count": count} for bucket, count in sorted(trend.items())],
    }
