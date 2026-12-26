from app.services.log_parser import classify_entries, parse_log_text


def test_parser_supports_standard_format():
    text = """2026-12-20 10:30:00 INFO Application started
2026-12-20 10:32:15 ERROR Database connection failed
2026-12-20 10:33:20 CRITICAL Service unavailable"""
    entries = parse_log_text(text, "demo.log")
    assert len(entries) == 3
    assert entries[1]["level"] == "ERROR"
    assert entries[2]["level"] == "CRITICAL"


def test_classifier_generates_real_statistics():
    entries = [
        {"timestamp": "2026-12-20 10:32:15", "level": "ERROR", "message": "timeout"},
        {"timestamp": "2026-12-20 10:33:15", "level": "ERROR", "message": "timeout"},
        {"timestamp": "2026-12-20 10:34:15", "level": "WARNING", "message": "slow"},
    ]
    result = classify_entries(entries)
    assert result["total_entries"] == 3
    assert result["error_count"] == 2
    assert result["warning_count"] == 1
