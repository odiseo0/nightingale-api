"""Standalone BCV exchange-rate sync worker protected by a PostgreSQL advisory lock.

Requires direct PostgreSQL or session-mode pooling and pool_size >= 2 because the
session-level advisory lock holds one AUTOCOMMIT connection outside DB transactions (D03).
"""

import argparse
import asyncio
import logging
import signal
from contextlib import suppress

_logger = logging.getLogger(__name__)


async def _run_once() -> int | None:
    from src.api.subscriptions.application.quote_cases import (
        sync_official_bcv_rate_locked,
    )
    from src.core.db.session import async_session_factory
    from src.settings.api_settings import api_settings

    return await sync_official_bcv_rate_locked(
        async_session_factory,
        bcv_url=api_settings.bcv_primary_url,
        fallback_url=api_settings.bcv_fallback_url,
        eur_fallback_url=api_settings.bcv_eur_fallback_url,
        history_url=api_settings.bcv_history_url,
        ca_bundle=api_settings.bcv_ca_bundle,
    )


def _install_stop_handlers(
    stop_event: asyncio.Event,
) -> tuple[list[int], list[tuple[int, object]]]:
    loop = asyncio.get_running_loop()
    posix_signals: list[int] = []
    installed_prev: list[tuple[int, object]] = []
    signaled = False

    def _make_posix_handler(sig: int):
        def _handler() -> None:
            stop_event.set()
            with suppress(NotImplementedError, ValueError):
                loop.remove_signal_handler(sig)

        return _handler

    def _make_win_handler(sig: int):
        def _handler(signum: int, frame: object) -> None:
            nonlocal signaled
            if signaled or stop_event.is_set():
                if sig == signal.SIGINT:
                    signal.default_int_handler(signum, frame)
                return
            signaled = True
            if not loop.is_closed():
                loop.call_soon_threadsafe(stop_event.set)

        return _handler

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _make_posix_handler(sig))
            posix_signals.append(sig)
        except NotImplementedError:
            # Windows ProactorEventLoop does not implement add_signal_handler.
            try:
                previous = signal.getsignal(sig)
                signal.signal(sig, _make_win_handler(sig))
                installed_prev.append(
                    (sig, previous if previous is not None else signal.SIG_DFL)
                )
            except ValueError:
                pass
        except RuntimeError:
            pass
    return posix_signals, installed_prev


def _restore_stop_handlers(
    posix_signals: list[int],
    installed_prev: list[tuple[int, object]],
) -> None:
    with suppress(RuntimeError):
        loop = asyncio.get_running_loop()
        for sig in posix_signals:
            with suppress(NotImplementedError, ValueError):
                loop.remove_signal_handler(sig)
    for sig, previous in installed_prev:
        with suppress(OSError, ValueError, TypeError):
            signal.signal(sig, previous)


async def _run_iteration_cancellable(stop_event: asyncio.Event) -> tuple[bool, int | None]:
    run_task = asyncio.create_task(_run_once())
    stop_task = asyncio.create_task(stop_event.wait())
    try:
        done, _pending = await asyncio.wait(
            {run_task, stop_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if run_task in done:
            stop_task.cancel()
            with suppress(asyncio.CancelledError):
                await stop_task
            return False, run_task.result()

        run_task.cancel()
        with suppress(asyncio.CancelledError):
            await run_task
        return True, None
    except BaseException:
        for task in (run_task, stop_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(run_task, stop_task, return_exceptions=True)
        raise


async def run_worker(*, once: bool, stop_event: asyncio.Event | None = None) -> int:
    from src.core.db.session import engine
    from src.core.services import bcv_rates
    from src.settings.api_settings import api_settings

    event = stop_event if stop_event is not None else asyncio.Event()
    posix_signals, installed_prev = _install_stop_handlers(event)

    try:
        if once:
            try:
                stopped, inserted = await _run_iteration_cancellable(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - report clean non-zero exit for cron/systemd
                _logger.error("BCV sync iteration failed: %s", exc)
                return 1
            if stopped:
                _logger.info("Cancelled BCV sync iteration on stop signal")
            elif inserted is None:
                _logger.info("Skipped BCV sync: advisory lock already held")
            else:
                _logger.info("BCV sync completed (inserted=%s)", inserted)
            return 0

        if not api_settings.bcv_sync_enabled:
            _logger.info("BCV sync disabled by configuration; exiting")
            return 0

        while not event.is_set():
            try:
                stopped, inserted = await _run_iteration_cancellable(event)
                if stopped:
                    _logger.info("Cancelled BCV sync iteration on stop signal")
                    break
                if inserted is None:
                    _logger.info("Skipped BCV sync: advisory lock already held")
                elif inserted:
                    _logger.info(
                        "Synchronized official BCV exchange rate (inserted=%s)",
                        inserted,
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - keep worker loop alive on transient failures
                _logger.warning("BCV sync iteration failed: %s", exc)
            if event.is_set():
                break
            try:
                await asyncio.wait_for(
                    event.wait(),
                    timeout=api_settings.bcv_sync_interval_seconds,
                )
            except TimeoutError:
                continue
        return 0
    finally:
        _restore_stop_handlers(posix_signals, installed_prev)
        with suppress(Exception):
            await bcv_rates.close_transports()
        with suppress(Exception):
            await engine.dispose()


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(
        description="Synchronize official BCV exchange rates using a PostgreSQL advisory lock."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single locked sync iteration and exit.",
    )
    args = parser.parse_args()
    try:
        return asyncio.run(run_worker(once=args.once))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
