import json
import os
from datetime import datetime


_memory_cache = None


def load_bot_memory(dataiku, folder_id, filename, fallback_path, logger):
    global _memory_cache
    if _memory_cache is not None:
        return _memory_cache

    data = []
    try:
        if dataiku is not None:
            folder = dataiku.Folder(folder_id)
            with folder.get_download_stream(filename) as stream:
                data = json.load(stream)
        elif os.path.exists(fallback_path):
            with open(fallback_path, "r", encoding="utf-8") as stream:
                data = json.load(stream)
        logger.info("Bot memory loaded: %d entries", len(data))
    except FileNotFoundError:
        logger.info("No existing bot memory file — starting fresh.")
    except Exception as error:
        logger.warning("Could not load bot memory: %s", error)

    _memory_cache = data
    return _memory_cache


def backup_bot_memory(payload, dataiku, folder_id, logger, keep_last=20):
    """Write a timestamped backup and prune older copies."""
    try:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = f"/bot_memory_{timestamp}.json"

        if dataiku is not None:
            backup_folder = dataiku.Folder(folder_id)
            with backup_folder.get_writer(backup_path) as stream:
                stream.write(payload)
            logger.info("Memory backup written: %s", backup_path)

            all_paths = sorted(
                [
                    path
                    for path in backup_folder.list_paths_in_partition()
                    if path.startswith("/bot_memory_") and path.endswith(".json")
                ],
                reverse=True,
            )
            for old_path in all_paths[keep_last:]:
                try:
                    backup_folder.delete_path(old_path)
                    logger.info("Old memory backup pruned: %s", old_path)
                except Exception as error:
                    logger.warning("Could not prune backup %s: %s", old_path, error)
        else:
            backup_dir = "/tmp/mcal_bot_memory_backup"
            os.makedirs(backup_dir, exist_ok=True)
            backup_file = os.path.join(backup_dir, f"bot_memory_{timestamp}.json")
            with open(backup_file, "wb") as stream:
                stream.write(payload)
            logger.info("Memory backup written (local): %s", backup_file)

            existing = sorted(
                [
                    filename
                    for filename in os.listdir(backup_dir)
                    if filename.startswith("bot_memory_") and filename.endswith(".json")
                ],
                reverse=True,
            )
            for old_file in existing[keep_last:]:
                try:
                    os.remove(os.path.join(backup_dir, old_file))
                    logger.info("Old local backup pruned: %s", old_file)
                except Exception as error:
                    logger.warning("Could not prune local backup %s: %s", old_file, error)
    except Exception as error:
        logger.warning("Memory backup failed (non-fatal): %s", error)


def save_bot_memory(entries, dataiku, folder_id, filename, fallback_path, logger, backup_folder_id):
    global _memory_cache
    try:
        payload = json.dumps(entries, indent=2, ensure_ascii=False).encode("utf-8")
        if dataiku is not None:
            folder = dataiku.Folder(folder_id)
            with folder.get_writer(filename) as stream:
                stream.write(payload)
        else:
            with open(fallback_path, "wb") as stream:
                stream.write(payload)
        _memory_cache = entries
        logger.info("Bot memory saved: %d entries", len(entries))
        backup_bot_memory(payload, dataiku, backup_folder_id, logger)
        return True
    except Exception as error:
        logger.error("Could not save bot memory: %s", error)
        return False


def format_memory_context(entries):
    if not entries:
        return ""
    user_notes = [entry for entry in entries if entry.get("type", "user_note") == "user_note"]
    if not user_notes:
        return ""
    lines = ["PERSISTENT BOT MEMORY (facts the user has asked you to remember):"]
    for entry in user_notes:
        lines.append(f"- [{entry.get('timestamp', '?')}] {entry['content']}")
    return "\n".join(lines)
