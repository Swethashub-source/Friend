"""Run one cloud operation at a time without blocking Qt's event loop."""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from companion.database.cloud import CloudError


class WorkerSignals(QObject):
    succeeded = Signal(str, object)
    failed = Signal(str, str)
    finished = Signal()


class CloudJob(QRunnable):
    def __init__(self, operation: str, call: Callable[[], Any]):
        super().__init__()
        self.operation = operation
        self.call = call
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            self.signals.succeeded.emit(self.operation, self.call())
        except CloudError as exc:
            self.signals.failed.emit(self.operation, str(exc))
        except Exception:
            # Do not expose raw HTTP exceptions: they may contain credentials or user data.
            self.signals.failed.emit(self.operation, "The cloud request failed. Please try again.")
        finally:
            self.call = lambda: None  # Release captured passwords promptly.
            self.signals.finished.emit()
