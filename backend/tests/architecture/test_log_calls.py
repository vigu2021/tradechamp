import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "log.info(f'signal {signal_id}')"),
        ("app/signals/service.py", "log.info(event_name)"),
        ("app/signals/service.py", "log.info('Signal opened')"),
        ("app/signals/service.py", "log.info('signal_opened', signal_id)"),
        ("app/signals/service.py", "log.bind(job='sync').info(f'signal {signal_id}')"),
        ("app/signals/service.py", "async def run(): await log.ainfo(f'signal {signal_id}')"),
        ("app/signals/service.py", "logger.info(f'signal {signal_id}')"),
        ("app/signals/service.py", "request_log.warn(f'signal {signal_id}')"),
        ("app/signals/service.py", "structlog.get_logger().info(f'signal {signal_id}')"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=str(error))"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=error)"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=f'got {error}')"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=error.args)"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(broken_rules(path, source)) >= 1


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
