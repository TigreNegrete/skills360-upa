"""
base_reader.py — Abstract base class for all data readers.

All readers (legacy Forms, rubric-based, single Forms responses) must
implement the BaseReader interface so the consolidator can treat them
uniformly via the Strategy/Factory pattern.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from models.student_record import StudentRecord


class BaseReader(ABC):
    """Abstract base class for Skills 360 data readers.

    Each concrete reader handles a specific data format / file layout.
    The reader_factory selects the appropriate reader at runtime.
    """

    @abstractmethod
    def read(self, folder_path: Path, skill_code: str) -> list[StudentRecord]:
        """Read all student records for a given skill from a folder.

        Args:
            folder_path: Path to the folder containing the data files.
            skill_code: The SK code being read, e.g. 'SK01'.

        Returns:
            A list of StudentRecord instances (without level/interpretation,
            which are assigned later by the scorer).
        """
        ...

    @abstractmethod
    def can_handle(self, folder_path: Path) -> bool:
        """Check whether this reader can handle the files in a folder.

        Args:
            folder_path: Path to the folder to inspect.

        Returns:
            True if this reader understands the file format in the folder.
        """
        ...
