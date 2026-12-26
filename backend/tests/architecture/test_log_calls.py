import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source", "expected_problem"),
    [
        ("app/signals/service.py", "log.info(f'signal {signal_id}')", "one fixed snake_case name"),
        ("app/signals/service.py", "log.info(event_name)", "one fixed snake_case name"),
        ("app/signals/service.py", "log.info('Signal opened')", "one fixed snake_case name"),
        ("app/signals/service.py", "log.info('signal_opened', signal_id)", "one fixed snake_case name"),
        ("app/signals/service.py", "log.bind(job='sync').info(f'signal {signal_id}')", "one fixed snake_case name"),
        ("app/signals/service.py", "async def run(): await log.ainfo(f'signal {signal_id}')", "one fixed snake_case name"),
        ("app/signals/service.py", "logger.info(f'signal {signal_id}')", "one fixed snake_case name"),
        ("app/signals/service.py", "request_log.warn(f'signal {signal_id}')", "one fixed snake_case name"),
        ("app/signals/service.py", "structlog.get_logger().info(f'signal {signal_id}')", "one fixed snake_case name"),
        (
            "app/signals/service.py",
            "try: ...\nexcept OSError as error:\n    log.error('failed', reason=str(error))",
            "can hold private data",
        ),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=error)", "can hold private data"),
        (
            "app/signals/service.py",
            "try: ...\nexcept OSError as error:\n    log.error('failed', reason=f'got {error}')",
            "can hold private data",
        ),
        (
            "app/signals/service.py",
            "try: ...\nexcept OSError as error:\n    log.error('failed', reason=error.args)",
            "can hold private data",
        ),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str, expected_problem: str) -> None:
    problems = broken_rules(path, source)

    assert problems != []
    assert all(expected_problem in problem for problem in problems)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', exc_info=error)"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', exception_type=type(error).__name__)"),
        ("app/signals/service.py", "log.info('signal_opened', signal_id=signal_id)"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []
