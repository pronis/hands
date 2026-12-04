"""A backend that records what would have reached the display, and sends nothing."""

from __future__ import annotations

from dataclasses import dataclass, field

from pronis_hands.x11 import BackendError, Window

PNG = b"\x89PNG\r\n\x1a\n" + b"fake"


@dataclass
class FakeBackend:
    classes: dict[int, tuple[str, ...]] = field(default_factory=dict)
    focused: int | None = None
    under_pointer: int | None = None
    calls: list[tuple] = field(default_factory=list)

    def window_class(self, window_id: int) -> tuple[str, ...]:
        return self.classes.get(window_id, ())

    def window_title(self, window_id: int) -> str:
        return f"window {window_id}"

    def active_window(self) -> int:
        if self.focused is None:
            raise BackendError("no focused window")
        return self.focused

    def window_under_pointer(self) -> int | None:
        return self.under_pointer

    def list_windows(self) -> list[Window]:
        return [Window(i, c, f"window {i}") for i, c in sorted(self.classes.items())]

    def screenshot(self) -> bytes:
        self.calls.append(("screenshot",))
        return PNG

    def focus(self, window_id: int) -> None:
        self.calls.append(("focus", window_id))

    def move_pointer(self, x: int, y: int) -> None:
        self.calls.append(("move_pointer", x, y))

    def click(self, button: int, x: int | None = None, y: int | None = None) -> None:
        self.calls.append(("click", button))

    def type_text(self, text: str) -> None:
        self.calls.append(("type_text", text))

    def press_keys(self, keys: str) -> None:
        self.calls.append(("press_keys", keys))
