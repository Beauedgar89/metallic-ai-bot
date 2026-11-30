import json
import os
from typing import Any


class JsonStore:
    def __init__(self, dataiku_module: Any, folder_name: str, file_name: str, fallback_path: str, logger):
        self.dataiku = dataiku_module
        self.folder_name = folder_name
        self.file_name = file_name
        self.fallback_path = fallback_path
        self.logger = logger
        self._cache = None

    def load(self) -> list:
        if self._cache is not None:
            return self._cache

        data = []
        try:
            if self.dataiku is not None:
                folder = self.dataiku.Folder(self.folder_name)
                with folder.get_download_stream(self.file_name) as stream:
                    data = json.load(stream)
            elif os.path.exists(self.fallback_path):
                with open(self.fallback_path, "r", encoding="utf-8") as stream:
                    data = json.load(stream)
            self.logger.info("JSON store loaded: %s (%d entries)", self.file_name, len(data))
        except FileNotFoundError:
            self.logger.info("JSON store not found yet: %s", self.file_name)
        except Exception as exc:
            self.logger.warning("Could not load %s: %s", self.file_name, exc)

        self._cache = data
        return self._cache

    def save(self, entries: list) -> bool:
        try:
            payload = json.dumps(entries, indent=2, ensure_ascii=False).encode("utf-8")
            if self.dataiku is not None:
                folder = self.dataiku.Folder(self.folder_name)
                with folder.get_writer(self.file_name) as stream:
                    stream.write(payload)
            else:
                with open(self.fallback_path, "wb") as stream:
                    stream.write(payload)
            self._cache = entries
            self.logger.info("JSON store saved: %s (%d entries)", self.file_name, len(entries))
            return True
        except Exception as exc:
            self.logger.error("Could not save %s: %s", self.file_name, exc)
            return False


class DocumentStore:
    def __init__(
        self,
        dataiku_module: Any,
        folder_name: str,
        index_file: str,
        index_fallback_path: str,
        local_dir: str,
        logger,
    ):
        self.dataiku = dataiku_module
        self.folder_name = folder_name
        self.index_file = index_file
        self.index_fallback_path = index_fallback_path
        self.local_dir = local_dir
        self.logger = logger
        self._index_cache = None

    def load_index(self) -> list:
        if self._index_cache is not None:
            return self._index_cache

        data = []
        try:
            if self.dataiku is not None:
                folder = self.dataiku.Folder(self.folder_name)
                with folder.get_download_stream(self.index_file) as stream:
                    data = json.load(stream)
            elif os.path.exists(self.index_fallback_path):
                with open(self.index_fallback_path, "r", encoding="utf-8") as stream:
                    data = json.load(stream)
            self.logger.info("Doc index loaded: %d documents", len(data))
        except FileNotFoundError:
            self.logger.info("No doc index found — starting fresh.")
        except Exception as exc:
            self.logger.warning("Could not load doc index: %s", exc)

        self._index_cache = data
        return self._index_cache

    def save_index(self, entries: list) -> bool:
        try:
            payload = json.dumps(entries, indent=2, ensure_ascii=False).encode("utf-8")
            if self.dataiku is not None:
                folder = self.dataiku.Folder(self.folder_name)
                with folder.get_writer(self.index_file) as stream:
                    stream.write(payload)
            else:
                os.makedirs(os.path.dirname(self.index_fallback_path), exist_ok=True)
                with open(self.index_fallback_path, "wb") as stream:
                    stream.write(payload)
            self._index_cache = entries
            self.logger.info("Doc index saved: %d documents", len(entries))
            return True
        except Exception as exc:
            self.logger.error("Could not save doc index: %s", exc)
            return False

    def save_file(self, filename: str, content_bytes: bytes) -> bool:
        try:
            if self.dataiku is not None:
                folder = self.dataiku.Folder(self.folder_name)
                with folder.get_writer(filename) as stream:
                    stream.write(content_bytes)
            else:
                os.makedirs(self.local_dir, exist_ok=True)
                with open(os.path.join(self.local_dir, filename), "wb") as stream:
                    stream.write(content_bytes)
            return True
        except Exception as exc:
            self.logger.error("Could not save doc file %s: %s", filename, exc)
            return False

    def save_text(self, text_filename: str, text: str) -> bool:
        try:
            payload = text.encode("utf-8")
            if self.dataiku is not None:
                folder = self.dataiku.Folder(self.folder_name)
                with folder.get_writer(text_filename) as stream:
                    stream.write(payload)
            else:
                os.makedirs(self.local_dir, exist_ok=True)
                with open(os.path.join(self.local_dir, text_filename), "wb") as stream:
                    stream.write(payload)
            return True
        except Exception as exc:
            self.logger.error("Could not save doc text %s: %s", text_filename, exc)
            return False

    def load_text(self, text_filename: str) -> str:
        try:
            if self.dataiku is not None:
                folder = self.dataiku.Folder(self.folder_name)
                with folder.get_download_stream(text_filename) as stream:
                    return stream.read().decode("utf-8")
            with open(os.path.join(self.local_dir, text_filename), "r", encoding="utf-8") as stream:
                return stream.read()
        except Exception as exc:
            self.logger.error("Could not load doc text %s: %s", text_filename, exc)
            return ""


def build_memory_context(entries: list) -> str:
    if not entries:
        return ""
    lines = ["PERSISTENT BOT MEMORY (facts the user has asked you to remember):"]
    for entry in entries:
        lines.append(f"- [{entry.get('timestamp', '?')}] {entry['content']}")
    return "\n".join(lines)


def build_system_context(bot_name: str, memory_entries: list) -> str:
    lines = [f"You are {bot_name}, an AI production assistant for the Metallic Calender at Michelin US2."]
    memory_context = build_memory_context(memory_entries)
    if memory_context:
        lines.append(memory_context)
    return "\n".join(lines) + "\n\n"
