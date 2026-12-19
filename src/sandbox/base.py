from abc import ABC, abstractmethod


class Sandbox(ABC):
    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def run_shell(self, command: str, timeout: int = 30) -> dict: ...

    @abstractmethod
    def take_screenshot(self) -> str: ...

    @abstractmethod
    def gui_click(self, x: int, y: int) -> dict: ...

    @abstractmethod
    def gui_type(self, text: str) -> dict: ...

    @abstractmethod
    def gui_hotkey(self, keys: str) -> dict: ...

    @abstractmethod
    def gui_scroll(self, direction: str, amount: int) -> dict: ...
